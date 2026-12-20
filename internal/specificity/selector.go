package specificity

import (
	"bufio"
	"compress/gzip"
	"context"
	"fmt"
	"io"
	"os"
	"strings"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/sequence"
)

// ToolDecision explains which specificity screening engine was selected and why.
type ToolDecision struct {
	Selected        string `json:"selected"`                   // "builtin" or "seqkit"
	Requested       string `json:"requested"`                  // "auto", "builtin", or "seqkit"
	Reason          string `json:"reason"`
	GenomeSizeBytes int64  `json:"genome_size_bytes,omitempty"`
	SeqKitAvailable bool   `json:"seqkit_available"`
	BlastAvailable  bool   `json:"blast_available"`
	BowtieAvailable bool   `json:"bowtie_available"`
}

// PrimerPairInput holds a candidate primer pair for single-pass multi-pair screening.
type PrimerPairInput struct {
	Index   int
	Forward string
	Reverse string
}

// PairSpecificitySummary is a compact per-pair specificity verdict returned during design.
type PairSpecificitySummary struct {
	PairIndex     int    `json:"pair_index"`
	Status        string `json:"status"`
	AmpliconCount int    `json:"amplicon_count"`
	OffTargetHits int    `json:"off_target_hits"`
	Engine        string `json:"engine"`
	ElapsedMs     float64 `json:"elapsed_ms"`
}

const largeGenomeThresholdBytes int64 = 150 * 1024 * 1024 // 150 MB

// toolCacheEntry caches external CLI availability checks for 30s to avoid repeated fork/exec overhead.
type toolCacheEntry struct {
	status    ToolStatus
	checkedAt time.Time
}

var (
	toolCacheMu sync.RWMutex
	toolCache   = map[string]toolCacheEntry{}
)

const toolCacheTTL = 30 * time.Second

func getCachedToolStatus(key string) (ToolStatus, bool) {
	toolCacheMu.RLock()
	e, ok := toolCache[key]
	toolCacheMu.RUnlock()
	if !ok || time.Since(e.checkedAt) > toolCacheTTL {
		return ToolStatus{}, false
	}
	return e.status, true
}

func setCachedToolStatus(key string, st ToolStatus) {
	toolCacheMu.Lock()
	toolCache[key] = toolCacheEntry{status: st, checkedAt: time.Now()}
	toolCacheMu.Unlock()
}

// ClearToolCache invalidates cached external aligner availability probes (useful in tests or after installing tools).
func ClearToolCache() {
	toolCacheMu.Lock()
	clear(toolCache)
	toolCacheMu.Unlock()
}

// SelectTool chooses the optimal specificity screening engine based on user preference,
// genome FASTA size, 3'-end strictness, self-priming requirements, and available CLI tools.
func SelectTool(fastaPath string, opts Options, preferred string) ToolDecision {
	req := strings.ToLower(strings.TrimSpace(preferred))
	if req == "" {
		req = "auto"
	}
	seqkitSt := CheckSeqKit()
	blastSt := CheckBLAST()
	bowtieSt := CheckBowtie()

	var fsize int64
	if fastaPath != "" {
		if fi, err := os.Stat(fastaPath); err == nil {
			fsize = fi.Size()
		}
	}

	dec := ToolDecision{
		Requested:       req,
		GenomeSizeBytes: fsize,
		SeqKitAvailable: seqkitSt.Available,
		BlastAvailable:  blastSt.Available,
		BowtieAvailable: bowtieSt.Available,
	}

	switch req {
	case "builtin", "local", "pigeonhole":
		dec.Selected = "builtin"
		dec.Reason = "Explicitly selected built-in pigeonhole-SIMD 3'-weighted engine."
		return dec
	case "seqkit":
		if seqkitSt.Available {
			dec.Selected = "seqkit"
			dec.Reason = "Explicitly selected SeqKit amplicon engine."
			return dec
		}
		dec.Selected = "builtin"
		dec.Reason = "Requested SeqKit is unavailable; automatically fell back to built-in pigeonhole-SIMD 3'-weighted engine."
		return dec
	default: // "auto"
		if fsize > largeGenomeThresholdBytes && seqkitSt.Available && !opts.Enforce3PMax {
			dec.Selected = "seqkit"
			dec.Reason = fmt.Sprintf("Large genome (%.1f MB > 150 MB) with SeqKit available; using SeqKit streaming amplicon scan.", float64(fsize)/(1024*1024))
			return dec
		}
		dec.Selected = "builtin"
		if opts.Enforce3PMax {
			dec.Reason = "Auto-selected built-in pigeonhole-SIMD engine for strict 3'-end 5 bp mismatch enforcement and zero-overhead scanning."
		} else if opts.CheckSelfPriming {
			dec.Reason = "Auto-selected built-in pigeonhole-SIMD engine for 3'-weighted scoring and F-F/R-R self-priming detection."
		} else {
			dec.Reason = "Auto-selected built-in pigeonhole-SIMD engine (fast in-process streaming, zero subprocess overhead)."
		}
		return dec
	}
}

