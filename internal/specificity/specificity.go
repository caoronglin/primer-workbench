package specificity

import (
	"bufio"
	"bytes"
	"context"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/primer3/embedded"
	"github.com/caoronglin/primer/internal/sequence"
)

// ToolStatus honestly reports external aligner availability.
type ToolStatus struct {
	Available bool   `json:"available"`
	Binary    string `json:"binary,omitempty"`
	Version   string `json:"version,omitempty"`
	Message   string `json:"message,omitempty"`
}

// Options configures local / multi-contig primer specificity screening.
type Options struct {
	MaxMismatches    int    `json:"max_mismatches"`     // default 2 (0..5)
	Max3PrimeMM      int    `json:"max_3p_mismatches"`  // <0 unlimited; 0 = strict zero 3'-end 5bp mismatches when Enforce3PMax=true
	Enforce3PMax     bool   `json:"enforce_3p_max"`     // when true, Max3PrimeMM==0 strictly rejects any 3'-end 5bp mismatch
	MinAmplicon      int    `json:"min_amplicon"`       // default 50
	MaxAmplicon      int    `json:"max_amplicon"`       // default 5000
	CheckSelfPriming bool   `json:"check_self_priming"` // detect F-F and R-R inverted-repeat amplicons
	MaxHitsPerContig int    `json:"max_hits_per_contig"`
	ExpectedContig   string `json:"expected_contig,omitempty"` // optional expected target contig for multi-copy disambiguation
	ExpectedStart    int    `json:"expected_start,omitempty"`
	ExpectedEnd      int    `json:"expected_end,omitempty"`
}

func (o Options) normalize() Options {
	if o.MaxMismatches < 0 {
		o.MaxMismatches = 2
	}
	if o.MaxMismatches > 5 {
		o.MaxMismatches = 5
	}
	if o.MinAmplicon <= 0 {
		o.MinAmplicon = 50
	}
	if o.MaxAmplicon <= o.MinAmplicon {
		o.MaxAmplicon = 5000
	}
	if o.MaxHitsPerContig <= 0 {
		o.MaxHitsPerContig = 250
	}
	return o
}

// LocalHit represents a primer binding site found on a contig/template sequence.
type LocalHit struct {
	Contig          string `json:"contig,omitempty"`
	PrimerRole      string `json:"primer_role,omitempty"` // "F" or "R"
	Position        int    `json:"position"`              // 0-based start on forward strand
	End             int    `json:"end"`                   // 0-based exclusive end
	Strand          string `json:"strand"`                // "+" or "-"
	Mismatches      int    `json:"mismatches"`
	ThreePrimeMM    int    `json:"three_prime_mismatches"` // mismatches in last 5 nt at primer 3' end
	Terminal3PMM    int    `json:"terminal_3p_mismatches"` // mismatches in last 2 nt at primer 3' end
	RiskLevel       string `json:"risk_level"`             // "high", "medium", "low"
	BindScore       int    `json:"bind_score"`             // 0..100 estimated binding affinity score
	Alignment       string `json:"alignment,omitempty"`    // 5'->3' match pattern ('|' match, '.' mismatch)
	MatchedSequence string `json:"matched_sequence"`
}

// LocalAmplicon represents a predicted PCR product between convergent binding sites.
type LocalAmplicon struct {
	Contig       string `json:"contig,omitempty"`
	PairType     string `json:"pair_type"` // "F-R", "R-F", "F-F", "R-R"
	Start        int    `json:"start"`
	End          int    `json:"end"`
	Size         int    `json:"size"`
	FwdMM        int    `json:"forward_mismatches"`
	RevMM        int    `json:"reverse_mismatches"`
	Fwd3PMM      int    `json:"forward_3p_mismatches"`
	Rev3PMM      int    `json:"reverse_3p_mismatches"`
	RiskLevel    string `json:"risk_level"` // "high", "medium", "low"
	IsPrimary    bool   `json:"is_primary"`
	IsSelfPrimed bool   `json:"is_self_primed"`
}

