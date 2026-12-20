package assays

import (
	"context"
	"fmt"
	"sort"
	"strings"

	"github.com/caoronglin/primer/internal/genome"
	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
)

// ExonJunctionRequest designs RT-qPCR primers spanning exon-exon junctions to prevent gDNA amplification.
type ExonJunctionRequest struct {
	GenomeID      string   `json:"genome_id,omitempty"`
	GeneID        string   `json:"gene_id,omitempty"`
	ExonSequences []string `json:"exon_sequences,omitempty"` // optional direct exon list if no genome_id
	MinProduct    int      `json:"min_product"`              // default 70
	MaxProduct    int      `json:"max_product"`              // default 200
	OptTm         float64  `json:"opt_tm"`                   // default 60.0
}

// ExonJunctionResult reports spliced transcript junctions and Primer3 junction-spanning primer pairs.
type ExonJunctionResult struct {
	GeneID            string                `json:"gene_id"`
	ExonCount         int                   `json:"exon_count"`
	TranscriptLength  int                   `json:"transcript_length"`
	JunctionPositions []int                 `json:"junction_positions"`
	IntronSizes       []int                 `json:"intron_sizes,omitempty"`
	Design            *primer3.DesignResult `json:"design"`
}

// DesignExonJunction splices exons from a stored GFF3 genome (or explicit exon list) and calls Primer3 2.6.1
// with SEQUENCE_OVERLAP_JUNCTION_LIST to force primers across exon-exon boundaries.
func DesignExonJunction(ctx context.Context, eng *primer3.Engine, store *genome.Store, req ExonJunctionRequest) (*ExonJunctionResult, error) {
	var exonSeqs []string
	var intronSizes []int
	geneLabel := strings.TrimSpace(req.GeneID)

	if len(req.ExonSequences) >= 2 {
		for i, s := range req.ExonSequences {
			c, err := sequence.CleanDNA(s, false)
			if err != nil || len(c) < 20 {
				return nil, fmt.Errorf("exon %d must be >= 20 bp valid DNA", i+1)
			}
			exonSeqs = append(exonSeqs, c)
		}
		if geneLabel == "" {
			geneLabel = "custom_transcript"
		}
	} else if req.GenomeID != "" && geneLabel != "" && store != nil {
		feats := store.QueryFeatures(req.GenomeID, "", "", "", 0, 0, 50000)
		needle := strings.ToLower(geneLabel)
		matchIDs := map[string]bool{needle: true}
		for _, f := range feats {
			if strings.ToLower(f.ID) == needle || strings.ToLower(f.Name) == needle {
				if f.ID != "" {
					matchIDs[strings.ToLower(f.ID)] = true
				}
			}
		}
		for _, f := range feats {
			if f.Parent != "" && matchIDs[strings.ToLower(f.Parent)] && f.ID != "" {
				matchIDs[strings.ToLower(f.ID)] = true
			}
		}
		var exons []genome.Feature
		for _, f := range feats {
			t := strings.ToLower(f.Type)
			if (t == "exon" || t == "cds") && (matchIDs[strings.ToLower(f.Parent)] || matchIDs[strings.ToLower(f.ID)]) {
				exons = append(exons, f)
			}
		}
		if len(exons) < 2 {
			return nil, fmt.Errorf("gene %q has fewer than 2 annotated exons/CDS segments", geneLabel)
		}
		sort.Slice(exons, func(i, j int) bool { return exons[i].Start < exons[j].Start })
		strand := exons[0].Strand
		for i, ex := range exons {
			chunk, err := store.GetRegion(req.GenomeID, ex.SeqID, int64(ex.Start), int64(ex.End))
			if err != nil {
				return nil, err
			}
			exonSeqs = append(exonSeqs, chunk)
			if i > 0 {
				intron := ex.Start - exons[i-1].End
				if intron < 0 {
					intron = 0
				}
				intronSizes = append(intronSizes, intron)
			}
		}
		if strand == "-" {
			for i, j := 0, len(exonSeqs)-1; i < j; i, j = i+1, j-1 {
				exonSeqs[i], exonSeqs[j] = sequence.ReverseComplement(exonSeqs[j]), sequence.ReverseComplement(exonSeqs[i])
			}
			if len(exonSeqs)%2 == 1 {
				mid := len(exonSeqs) / 2
				exonSeqs[mid] = sequence.ReverseComplement(exonSeqs[mid])
			}
		}
	} else {
		return nil, fmt.Errorf("provide either >= 2 exon_sequences or genome_id + gene_id")
	}

	var spliced strings.Builder
	var junctions []int
	for i, ex := range exonSeqs {
		spliced.WriteString(ex)
		if i < len(exonSeqs)-1 {
			junctions = append(junctions, spliced.Len())
		}
	}
	transcript := spliced.String()
	if req.MinProduct <= 0 {
		req.MinProduct = 70
	}
	if req.MaxProduct <= req.MinProduct {
		req.MaxProduct = 200
	}
	if req.OptTm <= 0 {
		req.OptTm = 60.0
	}

	jStrs := make([]string, len(junctions))
	for i, j := range junctions {
		jStrs[i] = fmt.Sprintf("%d", j)
	}

	rec := primer3.Record{
		"SEQUENCE_ID":                    geneLabel + "_exon_junction",
		"SEQUENCE_TEMPLATE":              transcript,
		"PRIMER_TASK":                    "generic",
		"PRIMER_PRODUCT_SIZE_RANGE":      fmt.Sprintf("%d-%d", req.MinProduct, req.MaxProduct),
		"PRIMER_OPT_TM":                  fmt.Sprintf("%.1f", req.OptTm),
		"PRIMER_MIN_TM":                  fmt.Sprintf("%.1f", req.OptTm-3.0),
		"PRIMER_MAX_TM":                  fmt.Sprintf("%.1f", req.OptTm+3.0),
		"SEQUENCE_OVERLAP_JUNCTION_LIST": strings.Join(jStrs, " "),
		"PRIMER_MIN_3_PRIME_OVERLAP_OF_JUNCTION": "4",
		"PRIMER_MIN_5_PRIME_OVERLAP_OF_JUNCTION": "6",
		"PRIMER_NUM_RETURN":              "5",
	}
	raw, err := eng.RunBoulder(ctx, rec)
	if err != nil {
		return nil, err
	}
	res := primer3.ParseDesignResult(raw, transcript, eng.Version(), false)

	return &ExonJunctionResult{
		GeneID:            geneLabel,
		ExonCount:         len(exonSeqs),
		TranscriptLength:  len(transcript),
		JunctionPositions: junctions,
		IntronSizes:       intronSizes,
		Design:            res,
	}, nil
}