// SelectAndScreen runs specificity screening against fastaPath using the optimal tool chosen by SelectTool,
// transparently falling back to the built-in engine if SeqKit errors out.
func SelectAndScreen(ctx context.Context, fastaPath, fwd, rev string, opts Options, preferred string) (*LocalReport, ToolDecision, error) {
	dec := SelectTool(fastaPath, opts, preferred)
	if dec.Selected == "seqkit" {
		rep, err := ScreenWithSeqKit(ctx, fastaPath, fwd, rev, opts)
		if err == nil {
			return rep, dec, nil
		}
		dec.Selected = "builtin"
		dec.Reason = "SeqKit failed (" + err.Error() + "); fell back to built-in pigeonhole-SIMD engine."
	}
	rep, err := ScreenFASTAFile(ctx, fastaPath, fwd, rev, opts)
	return rep, dec, err
}

// ScreenFASTAFileBatch screens multiple candidate primer pairs against a FASTA/FASTA.GZ file
// in a single streaming disk pass, avoiding redundant file I/O when screening top N designed pairs.
func ScreenFASTAFileBatch(ctx context.Context, fastaPath string, pairs []PrimerPairInput, opts Options) ([]*LocalReport, error) {
	if len(pairs) == 0 {
		return nil, nil
	}
	if len(pairs) == 1 {
		rep, err := ScreenFASTAFile(ctx, fastaPath, pairs[0].Forward, pairs[0].Reverse, opts)
		if err != nil {
			return nil, err
		}
		return []*LocalReport{rep}, nil
	}

	t0 := time.Now()
	opts = opts.normalize()

	type preparedPair struct {
		fwdBytes []byte
		revBytes []byte
		fwdRC    []byte
		revRC    []byte
		allFwd   []LocalHit
		allRev   []LocalHit
		allAmps  []LocalAmplicon
	}
	prep := make([]preparedPair, len(pairs))
	for i, p := range pairs {
		fwd, err := cleanPrimerIUPAC(p.Forward)
		if err != nil {
			return nil, fmt.Errorf("pair %d forward primer: %w", p.Index, err)
		}
		rev, err := cleanPrimerIUPAC(p.Reverse)
		if err != nil {
			return nil, fmt.Errorf("pair %d reverse primer: %w", p.Index, err)
		}
		prep[i] = preparedPair{
			fwdBytes: []byte(fwd),
			revBytes: []byte(rev),
			fwdRC:    []byte(sequence.ReverseComplement(fwd)),
			revRC:    []byte(sequence.ReverseComplement(rev)),
		}
	}

	f, err := os.Open(fastaPath)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	var reader io.Reader = f
	if strings.HasSuffix(strings.ToLower(fastaPath), ".gz") || strings.HasSuffix(strings.ToLower(fastaPath), ".bgz") {
		gz, err := gzip.NewReader(f)
		if err != nil {
			return nil, fmt.Errorf("gzip reader: %w", err)
		}
		defer gz.Close()
		reader = gz
	}

	sc := bufio.NewScanner(reader)
	sc.Buffer(make([]byte, 256*1024), 64*1024*1024)

	var contigName string
	var seqBuf []byte
	contigCount := 0
	var totalBases int64

	flushContig := func() {
		if len(seqBuf) == 0 {
			return
		}
		contigCount++
		totalBases += int64(len(seqBuf))
		name := contigName
		if name == "" {
			name = fmt.Sprintf("contig_%d", contigCount)
		}
		// Screen all candidate pairs concurrently on the same in-memory contig slice
		var wg sync.WaitGroup
		wg.Add(len(prep))
		for idx := range prep {
			go func(k int) {
				defer wg.Done()
				fwdHits, revHits, amps := screenSingleContig(ctx, name, seqBuf, prep[k].fwdBytes, prep[k].fwdRC, prep[k].revBytes, prep[k].revRC, opts)
				prep[k].allFwd = append(prep[k].allFwd, fwdHits...)
				prep[k].allRev = append(prep[k].allRev, revHits...)
				prep[k].allAmps = append(prep[k].allAmps, amps...)
			}(idx)
		}
		wg.Wait()
		seqBuf = seqBuf[:0]
	}

	for sc.Scan() {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			continue
		}
		if strings.HasPrefix(line, ">") {
			flushContig()
			fields := strings.Fields(strings.TrimPrefix(line, ">"))
			if len(fields) > 0 {
				contigName = fields[0]
			} else {
				contigName = ""
			}
			continue
		}
		for i := 0; i < len(line); i++ {
			b := line[i]
			if b >= 'a' && b <= 'z' {
				b -= 32
			}
			if b >= 'A' && b <= 'Z' {
				seqBuf = append(seqBuf, b)
			}
		}
	}
	if err := sc.Err(); err != nil {
		return nil, err
	}
	flushContig()

	elapsed := time.Since(t0)
	reports := make([]*LocalReport, len(prep))
	for i := range prep {
		reports[i] = finalizeReport(
			prep[i].allFwd,
			prep[i].allRev,
			prep[i].allAmps,
			contigCount,
			totalBases,
			elapsed,
			"Single-pass multi-pair pigeonhole-SIMD 3'-weighted scan.",
		)
	}
	return reports, nil
}