// LocalReport summarizes local template or multi-contig genome off-target screening.
// Status is NEVER "pass" when unscreened or unavailable.
type LocalReport struct {
	Status                 string          `json:"status"` // "specific", "off_target_detected", "no_binding", "not_screened", "unavailable"
	Engine                 string          `json:"engine"` // "pigeonhole-simd-3p"
	ContigsScanned         int             `json:"contigs_scanned"`
	TotalBasesScanned      int64           `json:"total_bases_scanned"`
	ElapsedMs              float64         `json:"elapsed_ms"`
	ForwardHits            []LocalHit      `json:"forward_hits"`
	ReverseHits            []LocalHit      `json:"reverse_hits"`
	Amplicons              []LocalAmplicon `json:"amplicons"`
	OffTargetCount         int             `json:"off_target_count"`
	HighRiskOffTargetCount int             `json:"high_risk_off_target_count"`
	LowRiskOffTargetCount  int             `json:"low_risk_off_target_count"`
	SelfPrimingCount       int             `json:"self_priming_count"`
	Note                   string          `json:"note"`
}

// ContigSequence represents a named contig in memory.
type ContigSequence struct {
	Name     string
	Sequence []byte
}

// IUPAC 4-bit encoding: A=1, C=2, G=4, T=8.
var iupacBits = [256]uint8{
	'A': 1, 'a': 1,
	'C': 2, 'c': 2,
	'G': 4, 'g': 4,
	'T': 8, 't': 8, 'U': 8, 'u': 8,
	'R': 1 | 4, 'r': 1 | 4,
	'Y': 2 | 8, 'y': 2 | 8,
	'S': 2 | 4, 's': 2 | 4,
	'W': 1 | 8, 'w': 1 | 8,
	'K': 4 | 8, 'k': 4 | 8,
	'M': 1 | 2, 'm': 1 | 2,
	'B': 2 | 4 | 8, 'b': 2 | 4 | 8,
	'D': 1 | 4 | 8, 'd': 1 | 4 | 8,
	'H': 1 | 2 | 8, 'h': 1 | 2 | 8,
	'V': 1 | 2 | 4, 'v': 1 | 2 | 4,
	'N': 1 | 2 | 4 | 8, 'n': 1 | 2 | 4 | 8,
}

func isStrictACGT(b []byte) bool {
	for _, c := range b {
		if c != 'A' && c != 'C' && c != 'G' && c != 'T' {
			return false
		}
	}
	return true
}

func cleanPrimerIUPAC(raw string) (string, error) {
	var b strings.Builder
	for _, line := range strings.Split(raw, "\n") {
		t := strings.TrimSpace(line)
		if t == "" || strings.HasPrefix(t, ">") {
			continue
		}
		for i := 0; i < len(t); i++ {
			c := t[i]
			if c == ' ' || c == '\t' || c == '\r' || (c >= '0' && c <= '9') {
				continue
			}
			if c >= 'a' && c <= 'z' {
				c -= 32
			}
			if c == 'U' {
				c = 'T'
			}
			if iupacBits[c] == 0 {
				return "", fmt.Errorf("invalid IUPAC base %q in primer", c)
			}
			b.WriteByte(c)
		}
	}
	out := b.String()
	if len(out) < 8 {
		return "", fmt.Errorf("primer too short (%d bp; minimum 8 bp)", len(out))
	}
	return out, nil
}

// CheckBLAST checks if blastn is installed in bin/blast or PATH.
func CheckBLAST() ToolStatus {
	return checkTool("PRIMER_BLASTN_BIN", "blastn", "-version")
}

// CheckBowtie checks if bowtie is installed in bin/bowtie or PATH.
func CheckBowtie() ToolStatus {
	return checkTool("PRIMER_BOWTIE_BIN", "bowtie", "--version")
}

func checkTool(envKey, name, verFlag string) ToolStatus {
	cacheKey := envKey + "|" + name + "|" + os.Getenv(envKey)
	if cached, ok := getCachedToolStatus(cacheKey); ok {
		return cached
	}
	st := probeToolUncached(envKey, name, verFlag)
	setCachedToolStatus(cacheKey, st)
	return st
}

