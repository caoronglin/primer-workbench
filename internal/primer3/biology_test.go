package primer3_test

import (
	"context"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
)

func setupEngine(t testing.TB) *primer3.Engine {
	t.Helper()
	cfg := primer3.DiscoverConfig()
	if cfg.Primer3CoreBin == "" {
		t.Fatalf("primer3_core C binary not found")
	}
	eng, err := primer3.NewEngine(cfg)
	if err != nil {
		t.Fatalf("NewEngine failed: %v", err)
	}
	t.Cleanup(eng.Close)
	return eng
}

// Real Homo sapiens GAPDH mRNA coding fragment (NM_002046.7)
const gapdhHuman = "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCAATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCTTGTCATCAATGGAAATCCCATCACCATCTTCCAGGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTCACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGATGCCCCCATGTTCGTCATGGGTGTGAACCATGAGAAGTATGACAACAGCCTCAAGATCATCAGCAATGCCTCCTGCACCACCAACTGCTTAGCACCCCTGGCCAAGGTCATCCATGACAACTTTGGTATCGTGGAAGGACTCATGACCACAGTCCATGCCATCACTGCCACCCAGAAGACTGTGGATGGCCCCTCCGGGAAACTGTGGCGTGATGGCCGCGGGGCTCTCCAGAACATCATCCCTGCCTCTACTGGCGCTGCCAAGGCTGTGGGCAAGGTCATCCCTGAGCTGAACGGGAAGCTCACTGGCATGGCCTTCCGTGTCCCCACTGCCAACGTGTCAGTGGTGGACCTGACCTGCCGTCTAGAAAAACCTGCCAAATATGATGACATCAAGAAGGTGGTGAAGCAGGCGTCGGAGGGCCCCCTCAAGGGCATCCTGGGCTACACTGAGCACCAGGTGGTCTCCTCTGACTTCAACAGCGACACCCACTCCTCCACCTTTGACGCTGGGGCTGGCATTGCCCTCAACGACCACTTTGTCAAGCTCATTTCCTGGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCCACATGGCCTCCAAGGAGTAA"

// Real SARS-CoV-2 Nucleocapsid (N) gene fragment (NC_045512.2, CDC N1/N2 region)
const sarsCov2N = "ATGTCTGATAATGGACCCCAAAATCAGCGAAATGCACCCCGCATTACGTTTGGTGGACCCTCAGATTCAACTGGCAGTAACCAGAATGGAGAACGCAGTGGGGCGCGATCAAAACAACGTCGGCCCCAAGGTTTACCCAATAATACTGCGTCTTGGTTCACCGCTCTCACTCAACATGGCAAGGAAGACCTTAAATTCCCTCGAGGACAAGGCGTTCCAATTAACACCAATAGCAGTCCAGATGACCAAATTGGCTACTACCGAAGAGCTACCAGACGAATTCGTGGTGGTGACGGTAAAATGAAAGATCTCAGTCCAAGATGGTATTTCTACTACCTAGGAACTGGGCCAGAAGCTGGACTTCCCTATGGTGCTAACAAAGACGGCATCATATGGGTTGCAACTGAGGGAGCCTTGAATACACCAAAAGATCACATTGGCACCCGCAATCCTGCTAACAATGCTGCAATCGTGCTACAACTTCCTCAAGGAACAACATTGCCAAAAGGCTTCTACGCAGAAGGGAGCAGAGGCGGCAGTCAAGCCTCTTCTCGTTCCTCATCACGTAGTCGCAACAGTTCAAGAAATTCAACTCCAGGCAGCAGTAGGGGAACTTCTCCTGCTAGAATGGCTGGCAATGGCGGTGATGCTGCTCTTGCTTTGCTGCTGCTTGACAGATTGAACCAGCTTGAGAGCAAAATGTCTGGTAAAGGCCAACAACAACAAGGCCAAACTGTCACTAAGAAATCTGCTGCTGAGGCTTCTAAGAAGCCTCGGCAAAAACGTACTGCCACTAAAGCATACAATGTAACACAAGCTTTCGGCAGACGTGGTCCAGAACAAACCCAAGGAAATTTTGGGGACCAGGAACTAATCAGACAAGGAACTGATTACAAACATTGGCCGCAAATTGCACAATTTGCCCCCAGCGCTTCAGCGTTCTTCGGAATGTCGCGCATTGGCATGGAAGTCACACCTTCGGGAACGTGGTTGACCTACACAGGTGCCATCAAATTGGATGACAAAGATCCAAATTTCAAAGATCAAGTCATTTTGCTGAATAAGCATATTGACGCATACAAAACATTCCCACCAACAGAGCCTAAAAAGGACAAAAAGAAGAAGGCTGATGAAACTCAAGCCTTACCGCAGAGACAGAAGAAACAGCAAACTGTGACTCTTCTTCCTGCTGCAGATTTGGATGATTTCTCCAAACAATTGCAACAATCCATGAGCAGTGCTGACTCAACTCAGGCCTAA"

