package primer3_test

import (
	"context"
	"fmt"
	"math/rand"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
)

func synthBiasedDNA(seed int64, length int, gcProb float64) string {
	rng := rand.New(rand.NewSource(seed))
	b := make([]byte, length)
	for i := 0; i < length; i++ {
		r := rng.Float64()
		switch {
		case r < gcProb/2:
			b[i] = 'G'
		case r < gcProb:
			b[i] = 'C'
		case r < gcProb+(1-gcProb)/2:
			b[i] = 'A'
		default:
			b[i] = 'T'
		}
	}
	return string(b)
}

func TestExtremeHighGCAndATRichOrganicTemplates(t *testing.T) {
	eng := setupEngine(t)

	// 1. Extreme High-GC (~72% GC, promoter-like) with 5% DMSO correction
	highGC := synthBiasedDNA(202601, 600, 0.72)
	recNoDMSO := primer3.Record{
		"SEQUENCE_ID":               "high_gc_no_dmso",
		"SEQUENCE_TEMPLATE":         highGC,
		"PRIMER_TASK":               "generic",
		"PRIMER_PRODUCT_SIZE_RANGE": "150-350",
		"PRIMER_MIN_GC":             "40.0",
		"PRIMER_MAX_GC":             "80.0",
		"PRIMER_MIN_TM":             "58.0",
		"PRIMER_OPT_TM":             "65.0",
		"PRIMER_MAX_TM":             "74.0",
		"PRIMER_DMSO_CONC":          "0.0",
		"PRIMER_NUM_RETURN":         "3",
	}
	recDMSO := primer3.Record{
		"SEQUENCE_ID":               "high_gc_5pct_dmso",
		"SEQUENCE_TEMPLATE":         highGC,
		"PRIMER_TASK":               "generic",
		"PRIMER_PRODUCT_SIZE_RANGE": "150-350",
		"PRIMER_MIN_GC":             "40.0",
		"PRIMER_MAX_GC":             "80.0",
		"PRIMER_MIN_TM":             "55.0",
		"PRIMER_OPT_TM":             "62.0",
		"PRIMER_MAX_TM":             "72.0",
		"PRIMER_DMSO_CONC":          "5.0",
		"PRIMER_NUM_RETURN":         "3",
	}
	rawNo, err := eng.RunBoulder(context.Background(), recNoDMSO)
	if err != nil {
		t.Fatalf("high-GC without DMSO failed: %v", err)
	}
	resNo := primer3.ParseDesignResult(rawNo, highGC, eng.Version(), false)

	rawDMSO, err := eng.RunBoulder(context.Background(), recDMSO)
	if err != nil {
		t.Fatalf("high-GC with 5%% DMSO failed: %v", err)
	}
	resDMSO := primer3.ParseDesignResult(rawDMSO, highGC, eng.Version(), false)
	if resDMSO.PairCount == 0 {
		t.Fatalf("expected valid high-GC pairs with 5%% DMSO, got 0 (explain=%s)", resDMSO.PairExplain)
	}
	p0 := resDMSO.Pairs[0]
	if highGC[p0.Left.Start:p0.Left.End] != p0.Left.Sequence {
		t.Fatalf("high-GC forward coordinate mismatch")
	}
	if sequence.ReverseComplement(highGC[p0.Right.Start:p0.Right.End]) != p0.Right.Sequence {
		t.Fatalf("high-GC reverse coordinate mismatch")
	}
	t.Logf("High-GC (72%%): noDMSO=%d pairs, 5%%DMSO=%d pairs (top F=%.2f°C R=%.2f°C GC=%.1f%%)",
		resNo.PairCount, resDMSO.PairCount, p0.Left.Tm, p0.Right.Tm, p0.Left.GCPercent)

	// 2. Extreme AT-rich (~27% GC, Plasmodium-like)
	atRich := synthBiasedDNA(202602, 600, 0.27)
	recAT := primer3.Record{
		"SEQUENCE_ID":               "at_rich_plasmodium_like",
		"SEQUENCE_TEMPLATE":         atRich,
		"PRIMER_TASK":               "generic",
		"PRIMER_PRODUCT_SIZE_RANGE": "150-350",
		"PRIMER_MIN_SIZE":           "20",
		"PRIMER_OPT_SIZE":           "25",
		"PRIMER_MAX_SIZE":           "32",
		"PRIMER_MIN_GC":             "15.0",
		"PRIMER_MAX_GC":             "50.0",
		"PRIMER_MIN_TM":             "50.0",
		"PRIMER_OPT_TM":             "56.0",
		"PRIMER_MAX_TM":             "63.0",
		"PRIMER_MAX_POLY_X":         "5",
		"PRIMER_NUM_RETURN":         "3",
	}
	rawAT, err := eng.RunBoulder(context.Background(), recAT)
	if err != nil {
		t.Fatalf("AT-rich design failed: %v", err)
	}
	resAT := primer3.ParseDesignResult(rawAT, atRich, eng.Version(), false)
	if resAT.PairCount == 0 {
		t.Fatalf("expected valid AT-rich pairs, got 0 (explain=%s)", resAT.PairExplain)
	}
	for _, p := range resAT.Pairs {
		if strings.Contains(p.Left.Sequence, "AAAAAA") || strings.Contains(p.Right.Sequence, "TTTTTT") {
			t.Errorf("poly-X constraint violated in AT-rich primer")
		}
	}
	t.Logf("AT-rich (27%%): %d pairs (top len=%d/%d Tm=%.2f/%.2f°C)",
		resAT.PairCount, resAT.Pairs[0].Left.Length, resAT.Pairs[0].Right.Length, resAT.Pairs[0].Left.Tm, resAT.Pairs[0].Right.Tm)
}