func probeToolUncached(envKey, name, verFlag string) ToolStatus {
	binName := name
	if runtime.GOOS == "windows" && !strings.HasSuffix(strings.ToLower(binName), ".exe") {
		binName += ".exe"
	}
	cand := os.Getenv(envKey)
	if cand == "" {
		if embeddedDir, ok, err := embedded.EnsureExtracted(); err == nil && ok {
			local := filepath.Join(embeddedDir, binName)
			if st, err := os.Stat(local); err == nil && !st.IsDir() {
				cand = local
			}
		}
	}
	if cand == "" {
		wd, _ := os.Getwd()
		local := filepath.Join(wd, "bin", name, binName)
		if st, err := os.Stat(local); err == nil && !st.IsDir() {
			cand = local
		}
	}
	if cand == "" {
		if p, err := exec.LookPath(binName); err == nil {
			cand = p
		}
	}
	if cand == "" {
		return ToolStatus{
			Available: false,
			Message:   fmt.Sprintf("%s not found in bin/ or PATH; external aligner screening is unavailable", name),
		}
	}
	out, err := exec.Command(cand, verFlag).CombinedOutput()
	if err != nil {
		return ToolStatus{Available: false, Binary: cand, Message: err.Error()}
	}
	firstLine := strings.Split(strings.TrimSpace(string(out)), "\n")[0]
	return ToolStatus{Available: true, Binary: cand, Version: firstLine}
}

// RunBLAST executes real NCBI blastn (-task blastn-short) against a local BLAST database if installed.
// Honestly returns an error if blastn is unavailable.
func RunBLAST(ctx context.Context, dbPath, fwdPrimer, revPrimer string) ([]LocalHit, error) {
	st := CheckBLAST()
	if !st.Available {
		return nil, fmt.Errorf("blastn unavailable: %s", st.Message)
	}
	fwd, err := cleanPrimerIUPAC(fwdPrimer)
	if err != nil {
		return nil, err
	}
	rev, err := cleanPrimerIUPAC(revPrimer)
	if err != nil {
		return nil, err
	}
	queryFasta := fmt.Sprintf(">F\n%s\n>R\n%s\n", fwd, rev)
	cmd := exec.CommandContext(ctx, st.Binary,
		"-task", "blastn-short",
		"-db", dbPath,
		"-word_size", "7",
		"-evalue", "1000",
		"-dust", "no",
		"-outfmt", "6 qseqid sseqid pident length mismatch gapopen qstart qend sstart send",
	)
	cmd.Stdin = strings.NewReader(queryFasta)
	out, err := cmd.Output()
	if err != nil {
		return nil, fmt.Errorf("blastn execution failed: %w", err)
	}
	var hits []LocalHit
	for _, line := range strings.Split(strings.TrimSpace(string(out)), "\n") {
		if line == "" {
			continue
		}
		cols := strings.Split(line, "\t")
		if len(cols) < 10 {
			continue
		}
		mm, _ := strconv.Atoi(cols[4])
		sStart, _ := strconv.Atoi(cols[8])
		sEnd, _ := strconv.Atoi(cols[9])
		strand := "+"
		if sStart > sEnd {
			strand = "-"
			sStart, sEnd = sEnd, sStart
		}
		hits = append(hits, LocalHit{
			Contig:     cols[1],
			PrimerRole: cols[0],
			Position:   sStart - 1,
			End:        sEnd,
			Strand:     strand,
			Mismatches: mm,
			RiskLevel:  classifyHitRisk(mm, 0, 0),
		})
	}
	return hits, nil
}

// ScreenLocal scans a single or multi-FASTA template string on both strands with 3'-end mismatch
// modeling, IUPAC support, and F-R / R-F / F-F / R-R self-priming amplicon detection.
func ScreenLocal(ctx context.Context, template, fwdPrimer, revPrimer string, maxMM, minAmp, maxAmp int) (*LocalReport, error) {
	return ScreenLocalWithOptions(ctx, template, fwdPrimer, revPrimer, Options{
		MaxMismatches:    maxMM,
		MinAmplicon:      minAmp,
		MaxAmplicon:      maxAmp,
		CheckSelfPriming: true,
	})
}

