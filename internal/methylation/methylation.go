package methylation

import (
	"context"
	"fmt"
	"strings"

	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
)

// Request configures Bisulfite MSP/BSP primer design.
type Request struct {
	Sequence       string  `json:"sequence"`
	Mode           string  `json:"mode"` // "msp" (methylated + unmethylated) or "bsp" (bisulfite sequencing)
	ProductSizeMin int     `json:"product_size_min,omitempty"`
	ProductSizeMax int     `json:"product_size_max,omitempty"`
	NumReturn      int     `json:"num_return,omitempty"`
}

// CpGIsland represents a detected CpG-rich region (Gardiner-Garden & Frommer criteria).
type CpGIsland struct {
	Start     int     `json:"start"`
	End       int     `json:"end"`
	Length    int     `json:"length"`
	GCPercent float64 `json:"gc_percent"`
	ObsExpCpG float64 `json:"obs_exp_cpg"`
	CpGCount  int     `json:"cpg_count"`
}

// Result contains bisulfite-converted templates, CpG islands, and Primer3 C results.
type Result struct {
	Mode               string                `json:"mode"`
	OriginalLength     int                   `json:"original_length"`
	TotalCpGs          int                   `json:"total_cpgs"`
	CpGIslands         []CpGIsland           `json:"cpg_islands"`
	MethylatedTemplate string                `json:"methylated_template"`
	UnmethylatedTemplate string              `json:"unmethylated_template"`
	MethylatedDesign   *primer3.DesignResult `json:"methylated_design,omitempty"`
	UnmethylatedDesign *primer3.DesignResult `json:"unmethylated_design,omitempty"`
}

// BisulfiteConvert converts non-CpG C->T (methylated=true) or all C->T (methylated=false).
func BisulfiteConvert(dna string, keepCpG bool) string {
	u := strings.ToUpper(dna)
	out := []byte(u)
	for i := 0; i < len(out); i++ {
		if out[i] == 'C' {
			if keepCpG && i+1 < len(out) && out[i+1] == 'G' {
				continue
			}
			out[i] = 'T'
		}
	}
	return string(out)
}

// FindCpGIslands scans for CpG islands (window >= 200 bp, GC >= 50%, Obs/Exp CpG >= 0.6).
func FindCpGIslands(dna string) ([]CpGIsland, int) {
	u := strings.ToUpper(dna)
	totalCpG := strings.Count(u, "CG")
	if len(u) < 200 {
		return nil, totalCpG
	}
	var islands []CpGIsland
	win := 200
	step := 50
	for start := 0; start+win <= len(u); start += step {
		sub := u[start : start+win]
		c := strings.Count(sub, "C")
		g := strings.Count(sub, "G")
		cg := strings.Count(sub, "CG")
		gcPct := float64(c+g) * 100.0 / float64(win)
		obsExp := 0.0
		if c > 0 && g > 0 {
			obsExp = float64(cg*win) / float64(c*g)
		}
		if gcPct >= 50.0 && obsExp >= 0.6 {
			if len(islands) > 0 && islands[len(islands)-1].End >= start {
				// Merge overlapping windows
				last := &islands[len(islands)-1]
				last.End = start + win
				last.Length = last.End - last.Start
				merged := u[last.Start:last.End]
				mc, mg, mcg := strings.Count(merged, "C"), strings.Count(merged, "G"), strings.Count(merged, "CG")
				last.GCPercent = float64(mc+mg) * 100.0 / float64(last.Length)
				if mc > 0 && mg > 0 {
					last.ObsExpCpG = float64(mcg*last.Length) / float64(mc*mg)
				}
				last.CpGCount = mcg
			} else {
				islands = append(islands, CpGIsland{
					Start: start, End: start + win, Length: win,
					GCPercent: gcPct, ObsExpCpG: obsExp, CpGCount: cg,
				})
			}
		}
	}
	return islands, totalCpG
}

// Design designs MSP or BSP primers using the authentic Primer3 C engine.
func Design(ctx context.Context, eng *primer3.Engine, req Request) (*Result, error) {
	seq, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		return nil, err
	}
	mode := strings.ToLower(strings.TrimSpace(req.Mode))
	if mode == "" {
		mode = "msp"
	}
	pMin, pMax := req.ProductSizeMin, req.ProductSizeMax
	if pMin <= 0 {
		pMin = 100
	}
	if pMax <= pMin {
		pMax = 300
	}
	numRet := req.NumReturn
	if numRet <= 0 || numRet > 10 {
		numRet = 5
	}

	islands, totalCpG := FindCpGIslands(seq)
	methSeq := BisulfiteConvert(seq, true)
	unmethSeq := BisulfiteConvert(seq, false)

	runOne := func(id, tmpl string) (*primer3.DesignResult, error) {
		rec := primer3.Record{
			"SEQUENCE_ID":               id,
			"SEQUENCE_TEMPLATE":         tmpl,
			"PRIMER_TASK":               "generic",
			"PRIMER_MIN_SIZE":           "20",
			"PRIMER_OPT_SIZE":           "24",
			"PRIMER_MAX_SIZE":           "30",
			"PRIMER_MIN_TM":             "52.0",
			"PRIMER_OPT_TM":             "58.0",
			"PRIMER_MAX_TM":             "65.0",
			"PRIMER_MIN_GC":             "15.0",
			"PRIMER_MAX_GC":             "75.0",
			"PRIMER_PRODUCT_SIZE_RANGE": fmt.Sprintf("%d-%d", pMin, pMax),
			"PRIMER_NUM_RETURN":         fmt.Sprintf("%d", numRet),
			"PRIMER_EXPLAIN_FLAG":       "1",
		}
		raw, err := eng.RunBoulder(ctx, rec)
		if err != nil {
			return nil, err
		}
		return primer3.ParseDesignResult(raw, tmpl, eng.Version(), false), nil
	}

	methRes, err := runOne("bisulfite_methylated", methSeq)
	if err != nil {
		return nil, err
	}
	var unmethRes *primer3.DesignResult
	if mode == "msp" {
		unmethRes, err = runOne("bisulfite_unmethylated", unmethSeq)
		if err != nil {
			return nil, err
		}
	}

	return &Result{
		Mode:                 mode,
		OriginalLength:       len(seq),
		TotalCpGs:            totalCpG,
		CpGIslands:           islands,
		MethylatedTemplate:   methSeq,
		UnmethylatedTemplate: unmethSeq,
		MethylatedDesign:     methRes,
		UnmethylatedDesign:   unmethRes,
	}, nil
}
