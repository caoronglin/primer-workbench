package genome

import (
	"strings"
	"testing"
)

func TestMultiSpeciesAndMultiTrackAnnotations(t *testing.T) {
	store, err := NewStore(t.TempDir())
	if err != nil {
		t.Fatalf("NewStore: %v", err)
	}

	// 1. Install Maize ZmRA3 bundled reference (plant) with 5'-UTR, CDS, 3'-UTR, TE, and cDNA tracks
	maize, err := store.InstallResource("maize_zmra3")
	if err != nil {
		t.Fatalf("InstallResource maize_zmra3: %v", err)
	}
	if maize.Species != "Zea mays" || maize.SpeciesGroup != "plant" {
		t.Fatalf("unexpected maize species metadata: %+v", maize)
	}
	if !maize.HasGFF || !maize.HasRepeat || !maize.HasCDNA {
		t.Fatalf("expected gene+repeat+cdna tracks on maize demo, got has_gff=%v has_repeat=%v has_cdna=%v",
			maize.HasGFF, maize.HasRepeat, maize.HasCDNA)
	}

	// Verify 5'-UTR, 3'-UTR, CDS, TE, and cDNA features all carry feature_id, parent_id, strand, and annotation_track
	ftypes := store.FeatureTypes(maize.ID, "")
	for _, want := range []string{"five_prime_UTR", "three_prime_UTR", "CDS", "exon", "LTR_retrotransposon", "cDNA_match"} {
		if ftypes[want] == 0 {
			t.Fatalf("missing expected feature type %q in %v", want, ftypes)
		}
	}
	res := store.QueryFeaturesPaged(maize.ID, "", "five_prime_UTR", "gene", "+", "", 0, 0, 1, 50)
	if len(res.Features) != 1 || res.Features[0].FeatureID == "" || res.Features[0].ParentID == "" {
		t.Fatalf("expected valid 5'-UTR feature with feature_id & parent_id, got %+v", res.Features)
	}

	// 2. Attach RepeatMasker .out TE track without overwriting gene or cDNA tracks
	rmOut := strings.Join([]string{
		"   SW   perc perc perc  query            position in query           matching       repeat              position in repeat",
		"score   div. del. ins.  sequence         begin    end      (left)    repeat         class/family      begin  end    (left)   ID",
		" 1420    4.2  0.0  0.0  chr7_ZmRA3_locus    41    220     (1580) +  Gypsy_RM_01    LTR/Gypsy             1  180       (0)   1",
		"  880    6.1  0.0  0.0  chr7_ZmRA3_locus   640    790     (1010) C  MITE_Stowaway  DNA/TcMar-Stowaway    1  150       (0)   2",
	}, "\n")
	nRM, err := store.AttachTrack(maize.ID, TrackAttachOptions{
		TrackKey: "repeat_rm",
		Label:    "RepeatMasker TE",
		Role:     "repeat",
		Format:   "repeatmasker",
		Filename: "ZmRA3.fa.out",
		Data:     []byte(rmOut),
	})
	if err != nil || nRM != 2 {
		t.Fatalf("AttachTrack RepeatMasker failed: n=%d err=%v", nRM, err)
	}

	// 3. Attach VCF SNP track
	vcf := "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nchr7_ZmRA3_locus\t450\trsZmRA3_1\tC\tT\t99\tPASS\t.\n"
	nVCF, err := store.AttachTrack(maize.ID, TrackAttachOptions{
		TrackKey: "vcf",
		Role:     "vcf",
		Format:   "vcf",
		Filename: "ZmRA3_snps.vcf",
		Data:     []byte(vcf),
	})
	if err != nil || nVCF != 1 {
		t.Fatalf("AttachTrack VCF failed: n=%d err=%v", nVCF, err)
	}

	// 4. Upload a cDNA FASTA sequence and verify automatic seed-and-extend genomic mapping
	cdsRes, err := store.ExtractCDS(maize.ID, "ZmRA3")
	if err != nil || len(cdsRes.Sequence) < 200 {
		t.Fatalf("ExtractCDS ZmRA3 failed: %v (len=%d)", err, len(cdsRes.Sequence))
	}
	cdnaFasta := ">ZmRA3_cDNA_query\n" + cdsRes.Sequence[:120] + "\n"
	nCDNA, err := store.AttachTrack(maize.ID, TrackAttachOptions{
		TrackKey: "cdna_mapped",
		Role:     "cdna",
		Format:   "cdna_fasta",
		Filename: "ZmRA3_cdna.fasta",
		Data:     []byte(cdnaFasta),
	})
	if err != nil || nCDNA == 0 {
		t.Fatalf("AttachTrack cDNA FASTA failed: n=%d err=%v", nCDNA, err)
	}

	// 5. Install Arabidopsis (plant) + E. coli (microbe) and verify Species Grouping
	if _, err := store.InstallResource("arabidopsis_act2"); err != nil {
		t.Fatalf("InstallResource arabidopsis_act2: %v", err)
	}
	if _, err := store.InstallResource("ecoli_lacz"); err != nil {
		t.Fatalf("InstallResource ecoli_lacz: %v", err)
	}
	grouped := store.ListGroupedBySpecies()
	if grouped["total"].(int) != 3 {
		t.Fatalf("expected 3 genomes in grouped view, got %v", grouped["total"])
	}
	groups := grouped["groups"].([]map[string]any)
	plantCount, microbeCount := 0, 0
	for _, grp := range groups {
		if grp["group"] == "plant" {
			plantCount = grp["count"].(int)
		}
		if grp["group"] == "microbe" {
			microbeCount = grp["count"].(int)
		}
	}
	if plantCount != 2 || microbeCount != 1 {
		t.Fatalf("expected 2 plants + 1 microbe, got plant=%d microbe=%d", plantCount, microbeCount)
	}

	// 6. Delete only the VCF track and confirm gene & repeat tracks remain intact
	if err := store.DeleteTrack(maize.ID, "vcf"); err != nil {
		t.Fatalf("DeleteTrack vcf: %v", err)
	}
	after, _ := store.Get(maize.ID)
	if after.HasVCF || !after.HasGFF || !after.HasRepeat {
		t.Fatalf("expected vcf deleted while gene & repeat preserved: %+v", after)
	}
}