// ScreenLocalWithOptions supports multi-FASTA templates and full screening options.
func ScreenLocalWithOptions(ctx context.Context, template, fwdPrimer, revPrimer string, opts Options) (*LocalReport, error) {
	var contigs []ContigSequence
	trimmed := strings.TrimSpace(template)
	if trimmed == "" {
		return nil, fmt.Errorf("empty template sequence")
	}
	if strings.HasPrefix(trimmed, ">") {
		recs, err := sequence.ParseFASTA(trimmed, false)
		if err != nil {
			return nil, err
		}
		for _, r := range recs {
			contigs = append(contigs, ContigSequence{Name: r.ID, Sequence: []byte(r.Sequence)})
		}
	} else {
		clean, err := sequence.CleanDNA(trimmed, false)
		if err != nil {
			return nil, err
		}
		contigs = []ContigSequence{{Name: "template", Sequence: []byte(clean)}}
	}
	return ScreenContigs(ctx, contigs, fwdPrimer, revPrimer, opts)
}

// ScreenContigs screens a slice of contigs in parallel using Pigeonhole SIMD Seed-and-Extend.
func ScreenContigs(ctx context.Context, contigs []ContigSequence, fwdPrimer, revPrimer string, opts Options) (*LocalReport, error) {
	t0 := time.Now()
	opts = opts.normalize()

	fwd, err := cleanPrimerIUPAC(fwdPrimer)
	if err != nil {
		return nil, fmt.Errorf("forward primer: %w", err)
	}
	rev, err := cleanPrimerIUPAC(revPrimer)
	if err != nil {
		return nil, fmt.Errorf("reverse primer: %w", err)
	}
	fwdBytes := []byte(fwd)
	revBytes := []byte(rev)
	fwdRC := []byte(sequence.ReverseComplement(fwd))
	revRC := []byte(sequence.ReverseComplement(rev))

	type contigRes struct {
		fwdHits []LocalHit
		revHits []LocalHit
		amps    []LocalAmplicon
		bases   int64
	}
	results := make([]contigRes, len(contigs))
	workers := runtime.GOMAXPROCS(0)
	if workers < 1 {
		workers = 1
	}
	if workers > len(contigs) {
		workers = len(contigs)
	}

	var wg sync.WaitGroup
	ch := make(chan int, len(contigs))
	for i := range contigs {
		ch <- i
	}
	close(ch)

	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for idx := range ch {
				if ctx.Err() != nil {
					return
				}
				c := contigs[idx]
				fh, rh, amps := screenSingleContig(ctx, c.Name, c.Sequence, fwdBytes, fwdRC, revBytes, revRC, opts)
				results[idx] = contigRes{fwdHits: fh, revHits: rh, amps: amps, bases: int64(len(c.Sequence))}
			}
		}()
	}
	wg.Wait()
	if err := ctx.Err(); err != nil {
		return nil, err
	}

	var allFwd, allRev []LocalHit
	var allAmps []LocalAmplicon
	var totalBases int64
	for _, r := range results {
		totalBases += r.bases
		allFwd = append(allFwd, r.fwdHits...)
		allRev = append(allRev, r.revHits...)
		allAmps = append(allAmps, r.amps...)
	}

	return finalizeReport(allFwd, allRev, allAmps, len(contigs), totalBases, time.Since(t0), "Local/multi-contig pigeonhole SIMD 3'-weighted scan."), nil
}