func TestExtreme200ConcurrentStressAndTimeoutRecovery(t *testing.T) {
	eng := setupEngine(t)

	// Verify cancelled context does not poison worker pool
	cancelCtx, cancel := context.WithCancel(context.Background())
	cancel()
	_, _ = eng.RunBoulder(cancelCtx, primer3.Record{
		"SEQUENCE_ID":       "cancelled",
		"SEQUENCE_TEMPLATE": synthBiasedDNA(1, 300, 0.5),
	})

	// Launch 200 concurrent designs across 4 distinct synthetic templates
	templates := []string{
		synthBiasedDNA(301, 500, 0.50),
		synthBiasedDNA(302, 500, 0.55),
		synthBiasedDNA(303, 500, 0.45),
		synthBiasedDNA(304, 500, 0.52),
	}

	const N = 200
	var wg sync.WaitGroup
	errs := make(chan error, N)
	t0 := time.Now()

	for i := 0; i < N; i++ {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			tmpl := templates[idx%len(templates)]
			raw, err := eng.RunBoulder(context.Background(), primer3.Record{
				"SEQUENCE_ID":               fmt.Sprintf("stress_%d", idx),
				"SEQUENCE_TEMPLATE":         tmpl,
				"PRIMER_TASK":               "generic",
				"PRIMER_PRODUCT_SIZE_RANGE": "120-350",
				"PRIMER_NUM_RETURN":         "3",
			})
			if err != nil {
				errs <- err
				return
			}
			res := primer3.ParseDesignResult(raw, tmpl, eng.Version(), false)
			if res.PairCount == 0 {
				errs <- fmt.Errorf("stress_%d returned 0 pairs", idx)
			}
		}(i)
	}
	wg.Wait()
	close(errs)

	for err := range errs {
		t.Fatalf("200-concurrent stress error: %v", err)
	}
	elapsed := time.Since(t0)
	t.Logf("200 concurrent Primer3 C designs completed in %v (%.1f req/sec)", elapsed, float64(N)/elapsed.Seconds())
}