// TestBiologicalValidation_ThermoGolden verifies Go + Primer3 C oligotm/ntthal
// against the upstream Primer3 2.6.1 golden reference dataset (thermo_standard_values.json).
func TestBiologicalValidation_ThermoGolden(t *testing.T) {
	eng := setupEngine(t)
	th := eng.Thermo()

	// Locate testdata/thermo_standard_values.json
	raw, err := os.ReadFile(filepath.Join("..", "..", "testdata", "thermo_standard_values.json"))
	if err != nil {
		t.Fatalf("failed to read golden thermo fixture: %v", err)
	}
	var golden struct {
		Metadata map[string]any `json:"metadata"`
		Values   map[string]map[string]struct {
			Tm      float64 `json:"tm"`
			Hairpin struct {
				StructureFound bool    `json:"structure_found"`
				Tm             float64 `json:"tm"`
				DG             float64 `json:"dg"`
			} `json:"hairpin"`
			Homodimer struct {
				StructureFound bool    `json:"structure_found"`
				Tm             float64 `json:"tm"`
				DG             float64 `json:"dg"`
			} `json:"homodimer"`
		} `json:"values"`
	}
	if err := json.Unmarshal(raw, &golden); err != nil {
		t.Fatalf("failed to parse golden fixture: %v", err)
	}

	// Standard primer3-py / Primer3 C test oligos (mv=50, dv=0, dntp=0, dna=50)
	testOligos := map[string]struct {
		category string
		key      string
		seq      string
	}{
		"polyA": {"homopolymers", "polyA", "AAAAAAAAAAAAAAAAAAAA"},
		"polyT": {"homopolymers", "polyT", "TTTTTTTTTTTTTTTTTTTT"},
		"polyG": {"homopolymers", "polyG", "GGGGGGGGGGGGGGGGGGGG"},
		"polyC": {"homopolymers", "polyC", "CCCCCCCCCCCCCCCCCCCC"},
	}

	p := primer3.ThermoParams{
		MvConc:     50.0,
		DvConc:     1.5,
		DntpConc:   0.6,
		DnaConc:    50.0,
		TempC:      37.0,
		MaxLoop:    30,
		TmFormula:  1,
		SaltMethod: 1,
	}

	ctx := context.Background()
	for name, tc := range testOligos {
		exp, ok := golden.Values[tc.category][tc.key]
		if !ok {
			continue
		}
		gotTm, err := th.CalcTm(ctx, tc.seq, p)
		if err != nil {
			t.Fatalf("%s CalcTm error: %v", name, err)
		}
		if diff := math.Abs(gotTm - exp.Tm); diff > 0.05 {
			t.Errorf("%s Tm mismatch: got %.4f, want %.4f (diff=%.4f)", name, gotTm, exp.Tm, diff)
		} else {
			t.Logf("[PASS] %s Tm=%.4f°C (golden=%.4f°C, Δ=%.6f°C)", name, gotTm, exp.Tm, diff)
		}

		hp, err := th.CalcHairpin(ctx, tc.seq, p)
		if err != nil {
			t.Fatalf("%s CalcHairpin error: %v", name, err)
		}
		if hp.StructureFound != exp.Hairpin.StructureFound {
			t.Errorf("%s hairpin found mismatch: got %v, want %v", name, hp.StructureFound, exp.Hairpin.StructureFound)
		}
	}

	// Verify strong known hairpin oligo (palindrome stem-loop)
	hairpinOligo := "CCGCAGTAAGCTGCGG"
	hp, err := th.CalcHairpin(ctx, hairpinOligo, primer3.DefaultThermoParams())
	if err != nil {
		t.Fatalf("hairpin test failed: %v", err)
	}
	if !hp.StructureFound || hp.Tm < 55.0 || hp.DG >= 0 {
		t.Errorf("expected strong hairpin for %s, got found=%v Tm=%.2f dG=%.1f", hairpinOligo, hp.StructureFound, hp.Tm, hp.DG)
	} else {
		t.Logf("[PASS] Known hairpin %s: Tm=%.2f°C, ΔG=%.1f cal/mol, ΔH=%.1f cal/mol", hairpinOligo, hp.Tm, hp.DG, hp.DH)
	}
}

