package specificity

import (
	"context"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"testing"

	"github.com/caoronglin/primer/internal/sequence"
)

func generateSyntheticContig(seed int64, length int, gcBias float64) []byte {
	rng := rand.New(rand.NewSource(seed))
	out := make([]byte, length)
	for i := 0; i < length; i++ {
		r := rng.Float64()
		if r < gcBias/2 {
			out[i] = 'G'
		} else if r < gcBias {
			out[i] = 'C'
		} else if r < gcBias+(1-gcBias)/2 {
			out[i] = 'A'
		} else {
			out[i] = 'T'
		}
	}
	return out
}

func plantAt(contig []byte, pos int, sub string) {
	copy(contig[pos:pos+len(sub)], sub)
}

func TestSynthetic5MbpGenomeSpecificityAndEdgeCases(t *testing.T) {
	// Design realistic 20 bp primers
	fwd := "GATTTGGTCGTATTGGGCGC"
	rev := "AAATGAGCCCCAGCCTTCTC"
	revRC := sequence.ReverseComplement(rev)
	fwdRC := sequence.ReverseComplement(fwd)

	// Build a 5 Mbp synthetic 5-chromosome organismic genome
	const chrLen = 1_000_000
	chr1 := generateSyntheticContig(101, chrLen, 0.48) // Target chromosome
	chr2 := generateSyntheticContig(102, chrLen, 0.50) // Paralog chromosome (5' mismatch -> high risk)
	chr3 := generateSyntheticContig(103, chrLen, 0.52) // Pseudogene chromosome (3' terminal mismatch -> low risk)
	chr4 := generateSyntheticContig(104, chrLen, 0.45) // Inverted-repeat self-priming trap (F-F)
	chr5 := generateSyntheticContig(105, chrLen, 0.42) // Clean background chromosome

	// 1. Exact primary target on chr1: 260 bp amplicon [200000, 200260)
	plantAt(chr1, 200_000, fwd)
	plantAt(chr1, 200_260-len(revRC), revRC)

	// 2. High-risk paralog on chr2: 1 mismatch at 5' position 0 of fwd ('G' -> 'A'), exact revRC, 310 bp
	paralogFwd := "A" + fwd[1:]
	plantAt(chr2, 400_000, paralogFwd)
	plantAt(chr2, 400_310-len(revRC), revRC)

	// 3. Low-risk 3'-terminal blocked pseudogene on chr3: 2 mismatches at 3' terminal 2 nt of fwd ('GC' -> 'TT'), 280 bp
	blockedFwd := fwd[:len(fwd)-2] + "TT"
	plantAt(chr3, 600_000, blockedFwd)
	plantAt(chr3, 600_280-len(revRC), revRC)

	// 4. F-F self-priming inverted repeat on chr4: fwd(+) ... fwdRC(-), 320 bp
	plantAt(chr4, 700_000, fwd)
	plantAt(chr4, 700_320-len(fwdRC), fwdRC)

	// Write full 5 Mbp multi-contig FASTA to temp disk and test streaming ScreenFASTAFile
	fastaPath := filepath.Join(t.TempDir(), "synthetic_5mbp.fasta")
	f, err := os.Create(fastaPath)
	if err != nil {
		t.Fatal(err)
	}
	for idx, c := range [][]byte{chr1, chr2, chr3, chr4, chr5} {
		fmt.Fprintf(f, ">chr%d synthetic_chromosome len=%d\n", idx+1, len(c))
		for pos := 0; pos < len(c); pos += 100 {
			end := pos + 100
			if end > len(c) {
				end = len(c)
			}
			f.Write(c[pos:end])
			f.WriteString("\n")
		}
	}
	f.Close()

	rep, err := ScreenFASTAFile(context.Background(), fastaPath, fwd, rev, Options{
		MaxMismatches:    2,
		MinAmplicon:      50,
		MaxAmplicon:      2000,
		CheckSelfPriming: true,
	})
	if err != nil {
		t.Fatalf("ScreenFASTAFile failed: %v", err)
	}

	t.Logf("5 Mbp Genome Scan: contigs=%d bases=%d elapsed=%.2f ms status=%s amplicons=%d highRiskOT=%d lowRiskOT=%d selfPriming=%d",
		rep.ContigsScanned, rep.TotalBasesScanned, rep.ElapsedMs, rep.Status,
		len(rep.Amplicons), rep.HighRiskOffTargetCount, rep.LowRiskOffTargetCount, rep.SelfPrimingCount)

	if rep.ContigsScanned != 5 || rep.TotalBasesScanned != 5_000_000 {
		t.Fatalf("unexpected scan coverage: contigs=%d bases=%d", rep.ContigsScanned, rep.TotalBasesScanned)
	}
	if rep.Status != "off_target_detected" {
		t.Fatalf("expected off_target_detected, got %s", rep.Status)
	}

	var foundPrimary, foundParalogHigh, foundPseudoLow, foundFF bool
	for _, a := range rep.Amplicons {
		switch a.Contig {
		case "chr1":
			if a.IsPrimary && a.PairType == "F-R" && a.Size == 260 {
				foundPrimary = true
			}
		case "chr2":
			if !a.IsPrimary && a.PairType == "F-R" && a.Size == 310 && a.RiskLevel == "high" && a.FwdMM == 1 && a.Fwd3PMM == 0 {
				foundParalogHigh = true
			}
		case "chr3":
			if !a.IsPrimary && a.PairType == "F-R" && a.Size == 280 && a.RiskLevel == "low" && a.Fwd3PMM == 2 {
				foundPseudoLow = true
			}
		case "chr4":
			if a.PairType == "F-F" && a.IsSelfPrimed && a.Size == 320 && a.RiskLevel == "high" {
				foundFF = true
			}
		}
	}
	if !foundPrimary {
		t.Errorf("missed exact primary target on chr1")
	}
	if !foundParalogHigh {
		t.Errorf("missed high-risk 5'-mismatched paralog on chr2")
	}
	if !foundPseudoLow {
		t.Errorf("missed low-risk 3'-blocked pseudogene on chr3")
	}
	if !foundFF {
		t.Errorf("missed F-F self-priming inverted repeat on chr4")
	}
}