// SNPArmsRequest configures allele-specific ARMS-PCR or KASP genotyping primer design.
type SNPArmsRequest struct {
	Sequence            string  `json:"sequence"`
	SNPPosition         int     `json:"snp_position"`          // 0-based index of the SNP in sequence
	RefAllele           string  `json:"ref_allele"`            // single base A/C/G/T
	AltAllele           string  `json:"alt_allele"`            // single base A/C/G/T
	Mode                string  `json:"mode"`                  // "kasp" (default) or "arms"
	DestabilizeMismatch bool    `json:"destabilize_mismatch"`  // add deliberate -2/-3 mismatch per Little 1995
	TargetTm            float64 `json:"target_tm"`             // default 60.0
	ProductSize         int     `json:"product_size"`          // default 100
}

// AllelePrimer describes one allele-specific or common genotyping primer.
type AllelePrimer struct {
	Role         string  `json:"role"` // "allele_ref_fam", "allele_alt_hex", "common_reverse"
	Tail         string  `json:"tail,omitempty"`
	Core         string  `json:"core"`
	FullSequence string  `json:"full_sequence"`
	CoreTm       float64 `json:"core_tm"`
	GCPercent    float64 `json:"gc_percent"`
}

// SNPArmsResult returns the complete 3-primer ARMS/KASP genotyping assay.
type SNPArmsResult struct {
	Mode          string         `json:"mode"`
	SNPPosition   int            `json:"snp_position"`
	RefAllele     string         `json:"ref_allele"`
	AltAllele     string         `json:"alt_allele"`
	ProductSize   int            `json:"product_size"`
	Destabilized  bool           `json:"destabilized"`
	Primers       []AllelePrimer `json:"primers"`
	Note          string         `json:"note"`
}

// Standard KASP universal 5' fluorescence tails (FAM & HEX).
const (
	kaspTailFAM = "GAAGGTGACCAAGTTCATGCT"
	kaspTailHEX = "GAAGGTCGGAGTCAACGGATT"
)