// ScreenFASTAFile streams a FASTA file contig-by-contig from disk (constant memory per contig)
// and screens all contigs in parallel.
func ScreenFASTAFile(ctx context.Context, fastaPath, fwdPrimer, revPrimer string, opts Options) (*LocalReport, error) {
	t0 := time.Now()
	opts = opts.normalize()

	fwd, err := cleanPrimerIUPAC(fwdPrimer)
	if err != nil {
		return nil, fmt.Errorf("forward primer: %w", err)
	}
	rev, err := cleanPrimerIUPAC(revPrimer)
	if err != nil {
		return nil, fmt.Errorf("reverse primer: %w", err)
	}
	fwdBytes := []byte(fwd)
	revBytes := []byte(rev)
	fwdRC := []byte(sequence.ReverseComplement(fwd))
	revRC := []byte(sequence.ReverseComplement(rev))

	f, err := os.Open(fastaPath)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	workers := runtime.GOMAXPROCS(0)
	if workers < 1 {
		workers = 1
	}
	jobsCh := make(chan ContigSequence, workers*2)

	var mu sync.Mutex
	var allFwd, allRev []LocalHit
	var allAmps []LocalAmplicon
	var totalBases int64
	var contigCount int

	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for c := range jobsCh {
				if ctx.Err() != nil {
					continue
				}
				fh, rh, amps := screenSingleContig(ctx, c.Name, c.Sequence, fwdBytes, fwdRC, revBytes, revRC, opts)
				mu.Lock()
				contigCount++
				totalBases += int64(len(c.Sequence))
				allFwd = append(allFwd, fh...)
				allRev = append(allRev, rh...)
				allAmps = append(allAmps, amps...)
				mu.Unlock()
			}
		}()
	}

	reader := bufio.NewReaderSize(f, 512*1024)
	var curName string
	var buf bytes.Buffer
	flushContig := func() {
		if curName != "" && buf.Len() > 0 {
			seqCopy := make([]byte, buf.Len())
			copy(seqCopy, buf.Bytes())
			jobsCh <- ContigSequence{Name: curName, Sequence: seqCopy}
		}
		buf.Reset()
	}

	for {
		line, readErr := reader.ReadBytes('\n')
		if len(line) > 0 {
			trimmed := bytes.TrimSpace(line)
			if len(trimmed) > 0 {
				if trimmed[0] == '>' {
					flushContig()
					fields := strings.Fields(string(trimmed[1:]))
					if len(fields) > 0 {
						curName = fields[0]
					} else {
						curName = "contig"
					}
				} else {
					for _, b := range trimmed {
						if b >= 'a' && b <= 'z' {
							b -= 32
						}
						if b == 'U' {
							b = 'T'
						}
						buf.WriteByte(b)
					}
				}
			}
		}
		if readErr == io.EOF {
			break
		}
		if readErr != nil {
			close(jobsCh)
			wg.Wait()
			return nil, readErr
		}
		if ctx.Err() != nil {
			break
		}
	}
	flushContig()
	close(jobsCh)
	wg.Wait()

	if err := ctx.Err(); err != nil {
		return nil, err
	}
	return finalizeReport(allFwd, allRev, allAmps, contigCount, totalBases, time.Since(t0), "Genome-wide streaming FASTA pigeonhole SIMD 3'-weighted scan."), nil
}

func screenSingleContig(ctx context.Context, contigName string, seq, fwd, fwdRC, rev, revRC []byte, opts Options) ([]LocalHit, []LocalHit, []LocalAmplicon) {
	fwdPlus := scanStrandFast(ctx, contigName, seq, fwd, "+", "F", opts)
	revMinus := scanStrandFast(ctx, contigName, seq, revRC, "-", "R", opts)

	var fwdMinus, revPlus []LocalHit
	if opts.CheckSelfPriming {
		fwdMinus = scanStrandFast(ctx, contigName, seq, fwdRC, "-", "F", opts)
		revPlus = scanStrandFast(ctx, contigName, seq, rev, "+", "R", opts)
	}

	var amps []LocalAmplicon
	pairHits := func(plusHits, minusHits []LocalHit, pairType string, selfPrimed bool) {
		for _, ph := range plusHits {
			for _, mh := range minusHits {
				if mh.End <= ph.Position {
					continue
				}
				sz := mh.End - ph.Position
				if sz < opts.MinAmplicon || sz > opts.MaxAmplicon {
					continue
				}
				ampRisk := combineAmpliconRisk(ph.RiskLevel, mh.RiskLevel)
				isPrimary := !selfPrimed && ph.Mismatches == 0 && mh.Mismatches == 0
				if opts.ExpectedContig != "" {
					isPrimary = !selfPrimed && contigName == opts.ExpectedContig &&
						(opts.ExpectedEnd <= 0 || (ph.Position >= opts.ExpectedStart-5 && mh.End <= opts.ExpectedEnd+5))
				}
				amps = append(amps, LocalAmplicon{
					Contig:       contigName,
					PairType:     pairType,
					Start:        ph.Position,
					End:          mh.End,
					Size:         sz,
					FwdMM:        ph.Mismatches,
					RevMM:        mh.Mismatches,
					Fwd3PMM:      ph.ThreePrimeMM,
					Rev3PMM:      mh.ThreePrimeMM,
					RiskLevel:    ampRisk,
					IsPrimary:    isPrimary,
					IsSelfPrimed: selfPrimed,
				})
			}
		}
	}

	pairHits(fwdPlus, revMinus, "F-R", false)
	if opts.CheckSelfPriming {
		pairHits(revPlus, fwdMinus, "R-F", false)
		pairHits(fwdPlus, fwdMinus, "F-F", true)
		pairHits(revPlus, revMinus, "R-R", true)
	}

	fwdAll := append(fwdPlus, fwdMinus...)
	revAll := append(revMinus, revPlus...)
	return fwdAll, revAll, amps
}

