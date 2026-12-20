package cloning

import (
	"strings"
	"testing"

	"github.com/caoronglin/primer/internal/sequence"
)

func TestListPlasmidFeatures(t *testing.T) {
	res, err := ListPlasmidFeatures("", "", false)
	if err != nil {
		t.Fatalf("ListPlasmidFeatures failed: %v", err)
	}
	if res.TotalCount != 314 {
		t.Fatalf("expected 314 features, got %d", res.TotalCount)
	}
	if len(res.Categories) != 20 {
		t.Fatalf("expected 20 categories, got %d", len(res.Categories))
	}
	if res.License != "MIT" {
		t.Fatalf("expected MIT license, got %s", res.License)
	}

	fp, err := ListPlasmidFeatures("fluorescent_proteins", "EGFP", true)
	if err != nil {
		t.Fatalf("filtered ListPlasmidFeatures failed: %v", err)
	}
	if fp.MatchedCount == 0 {
		t.Fatalf("expected EGFP in fluorescent_proteins")
	}
	if fp.Features[0].Sequence == "" {
		t.Fatalf("expected sequence when includeSeq=true")
	}
}

func TestAnnotatePlasmidCircularAndStrands(t *testing.T) {
	lib, err := loadFeatureLibrary()
	if err != nil {
		t.Fatalf("loadFeatureLibrary: %v", err)
	}
	findByID := func(id string) PlasmidFeature {
		for _, f := range lib.Features {
			if f.ID == id {
				return f
			}
		}
		t.Fatalf("feature %q not found in library", id)
		return PlasmidFeature{}
	}

	// Pick 4 real features from the embedded library
	var fPromoter, fFluoro, fOri, fPrimer PlasmidFeature
	for _, f := range lib.Features {
		if f.Category == "bacterial_promoters" && f.Length >= 18 && fPromoter.ID == "" {
			fPromoter = f
		}
		if f.Category == "fluorescent_proteins" && fFluoro.ID == "" {
			fFluoro = f
		}
		if f.Category == "origins" && f.Length >= 200 && f.Length <= 800 && fOri.ID == "" {
			fOri = f
		}
		if f.Category == "primer_binding_sites" && fPrimer.ID == "" {
			fPrimer = f
		}
	}
	_ = findByID(fPromoter.ID)

	// Introduce 2 SNPs into fFluoro and place it on the reverse strand (-)
	fluoroMut := []byte(fFluoro.fwdUpper)
	if fluoroMut[40] == 'A' {
		fluoroMut[40] = 'T'
	} else {
		fluoroMut[40] = 'A'
	}
	if fluoroMut[120] == 'G' {
		fluoroMut[120] = 'C'
	} else {
		fluoroMut[120] = 'G'
	}
	fluoroRC := sequence.ReverseComplement(string(fluoroMut))

	// Split fOri across the circular origin (last 100 bp at start, rest at end)
	splitAt := len(fOri.fwdUpper) - 100
	oriTail := fOri.fwdUpper[splitAt:]
	oriHead := fOri.fwdUpper[:splitAt]

	spacer := strings.Repeat("ACGTAGCTAG", 12) // 120 bp neutral spacer
	plasmid := oriTail + spacer + fPromoter.fwdUpper + spacer + fluoroRC + spacer + fPrimer.fwdUpper + spacer + oriHead

	circ := true
	res, err := AnnotatePlasmid(AnnotateRequest{
		SequenceName: "pTest-Plasmid",
		Sequence:     plasmid,
		Circular:     &circ,
		MinIdentity:  0.95,
	})
	if err != nil {
		t.Fatalf("AnnotatePlasmid failed: %v", err)
	}

	found := map[string]AnnotatedFeature{}
	for _, h := range res.Features {
		found[h.ID] = h
	}

	if h, ok := found[fPromoter.ID]; !ok || h.Strand != "+" {
		t.Errorf("expected promoter %s on + strand, got ok=%v hit=%+v", fPromoter.ID, ok, h)
	}
	if h, ok := found[fFluoro.ID]; !ok || h.Strand != "-" || h.Mismatches != 2 {
		t.Errorf("expected mutated fluorescent protein %s on - strand with 2 mm, got ok=%v hit=%+v", fFluoro.ID, ok, h)
	}
	if h, ok := found[fOri.ID]; !ok || !h.WrapsOrigin {
		t.Errorf("expected origin %s to wrap circular origin, got ok=%v hit=%+v", fOri.ID, ok, h)
	}
	if !strings.Contains(res.GFF3, "##gff-version 3") {
		t.Errorf("expected valid GFF3 output")
	}
}
