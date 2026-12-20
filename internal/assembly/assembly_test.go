package assembly

import (
	"context"
	"strings"
	"testing"
)

func TestDesignGibsonAndGoldenGate(t *testing.T) {
	frag1 := "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCA"
	frag2 := "ATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCT"
	frag3 := "TGTCATCAATGGAAATCCCATCACCATCTTCCAGGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGC"

	gRes, err := DesignGibson(context.Background(), nil, GibsonRequest{
		Fragments: []FragmentInput{
			{Name: "Vector", Sequence: frag1},
			{Name: "InsertA", Sequence: frag2},
			{Name: "InsertB", Sequence: frag3},
		},
		Circular:        true,
		TargetOverlapTm: 50.0,
		MinOverlap:      15,
		MaxOverlap:      30,
	})
	if err != nil {
		t.Fatalf("DesignGibson failed: %v", err)
	}
	if len(gRes.Primers) != 6 || len(gRes.Junctions) != 3 {
		t.Fatalf("expected 6 primers and 3 circular junctions, got %d / %d", len(gRes.Primers), len(gRes.Junctions))
	}
	for _, j := range gRes.Junctions {
		if j.Length < 15 || j.Length > 30 {
			t.Fatalf("overlap length %d out of [15,30]", j.Length)
		}
	}

	ggRes, err := DesignGoldenGate(context.Background(), nil, GoldenGateRequest{
		Fragments: []FragmentInput{
			{Name: "Promoter", Sequence: frag1 + "GGTCTC" + "AAAA"}, // intentional internal BsaI site
			{Name: "CDS", Sequence: frag2},
			{Name: "Terminator", Sequence: frag3},
		},
		Enzyme:   "BsaI",
		Circular: true,
	})
	if err != nil {
		t.Fatalf("DesignGoldenGate failed: %v", err)
	}
	if !ggRes.AllOrthogonal || ggRes.FidelityScore < 0.90 {
		t.Fatalf("expected orthogonal overhangs with fidelity >= 0.90, got ortho=%v score=%.3f", ggRes.AllOrthogonal, ggRes.FidelityScore)
	}
	if len(ggRes.InternalSiteAlerts) != 1 || !strings.Contains(ggRes.InternalSiteAlerts[0], "Promoter") {
		t.Fatalf("expected internal BsaI alert for Promoter, got %v", ggRes.InternalSiteAlerts)
	}
}