// scanStrandFast uses Pigeonhole Principle exact SIMD seeds (bytes.Index) for standard ACGT primers,
// guaranteeing 100% mathematical recall at multi-GB/sec speed, with automatic IUPAC fallback.
func scanStrandFast(ctx context.Context, contigName string, tmpl, query []byte, strand, role string, opts Options) []LocalHit {
	qLen := len(query)
	tLen := len(tmpl)
	if qLen == 0 || qLen > tLen {
		return nil
	}

	// Fast Pigeonhole SIMD path for strict ACGT queries when each seed is >= 4 nt
	parts := opts.MaxMismatches + 1
	if isStrictACGT(query) && qLen >= parts*4 {
		seen := make(map[int]struct{}, 64)
		var hits []LocalHit

		for p := 0; p < parts; p++ {
			seedStart := (p * qLen) / parts
			seedEnd := ((p + 1) * qLen) / parts
			seed := query[seedStart:seedEnd]

			searchFrom := 0
			for searchFrom+len(seed) <= tLen {
				idx := bytes.Index(tmpl[searchFrom:], seed)
				if idx < 0 {
					break
				}
				matchPos := searchFrom + idx
				searchFrom = matchPos + 1
				candStart := matchPos - seedStart
				if candStart < 0 || candStart+qLen > tLen {
					continue
				}
				if _, dup := seen[candStart]; dup {
					continue
				}
				seen[candStart] = struct{}{}

				if hit, ok := evalCandidate(contigName, tmpl, query, candStart, strand, role, opts, false); ok {
					hits = append(hits, hit)
					if len(hits) >= opts.MaxHitsPerContig {
						return hits
					}
				}
			}
			if ctx.Err() != nil {
				break
			}
		}
		sort.Slice(hits, func(i, j int) bool { return hits[i].Position < hits[j].Position })
		return hits
	}

	// Fallback: IUPAC bitmask scan for degenerate primers or ultra-short queries
	var hits []LocalHit
	for i := 0; i+qLen <= tLen; i++ {
		if i&4095 == 0 && ctx.Err() != nil {
			break
		}
		if hit, ok := evalCandidate(contigName, tmpl, query, i, strand, role, opts, true); ok {
			hits = append(hits, hit)
			if len(hits) >= opts.MaxHitsPerContig {
				break
			}
		}
	}
	return hits
}

func evalCandidate(contigName string, tmpl, query []byte, pos int, strand, role string, opts Options, useIUPAC bool) (LocalHit, bool) {
	qLen := len(query)
	mm := 0
	threePrimeMM := 0
	terminal3PMM := 0

	for j := 0; j < qLen; j++ {
		tb := tmpl[pos+j]
		qb := query[j]
		var matched bool
		if !useIUPAC {
			matched = tb == qb
		} else {
			// Template N is never treated as a valid primer binding match
			if tb == 'A' || tb == 'C' || tb == 'G' || tb == 'T' {
				matched = (iupacBits[tb] & iupacBits[qb]) != 0
			}
		}
		if !matched {
			mm++
			if strand == "+" {
				if j >= qLen-5 {
					threePrimeMM++
				}
				if j >= qLen-2 {
					terminal3PMM++
				}
			} else {
				if j < 5 {
					threePrimeMM++
				}
				if j < 2 {
					terminal3PMM++
				}
			}
			if mm > opts.MaxMismatches {
				return LocalHit{}, false
			}
		}
	}

	if (opts.Enforce3PMax && opts.Max3PrimeMM >= 0 && threePrimeMM > opts.Max3PrimeMM) || (!opts.Enforce3PMax && opts.Max3PrimeMM > 0 && threePrimeMM > opts.Max3PrimeMM) {
		return LocalHit{}, false
	}

	// Build 5'->3' alignment string relative to the primer
	align := make([]byte, qLen)
	for j := 0; j < qLen; j++ {
		tb := tmpl[pos+j]
		qb := query[j]
		var matched bool
		if !useIUPAC {
			matched = tb == qb
		} else if tb == 'A' || tb == 'C' || tb == 'G' || tb == 'T' {
			matched = (iupacBits[tb] & iupacBits[qb]) != 0
		}
		ch := byte('.')
		if matched {
			ch = '|'
		}
		if strand == "+" {
			align[j] = ch
		} else {
			align[qLen-1-j] = ch
		}
	}

	risk := classifyHitRisk(mm, threePrimeMM, terminal3PMM)
	score := computeBindScore(qLen, mm, threePrimeMM, terminal3PMM)

	return LocalHit{
		Contig:          contigName,
		PrimerRole:      role,
		Position:        pos,
		End:             pos + qLen,
		Strand:          strand,
		Mismatches:      mm,
		ThreePrimeMM:    threePrimeMM,
		Terminal3PMM:    terminal3PMM,
		RiskLevel:       risk,
		BindScore:       score,
		Alignment:       string(align),
		MatchedSequence: string(tmpl[pos : pos+qLen]),
	}, true
}

