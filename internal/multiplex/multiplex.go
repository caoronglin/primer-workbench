package multiplex

import (
	"context"
	"fmt"
	"sync"

	"github.com/caoronglin/primer/internal/primer3"
)

// NamedPrimer identifies one oligo in a multiplex PCR pool.
type NamedPrimer struct {
	Name     string `json:"name"`
	Locus    string `json:"locus,omitempty"`
	Sequence string `json:"sequence"`
}

// MatrixRequest configures an N x N cross-dimer thermodynamic matrix check via Primer3 C ntthal.
type MatrixRequest struct {
	Primers     []NamedPrimer `json:"primers"`
	MaxDimerDG  float64       `json:"max_dimer_dg"`  // alert threshold in kcal/mol (default -6.0)
	MaxDimerTm  float64       `json:"max_dimer_tm"`  // alert threshold in C (default 45.0)
}

// DimerCell holds the pairwise ntthal dimer thermodynamics between primer i and j.
type DimerCell struct {
	PrimerA    string  `json:"primer_a"`
	PrimerB    string  `json:"primer_b"`
	Row        int     `json:"row"`
	Col        int     `json:"col"`
	DG         float64 `json:"dg"` // kcal/mol (more negative = stronger dimer)
	Tm         float64 `json:"tm"`
	Compatible bool    `json:"compatible"`
}

// MatrixResult summarizes the full N x N multiplex compatibility matrix.
type MatrixResult struct {
	PrimerCount      int         `json:"primer_count"`
	TotalPairs       int         `json:"total_pairs"`
	IncompatibleCnt  int         `json:"incompatible_count"`
	WorstDG          float64     `json:"worst_dg"`
	WorstPair        string      `json:"worst_pair,omitempty"`
	Compatible       bool        `json:"compatible"`
	MaxDimerDG       float64     `json:"max_dimer_dg"`
	MaxDimerTm       float64     `json:"max_dimer_tm"`
	Cells            []DimerCell `json:"cells"`
	ConflictList     []DimerCell `json:"conflicts"`
}

// LocusCandidates holds candidate primer pairs for one locus in multiplex panel selection.
type LocusCandidates struct {
	Locus string          `json:"locus"`
	Pairs []CandidatePair `json:"pairs"`
}

// CandidatePair represents a forward/reverse pair for a locus.
type CandidatePair struct {
	ID      string  `json:"id"`
	Forward string  `json:"forward"`
	Reverse string  `json:"reverse"`
	Penalty float64 `json:"penalty,omitempty"`
}

// SelectResult returns one mutually dimer-compatible primer pair per locus.
type SelectResult struct {
	Selected   map[string]CandidatePair `json:"selected"`
	Unresolved []string                 `json:"unresolved,omitempty"`
	Matrix     *MatrixResult            `json:"matrix"`
}

// ComputeMatrix evaluates all N*(N+1)/2 homo- and hetero-dimer interactions in parallel using Primer3 C ntthal.
func ComputeMatrix(ctx context.Context, th *primer3.ThermoEngine, req MatrixRequest) (*MatrixResult, error) {
	if len(req.Primers) < 2 {
		return nil, fmt.Errorf("multiplex matrix requires at least 2 primers")
	}
	if len(req.Primers) > 64 {
		return nil, fmt.Errorf("maximum 64 primers per multiplex matrix call")
	}
	if req.MaxDimerDG == 0 {
		req.MaxDimerDG = -6.0
	}
	if req.MaxDimerTm == 0 {
		req.MaxDimerTm = 45.0
	}

	tp := primer3.DefaultThermoParams()
	n := len(req.Primers)
	type job struct{ i, j int }
	var jobs []job
	for i := 0; i < n; i++ {
		for j := i; j < n; j++ {
			jobs = append(jobs, job{i, j})
		}
	}

	cells := make([]DimerCell, len(jobs))
	var wg sync.WaitGroup
	sem := make(chan struct{}, 8)
	for idx, jb := range jobs {
		wg.Add(1)
		go func(k int, i, j int) {
			defer wg.Done()
			sem <- struct{}{}
			defer func() { <-sem }()
			pa, pb := req.Primers[i], req.Primers[j]
			var dg, tm float64
			if th != nil {
				var st primer3.StructureResult
				var err error
				if i == j {
					st, err = th.CalcHomodimer(ctx, pa.Sequence, tp)
				} else {
					st, err = th.CalcHeterodimer(ctx, pa.Sequence, pb.Sequence, tp)
				}
				if err == nil {
					dg = st.DG / 1000.0 // ntthal reports cal/mol -> kcal/mol if > 100
					if st.DG > -100 && st.DG < 100 {
						dg = st.DG
					}
					tm = st.Tm
				}
			} else {
				// Deterministic 3'-complementarity heuristic fallback for unit tests without binary
				dg, tm = quickComplementHeuristic(pa.Sequence, pb.Sequence)
			}
			compat := dg >= req.MaxDimerDG && tm <= req.MaxDimerTm
			cells[k] = DimerCell{
				PrimerA:    pa.Name,
				PrimerB:    pb.Name,
				Row:        i,
				Col:        j,
				DG:         dg,
				Tm:         tm,
				Compatible: compat,
			}
		}(idx, jb.i, jb.j)
	}
	wg.Wait()

	var conflicts []DimerCell
	worstDG := 0.0
	worstPair := ""
	for _, c := range cells {
		if c.DG < worstDG {
			worstDG = c.DG
			worstPair = c.PrimerA + " × " + c.PrimerB
		}
		if !c.Compatible {
			conflicts = append(conflicts, c)
		}
	}

	return &MatrixResult{
		PrimerCount:     n,
		TotalPairs:      len(cells),
		IncompatibleCnt: len(conflicts),
		WorstDG:         worstDG,
		WorstPair:       worstPair,
		Compatible:      len(conflicts) == 0,
		MaxDimerDG:      req.MaxDimerDG,
		MaxDimerTm:      req.MaxDimerTm,
		Cells:           cells,
		ConflictList:    conflicts,
	}, nil
}

