package cloning

import "testing"

func TestScanAllEnzymesTypeIISAndCircularOriginWrap(t *testing.T) {
	// Plant EcoRI split across circular origin: ends with "GAA" and starts with "TTC"
	// Plus BsaI on '+' strand ("GGTCTC") and '-' strand ("GAGACC"), and BamHI twice ("GGATCC")
	seq := "TTCAAAAAAAAAAAAAAAAAA" + "GGTCTC" + "TTTTTTTTTT" + "GAGACC" + "CCCCCCCC" + "GGATCC" + "AAAA" + "GGATCC" + "AAAAAAGAA"

	res, err := ScanAllEnzymes(seq, true)
	if err != nil {
		t.Fatalf("ScanAllEnzymes failed: %v", err)
	}
	if len(res.UniqueCutters)+len(res.MultiCutters)+len(res.NonCutters) != len(EnzymeCatalog) {
		t.Fatalf("enzyme partition mismatch: %d+%d+%d != %d", len(res.UniqueCutters), len(res.MultiCutters), len(res.NonCutters), len(EnzymeCatalog))
	}

	var ecoRIUnique, bsaIBothStrands, bamHIMulti bool
	for _, u := range res.UniqueCutters {
		if u.Name == "EcoRI" && u.CutCount == 1 {
			ecoRIUnique = true
		}
	}
	for _, m := range res.MultiCutters {
		if m.Name == "BsaI" && m.CutCount == 2 {
			hasPlus, hasMinus := false, false
			for _, c := range m.Cuts {
				if c.Strand == "+" {
					hasPlus = true
				}
				if c.Strand == "-" {
					hasMinus = true
				}
			}
			bsaIBothStrands = hasPlus && hasMinus
		}
		if m.Name == "BamHI" && m.CutCount == 2 {
			bamHIMulti = true
		}
	}
	if !ecoRIUnique {
		t.Errorf("expected EcoRI wrapping circular origin to be detected as unique cutter")
	}
	if !bsaIBothStrands {
		t.Errorf("expected non-palindromic Type-IIS BsaI to be detected on both + and - strands")
	}
	if !bamHIMulti {
		t.Errorf("expected BamHI to be detected as 2-cut multi-cutter")
	}
}