func classifyHitRisk(mm, threePrimeMM, terminal3PMM int) string {
	if terminal3PMM > 0 || threePrimeMM >= 2 {
		return "low"
	}
	if mm == 0 || (mm <= 2 && threePrimeMM == 0) {
		return "high"
	}
	return "medium"
}

func computeBindScore(qLen, mm, threePrimeMM, terminal3PMM int) int {
	if qLen <= 0 {
		return 0
	}
	score := 100 - mm*12 - threePrimeMM*15 - terminal3PMM*25
	if score < 0 {
		score = 0
	}
	return score
}

func combineAmpliconRisk(r1, r2 string) string {
	if r1 == "low" || r2 == "low" {
		return "low"
	}
	if r1 == "high" && r2 == "high" {
		return "high"
	}
	return "medium"
}

func riskRank(r string) int {
	switch r {
	case "high":
		return 3
	case "medium":
		return 2
	default:
		return 1
	}
}

func finalizeReport(fwdHits, revHits []LocalHit, amps []LocalAmplicon, contigsScanned int, totalBases int64, elapsed time.Duration, note string) *LocalReport {
	sort.Slice(amps, func(i, j int) bool {
		if amps[i].IsPrimary != amps[j].IsPrimary {
			return amps[i].IsPrimary
		}
		ri, rj := riskRank(amps[i].RiskLevel), riskRank(amps[j].RiskLevel)
		if ri != rj {
			return ri > rj
		}
		mmi := amps[i].FwdMM + amps[i].RevMM
		mmj := amps[j].FwdMM + amps[j].RevMM
		if mmi != mmj {
			return mmi < mmj
		}
		return amps[i].Size < amps[j].Size
	})

	primaryCount := 0
	highMedOffTarget := 0
	lowRiskOffTarget := 0
	selfPrimed := 0
	for _, a := range amps {
		if a.IsSelfPrimed {
			selfPrimed++
		}
		if a.IsPrimary && primaryCount == 0 {
			primaryCount = 1
			continue
		}
		if a.RiskLevel == "low" {
			lowRiskOffTarget++
		} else {
			highMedOffTarget++
		}
	}

	status := "no_binding"
	if len(amps) > 0 {
		if primaryCount == 1 && highMedOffTarget == 0 {
			status = "specific"
		} else {
			status = "off_target_detected"
		}
	}

	return &LocalReport{
		Status:                 status,
		Engine:                 "pigeonhole-simd-3p",
		ContigsScanned:         contigsScanned,
		TotalBasesScanned:      totalBases,
		ElapsedMs:              float64(elapsed.Microseconds()) / 1000.0,
		ForwardHits:            fwdHits,
		ReverseHits:            revHits,
		Amplicons:              amps,
		OffTargetCount:         highMedOffTarget + lowRiskOffTarget,
		HighRiskOffTargetCount: highMedOffTarget,
		LowRiskOffTargetCount:  lowRiskOffTarget,
		SelfPrimingCount:       selfPrimed,
		Note:                   note,
	}
}