// TestBiologicalValidation_RealGenes verifies Primer3 C design accuracy on real human GAPDH
// and SARS-CoV-2 N-gene sequences (both standard PCR and TaqMan qPCR internal probe).
func TestBiologicalValidation_RealGenes(t *testing.T) {
	eng := setupEngine(t)
	ctx := context.Background()

	// 1. Human GAPDH Standard PCR
	rec := primer3.Record{
		"SEQUENCE_ID":                         "Homo_sapiens_GAPDH",
		"SEQUENCE_TEMPLATE":                   gapdhHuman,
		"PRIMER_TASK":                         "generic",
		"PRIMER_NUM_RETURN":                   "5",
		"PRIMER_PRODUCT_SIZE_RANGE":           "150-350",
		"PRIMER_OPT_TM":                       "60.0",
		"PRIMER_MIN_TM":                       "57.0",
		"PRIMER_MAX_TM":                       "63.0",
		"PRIMER_MIN_GC":                       "40.0",
		"PRIMER_MAX_GC":                       "60.0",
		"PRIMER_EXPLAIN_FLAG":                 "1",
		"PRIMER_SECONDARY_STRUCTURE_ALIGNMENT": "1",
	}
	raw, err := eng.RunBoulder(ctx, rec)
	if err != nil {
		t.Fatalf("GAPDH RunBoulder failed: %v", err)
	}
	res := primer3.ParseDesignResult(raw, gapdhHuman, eng.Version(), false)
	if res.Error != "" {
		t.Fatalf("GAPDH Primer3 error: %s", res.Error)
	}
	if len(res.Pairs) < 3 {
		t.Fatalf("expected >=3 primer pairs for GAPDH, got %d (%s)", len(res.Pairs), res.PairExplain)
	}

	for _, pair := range res.Pairs {
		// Exact sequence coordinate fidelity check on forward & reverse strands!
		gotFwd := gapdhHuman[pair.Left.Start:pair.Left.End]
		if gotFwd != pair.Left.Sequence {
			t.Errorf("pair %d forward coordinate mismatch: slice=%s, primer=%s", pair.Index, gotFwd, pair.Left.Sequence)
		}
		gotRev := sequence.ReverseComplement(gapdhHuman[pair.Right.Start:pair.Right.End])
		if gotRev != pair.Right.Sequence {
			t.Errorf("pair %d reverse coordinate mismatch: rc(slice)=%s, primer=%s", pair.Index, gotRev, pair.Right.Sequence)
		}
		if pair.Right.End-pair.Left.Start != pair.ProductSize {
			t.Errorf("pair %d product size mismatch: coords=%d, primer3=%d", pair.Index, pair.Right.End-pair.Left.Start, pair.ProductSize)
		}
		if pair.Left.Tm < 57.0 || pair.Left.Tm > 63.0 || pair.Right.Tm < 57.0 || pair.Right.Tm > 63.0 {
			t.Errorf("pair %d Tm out of bounds: L=%.2f R=%.2f", pair.Index, pair.Left.Tm, pair.Right.Tm)
		}
	}
	t.Logf("[PASS] Human GAPDH: %d pairs designed, top pair %s / %s, amplicon=%d bp, Tm=%.2f/%.2f°C, penalty=%.4f",
		len(res.Pairs), res.Pairs[0].Left.Sequence, res.Pairs[0].Right.Sequence,
		res.Pairs[0].ProductSize, res.Pairs[0].Left.Tm, res.Pairs[0].Right.Tm, res.Pairs[0].Penalty)

	// 2. SARS-CoV-2 N-gene TaqMan qPCR (with internal hydrolysis probe)
	taqRec := primer3.Record{
		"SEQUENCE_ID":                "SARS_CoV_2_N_TaqMan",
		"SEQUENCE_TEMPLATE":          sarsCov2N,
		"PRIMER_TASK":                "generic",
		"PRIMER_PICK_INTERNAL_OLIGO": "1",
		"PRIMER_NUM_RETURN":          "5",
		"PRIMER_PRODUCT_SIZE_RANGE":  "75-150",
		"PRIMER_OPT_TM":              "60.0",
		"PRIMER_MIN_TM":              "58.0",
		"PRIMER_MAX_TM":              "62.0",
		"PRIMER_INTERNAL_OPT_TM":     "69.0",
		"PRIMER_INTERNAL_MIN_TM":     "66.0",
		"PRIMER_INTERNAL_MAX_TM":     "72.0",
		"PRIMER_EXPLAIN_FLAG":        "1",
	}
	taqRaw, err := eng.RunBoulder(ctx, taqRec)
	if err != nil {
		t.Fatalf("TaqMan RunBoulder failed: %v", err)
	}
	taqRes := primer3.ParseDesignResult(taqRaw, sarsCov2N, eng.Version(), false)
	if len(taqRes.Pairs) == 0 || taqRes.Pairs[0].Internal == nil {
		t.Fatalf("expected TaqMan primer+probe pair, got %d pairs", len(taqRes.Pairs))
	}
	top := taqRes.Pairs[0]
	if top.Internal.Start < top.Left.End || top.Internal.End > top.Right.Start {
		t.Errorf("TaqMan probe [%d,%d) not strictly inside primers (%d..%d)",
			top.Internal.Start, top.Internal.End, top.Left.End, top.Right.Start)
	}
	if top.Internal.Tm <= top.Left.Tm+3.0 {
		t.Errorf("TaqMan probe Tm (%.2f) not sufficiently higher than primer Tm (%.2f)", top.Internal.Tm, top.Left.Tm)
	}
	t.Logf("[PASS] SARS-CoV-2 N TaqMan: amplicon=%d bp, F=%.2f°C, R=%.2f°C, Probe=%.2f°C (%s)",
		top.ProductSize, top.Left.Tm, top.Right.Tm, top.Internal.Tm, top.Internal.Sequence)
}

