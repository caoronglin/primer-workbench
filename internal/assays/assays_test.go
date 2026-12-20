package assays

import (
	"context"
	"strings"
	"testing"
)

func TestDesignSNPArmsAndKASP(t *testing.T) {
	seq := "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCAATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCTTGTCATCA"
	// SNP at index 40 (base is 'A', alt is 'G')
	res, err := DesignSNPArms(context.Background(), nil, SNPArmsRequest{
		Sequence:            seq,
		SNPPosition:         40,
		RefAllele:           "A",
		AltAllele:           "G",
		Mode:                "kasp",
		DestabilizeMismatch: true,
		TargetTm:            60.0,
		ProductSize:         100,
	})
	if err != nil {
		t.Fatalf("DesignSNPArms failed: %v", err)
	}
	if len(res.Primers) != 3 {
		t.Fatalf("expected 3 KASP primers, got %d", len(res.Primers))
	}
	if !strings.HasPrefix(res.Primers[0].FullSequence, kaspTailFAM) || !strings.HasSuffix(res.Primers[0].Core, "A") {
		t.Fatalf("unexpected FAM ref primer: %+v", res.Primers[0])
	}
	if !strings.HasPrefix(res.Primers[1].FullSequence, kaspTailHEX) || !strings.HasSuffix(res.Primers[1].Core, "G") {
		t.Fatalf("unexpected HEX alt primer: %+v", res.Primers[1])
	}
}