// DesignSNPArms designs a 3-primer allele-specific genotyping assay (KASP or Tetra-ARMS style).
func DesignSNPArms(ctx context.Context, th *primer3.ThermoEngine, req SNPArmsRequest) (*SNPArmsResult, error) {
	tmpl, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		return nil, err
	}
	if req.SNPPosition < 22 || req.SNPPosition >= len(tmpl)-45 {
		return nil, fmt.Errorf("snp_position %d must leave >=22 bp upstream and >=45 bp downstream", req.SNPPosition)
	}
	refA := strings.ToUpper(strings.TrimSpace(req.RefAllele))
	altA := strings.ToUpper(strings.TrimSpace(req.AltAllele))
	if len(refA) != 1 || len(altA) != 1 || refA == altA {
		return nil, fmt.Errorf("ref_allele and alt_allele must be distinct single bases")
	}
	mode := strings.ToLower(strings.TrimSpace(req.Mode))
	if mode != "arms" {
		mode = "kasp"
	}
	if req.TargetTm <= 0 {
		req.TargetTm = 60.0
	}
	if req.ProductSize < 60 {
		req.ProductSize = 100
	}

	tp := primer3.DefaultThermoParams()
	pickAlleleCore := func(allele byte) (string, float64) {
		bestSeq, bestTm, bestDiff := "", 0.0, 1e9
		for l := 18; l <= 26 && req.SNPPosition-l+1 >= 0; l++ {
			b := []byte(tmpl[req.SNPPosition-l+1 : req.SNPPosition+1])
			b[len(b)-1] = allele
			if req.DestabilizeMismatch && len(b) >= 4 {
				// Little (1995) deliberate mismatch at -3 from 3' end (strong purine/pyrimidine swap)
				b[len(b)-3] = destabilizeBase(b[len(b)-3])
			}
			cand := string(b)
			tm := calcTm(ctx, th, cand, tp)
			diff := tm - req.TargetTm
			if diff < 0 {
				diff = -diff
			}
			if diff < bestDiff {
				bestDiff, bestSeq, bestTm = diff, cand, tm
			}
		}
		return bestSeq, bestTm
	}

	refCore, refTm := pickAlleleCore(refA[0])
	altCore, altTm := pickAlleleCore(altA[0])

	// Pick common reverse primer downstream at ~ProductSize
	revEnd := req.SNPPosition + req.ProductSize - len(refCore) + 1
	if revEnd > len(tmpl) {
		revEnd = len(tmpl)
	}
	if revEnd < req.SNPPosition+30 {
		revEnd = req.SNPPosition + 30
	}
	bestRev, bestRevTm, bestRevDiff := "", 0.0, 1e9
	for l := 18; l <= 25 && revEnd-l > req.SNPPosition+5; l++ {
		cand := sequence.ReverseComplement(tmpl[revEnd-l : revEnd])
		tm := calcTm(ctx, th, cand, tp)
		diff := tm - req.TargetTm
		if diff < 0 {
			diff = -diff
		}
		if diff < bestRevDiff {
			bestRevDiff, bestRev, bestRevTm = diff, cand, tm
		}
	}

	refTail, altTail := "", ""
	refRole, altRole := "allele_ref_arms", "allele_alt_arms"
	if mode == "kasp" {
		refTail, altTail = kaspTailFAM, kaspTailHEX
		refRole, altRole = "allele_ref_fam", "allele_alt_hex"
	}

	actualProd := revEnd - (req.SNPPosition - len(refCore) + 1)
	return &SNPArmsResult{
		Mode:         mode,
		SNPPosition:  req.SNPPosition,
		RefAllele:    refA,
		AltAllele:    altA,
		ProductSize:  actualProd,
		Destabilized: req.DestabilizeMismatch,
		Primers: []AllelePrimer{
			{
				Role:         refRole,
				Tail:         refTail,
				Core:         refCore,
				FullSequence: refTail + refCore,
				CoreTm:       refTm,
				GCPercent:    primer3.CalcGCPercent(refCore),
			},
			{
				Role:         altRole,
				Tail:         altTail,
				Core:         altCore,
				FullSequence: altTail + altCore,
				CoreTm:       altTm,
				GCPercent:    primer3.CalcGCPercent(altCore),
			},
			{
				Role:         "common_reverse",
				Core:         bestRev,
				FullSequence: bestRev,
				CoreTm:       bestRevTm,
				GCPercent:    primer3.CalcGCPercent(bestRev),
			},
		},
		Note: fmt.Sprintf("3'-terminal base discriminates %s/%s at pos %d (mode=%s, -3 destabilizing mismatch=%v).", refA, altA, req.SNPPosition, mode, req.DestabilizeMismatch),
	}, nil
}

func destabilizeBase(b byte) byte {
	switch b {
	case 'A':
		return 'C'
	case 'T':
		return 'G'
	case 'C':
		return 'A'
	case 'G':
		return 'T'
	default:
		return 'A'
	}
}

func calcTm(ctx context.Context, th *primer3.ThermoEngine, seq string, tp primer3.ThermoParams) float64 {
	if th != nil {
		if tm, err := th.CalcTm(ctx, seq, tp); err == nil {
			return tm
		}
	}
	gc := primer3.CalcGCPercent(seq)
	return 64.9 + 41.0*(gc/100.0-16.4/float64(len(seq)))
}