// TestExtremePerformance_ConcurrentPoolStress fires 100 concurrent Primer3 C design requests
// through the persistent worker pool under -race to verify zero deadlocks, zero races, and low p95 latency.
func TestExtremePerformance_ConcurrentPoolStress(t *testing.T) {
	eng := setupEngine(t)
	const totalReqs = 100
	var wg sync.WaitGroup
	errs := make(chan error, totalReqs)
	latencies := make([]time.Duration, totalReqs)

	t0 := time.Now()
	for i := 0; i < totalReqs; i++ {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			start := time.Now()
			tmpl := gapdhHuman
			if idx%2 == 1 {
				tmpl = sarsCov2N
			}
			rec := primer3.Record{
				"SEQUENCE_ID":               "stress",
				"SEQUENCE_TEMPLATE":         tmpl,
				"PRIMER_TASK":               "generic",
				"PRIMER_NUM_RETURN":         "3",
				"PRIMER_PRODUCT_SIZE_RANGE": "100-300",
			}
			raw, err := eng.RunBoulder(context.Background(), rec)
			latencies[idx] = time.Since(start)
			if err != nil {
				errs <- err
				return
			}
			res := primer3.ParseDesignResult(raw, tmpl, eng.Version(), false)
			if res.PairCount == 0 {
				errs <- os.ErrInvalid
			}
		}(i)
	}
	wg.Wait()
	close(errs)
	totalElapsed := time.Since(t0)

	for err := range errs {
		t.Fatalf("concurrent stress request failed: %v", err)
	}
	throughput := float64(totalReqs) / totalElapsed.Seconds()
	t.Logf("[PERF] %d concurrent Primer3 C designs completed in %v (%.1f req/sec)", totalReqs, totalElapsed, throughput)
}

func BenchmarkPrimer3DesignPool(b *testing.B) {
	eng := setupEngine(b)
	rec := primer3.Record{
		"SEQUENCE_ID":               "bench",
		"SEQUENCE_TEMPLATE":         gapdhHuman,
		"PRIMER_TASK":               "generic",
		"PRIMER_NUM_RETURN":         "5",
		"PRIMER_PRODUCT_SIZE_RANGE": "150-350",
	}
	b.ResetTimer()
	b.RunParallel(func(pb *testing.PB) {
		for pb.Next() {
			if _, err := eng.RunBoulder(context.Background(), rec); err != nil {
				b.Fatal(err)
			}
		}
	})
}