func TestIUPACDegenerateAndAllNTemplate(t *testing.T) {
	// Degenerate universal primer with R (A/G), Y (C/T), S (G/C)
	fwdDeg := "GATTRGGTCGYATTGGSCGC" // matches GATTTGGTCGTATTGGGCGC (R=T? Wait: R=A|G, let's match exact)
	fwdDeg = "GATTTGGTCGTATTGGSCGC"  // S = G|C, matches G
	revDeg := "AAATGAGYCCCAGCCTTCTC" // Y = C|T, matches C

	tmpl := make([]byte, 400)
	copy(tmpl, generateSyntheticContig(77, 400, 0.50))
	plantAt(tmpl, 40, "GATTTGGTCGTATTGGGCGC")
	plantAt(tmpl, 260, sequence.ReverseComplement("AAATGAGCCCCAGCCTTCTC"))

	rep, err := ScreenLocal(context.Background(), string(tmpl), fwdDeg, revDeg, 1, 50, 1000)
	if err != nil {
		t.Fatalf("IUPAC screen failed: %v", err)
	}
	if rep.Status != "specific" || len(rep.Amplicons) != 1 {
		t.Fatalf("expected specific IUPAC match, got status=%s amps=%d", rep.Status, len(rep.Amplicons))
	}

	// Adversarial: 100% N template must NEVER produce false binding hits
	allN := make([]byte, 500)
	for i := range allN {
		allN[i] = 'N'
	}
	repN, err := ScreenLocal(context.Background(), string(allN), fwdDeg, revDeg, 2, 50, 1000)
	if err != nil {
		t.Fatalf("all-N screen error: %v", err)
	}
	if repN.Status != "no_binding" || len(repN.Amplicons) != 0 {
		t.Fatalf("expected no_binding on all-N template, got status=%s amps=%d", repN.Status, len(repN.Amplicons))
	}
}

func BenchmarkScreen5MbpGenome(b *testing.B) {
	fwd := "GATTTGGTCGTATTGGGCGC"
	rev := "AAATGAGCCCCAGCCTTCTC"
	revRC := sequence.ReverseComplement(rev)

	contigs := make([]ContigSequence, 5)
	for i := 0; i < 5; i++ {
		seq := generateSyntheticContig(int64(200+i), 1_000_000, 0.48)
		if i == 0 {
			plantAt(seq, 250_000, fwd)
			plantAt(seq, 250_280-len(revRC), revRC)
		}
		contigs[i] = ContigSequence{Name: fmt.Sprintf("chr%d", i+1), Sequence: seq}
	}
	opts := Options{MaxMismatches: 2, MinAmplicon: 50, MaxAmplicon: 2000, CheckSelfPriming: true}

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		rep, err := ScreenContigs(context.Background(), contigs, fwd, rev, opts)
		if err != nil || len(rep.Amplicons) == 0 {
			b.Fatalf("bench failed: err=%v amps=%d", err, len(rep.Amplicons))
		}
	}
}