// SelectCompatiblePanel greedily picks one primer pair per locus that minimizes cross-dimer conflicts.
func SelectCompatiblePanel(ctx context.Context, th *primer3.ThermoEngine, loci []LocusCandidates, maxDG, maxTm float64) (*SelectResult, error) {
	if len(loci) == 0 {
		return nil, fmt.Errorf("at least 1 locus is required")
	}
	if maxDG == 0 {
		maxDG = -6.0
	}
	if maxTm == 0 {
		maxTm = 45.0
	}
	selected := make(map[string]CandidatePair, len(loci))
	var chosenPrimers []NamedPrimer
	var unresolved []string

	for _, lc := range loci {
		if len(lc.Pairs) == 0 {
			unresolved = append(unresolved, lc.Locus)
			continue
		}
		bestIdx := 0
		bestConflicts := 1 << 30
		for idx, cand := range lc.Pairs {
			trial := append([]NamedPrimer(nil), chosenPrimers...)
			trial = append(trial,
				NamedPrimer{Name: lc.Locus + "_F", Locus: lc.Locus, Sequence: cand.Forward},
				NamedPrimer{Name: lc.Locus + "_R", Locus: lc.Locus, Sequence: cand.Reverse},
			)
			if len(trial) < 2 {
				bestIdx = idx
				bestConflicts = 0
				break
			}
			m, err := ComputeMatrix(ctx, th, MatrixRequest{Primers: trial, MaxDimerDG: maxDG, MaxDimerTm: maxTm})
			if err != nil {
				continue
			}
			if m.IncompatibleCnt < bestConflicts {
				bestConflicts = m.IncompatibleCnt
				bestIdx = idx
			}
			if bestConflicts == 0 {
				break
			}
		}
		pick := lc.Pairs[bestIdx]
		selected[lc.Locus] = pick
		chosenPrimers = append(chosenPrimers,
			NamedPrimer{Name: lc.Locus + "_F", Locus: lc.Locus, Sequence: pick.Forward},
			NamedPrimer{Name: lc.Locus + "_R", Locus: lc.Locus, Sequence: pick.Reverse},
		)
	}

	var finalMat *MatrixResult
	if len(chosenPrimers) >= 2 {
		finalMat, _ = ComputeMatrix(ctx, th, MatrixRequest{Primers: chosenPrimers, MaxDimerDG: maxDG, MaxDimerTm: maxTm})
	}
	return &SelectResult{
		Selected:   selected,
		Unresolved: unresolved,
		Matrix:     finalMat,
	}, nil
}

func quickComplementHeuristic(a, b string) (float64, float64) {
	comp := func(x, y byte) bool {
		return (x == 'A' && y == 'T') || (x == 'T' && y == 'A') || (x == 'C' && y == 'G') || (x == 'G' && y == 'C')
	}
	maxRun := 0
	for shift := -len(b) + 1; shift < len(a); shift++ {
		run := 0
		for i := 0; i < len(a); i++ {
			j := len(b) - 1 - (i - shift)
			if j >= 0 && j < len(b) && comp(a[i], b[j]) {
				run++
				if run > maxRun {
					maxRun = run
				}
			} else {
				run = 0
			}
		}
	}
	dg := -1.2 * float64(maxRun)
	tm := float64(maxRun) * 5.2
	return dg, tm
}
