package multiplex

import (
	"context"
	"testing"
)

func TestComputeMatrixAndSelectPanel(t *testing.T) {
	res, err := ComputeMatrix(context.Background(), nil, MatrixRequest{
		Primers: []NamedPrimer{
			{Name: "GAPDH_F", Sequence: "GAGTCAACGGATTTGGTCGT"},
			{Name: "GAPDH_R", Sequence: "GACAAGCTTCCCGTTCTCAG"},
			{Name: "BAD_DIMER", Sequence: "ACGACCAAATCCGTTGACTC"}, // exact revcomp of GAPDH_F
		},
		MaxDimerDG: -6.0,
		MaxDimerTm: 45.0,
	})
	if err != nil {
		t.Fatalf("ComputeMatrix failed: %v", err)
	}
	if res.TotalPairs != 6 {
		t.Fatalf("expected 6 upper-triangular pairs, got %d", res.TotalPairs)
	}
	if res.Compatible || res.IncompatibleCnt == 0 {
		t.Fatalf("expected cross-dimer conflict for exact revcomp primer, got compatible=%v", res.Compatible)
	}

	sel, err := SelectCompatiblePanel(context.Background(), nil, []LocusCandidates{
		{
			Locus: "GAPDH",
			Pairs: []CandidatePair{{ID: "p1", Forward: "GAGTCAACGGATTTGGTCGT", Reverse: "GACAAGCTTCCCGTTCTCAG"}},
		},
		{
			Locus: "ACTB",
			Pairs: []CandidatePair{
				{ID: "bad", Forward: "ACGACCAAATCCGTTGACTC", Reverse: "CTGAGAACGGGAAGCTTGTC"},
				{ID: "good", Forward: "CATGTACGTTGCTATCCAGGC", Reverse: "CTCCTTAATGTCACGCACGAT"},
			},
		},
	}, -6.0, 45.0)
	if err != nil {
		t.Fatalf("SelectCompatiblePanel failed: %v", err)
	}
	if sel.Selected["ACTB"].ID != "good" {
		t.Fatalf("expected selector to pick compatible pair 'good', got %q", sel.Selected["ACTB"].ID)
	}
}
