package cloning

import (
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/sequence"
)

//go:embed data/genepad_features.json
var genepadFeaturesRaw []byte

// FeatureSource records NCBI or curated provenance for a plasmid feature.
type FeatureSource struct {
	Kind       string `json:"kind"`
	Accession  string `json:"accession,omitempty"`
	RecordName string `json:"record_name,omitempty"`
	Location   string `json:"location,omitempty"`
	Reference  string `json:"reference,omitempty"`
}

// PlasmidFeature is a single entry in the embedded GenePad common features library (MIT).
type PlasmidFeature struct {
	ID          string        `json:"id"`
	Name        string        `json:"name"`
	AKA         []string      `json:"aka,omitempty"`
	Category    string        `json:"category"`
	FeatureType string        `json:"feature_type"`
	Length      int           `json:"length"`
	Sequence    string        `json:"sequence,omitempty"`
	Source      FeatureSource `json:"source"`
	Note        string        `json:"note,omitempty"`

	// Precomputed uppercase forward & reverse-complement sequences for fast scanning.
	fwdUpper string
	revUpper string
}

type rawFeatureLibrary struct {
	Library      string           `json:"library"`
	Version      int              `json:"version"`
	Categories   []string         `json:"categories"`
	FeatureCount int              `json:"feature_count"`
	Features     []PlasmidFeature `json:"features"`
}

// CategorySummary describes one of the 20 plasmid feature categories.
type CategorySummary struct {
	Key     string `json:"key"`
	LabelZH string `json:"label_zh"`
	Color   string `json:"color"`
	Count   int    `json:"count"`
}

// FeatureLibraryResponse is returned by GET /api/v1/cloning/features.
type FeatureLibraryResponse struct {
	Library      string            `json:"library"`
	License      string            `json:"license"`
	SourceURL    string            `json:"source_url"`
	Version      int               `json:"version"`
	TotalCount   int               `json:"total_count"`
	MatchedCount int               `json:"matched_count"`
	Categories   []CategorySummary `json:"categories"`
	Features     []PlasmidFeature  `json:"features"`
}

// AnnotateRequest configures automatic plasmid feature annotation.
type AnnotateRequest struct {
	SequenceName string   `json:"sequence_name,omitempty"`
	Sequence     string   `json:"sequence"`
	Circular     *bool    `json:"circular,omitempty"`     // default true
	MinIdentity  float64  `json:"min_identity,omitempty"` // default 0.95 (0.80..1.00)
	Categories   []string `json:"categories,omitempty"`   // empty = all 20 categories
	Deduplicate  *bool    `json:"deduplicate,omitempty"`  // default true
}

// AnnotatedFeature represents a detected plasmid element on the query sequence.
type AnnotatedFeature struct {
	ID            string        `json:"id"`
	Name          string        `json:"name"`
	AKA           []string      `json:"aka,omitempty"`
	Category      string        `json:"category"`
	CategoryLabel string        `json:"category_label"`
	FeatureType   string        `json:"feature_type"`
	Color         string        `json:"color"`
	Start         int           `json:"start"`        // 0-based start on plasmid
	End           int           `json:"end"`          // 0-based exclusive end (wraps modulo length if WrapsOrigin)
	Length        int           `json:"length"`
	Strand        string        `json:"strand"`       // "+" or "-"
	Identity      float64       `json:"identity"`     // 0..100 (%)
	Mismatches    int           `json:"mismatches"`
	WrapsOrigin   bool          `json:"wraps_origin,omitempty"`
	Source        FeatureSource `json:"source"`
	Note          string        `json:"note,omitempty"`
}

// AnnotateResult summarizes automatic plasmid annotation.
type AnnotateResult struct {
	SequenceName   string             `json:"sequence_name"`
	SequenceLength int                `json:"sequence_length"`
	Circular       bool               `json:"circular"`
	MinIdentity    float64            `json:"min_identity"`
	Library        string             `json:"library"`
	License        string             `json:"license"`
	LibraryCount   int                `json:"library_count"`
	FeatureCount   int                `json:"feature_count"`
	CategoryCounts map[string]int     `json:"category_counts"`
	Features       []AnnotatedFeature `json:"features"`
	GFF3           string             `json:"gff3"`
	ElapsedMs      float64            `json:"elapsed_ms"`
}

var categoryMeta = map[string][2]string{
	"antibiotic_resistance": {"抗性基因", "#b45309"},
	"origins":               {"复制起始点 (ori)", "#0f766e"},
	"bacterial_promoters":   {"原核启动子", "#0d9488"},
	"bacterial_terminators": {"原核终止子", "#64748b"},
	"bacterial_regulatory":  {"原核调控元件", "#475569"},
	"mammalian_promoters":   {"哺乳动物启动子", "#0284c7"},
	"mammalian_terminators": {"哺乳动物终止子/polyA", "#64748b"},
	"mammalian_regulatory":  {"哺乳动物调控元件", "#0369a1"},
	"yeast_elements":        {"酵母元件", "#a16207"},
	"plant_elements":        {"植物载体元件", "#15803d"},
	"insect_elements":       {"昆虫表达元件", "#65a30d"},
	"igem_parts":            {"iGEM 标准元件", "#0e7490"},
	"aav_elements":          {"AAV 病毒元件", "#7c3aed"},
	"viral_elements":        {"慢病毒/逆转录元件", "#6d28d9"},
	"protein_tags":          {"蛋白标签/切割位点", "#be185d"},
	"fluorescent_proteins":  {"荧光蛋白", "#16a34a"},
	"reporter_enzymes":      {"报告酶", "#059669"},
	"recombination_sites":   {"重组位点 (loxP/FRT/att)", "#dc2626"},
	"primer_binding_sites":  {"通用测序引物位点", "#4f46e5"},
	"misc_features":         {"CRISPR / 其他功能元件", "#334155"},
}

var (
	libOnce sync.Once
	libData rawFeatureLibrary
	libErr  error
)

func loadFeatureLibrary() (*rawFeatureLibrary, error) {
	libOnce.Do(func() {
		if err := json.Unmarshal(genepadFeaturesRaw, &libData); err != nil {
			libErr = fmt.Errorf("failed to parse embedded genepad_features.json: %w", err)
			return
		}
		for i := range libData.Features {
			up := strings.ToUpper(strings.TrimSpace(libData.Features[i].Sequence))
			libData.Features[i].fwdUpper = up
			libData.Features[i].revUpper = sequence.ReverseComplement(up)
			if libData.Features[i].Length == 0 {
				libData.Features[i].Length = len(up)
			}
		}
	})
	if libErr != nil {
		return nil, libErr
	}
	return &libData, nil
}

func categoryLabelAndColor(cat string) (string, string) {
	if meta, ok := categoryMeta[cat]; ok {
		return meta[0], meta[1]
	}
	return cat, "#475569"
}

// ListPlasmidFeatures browses or searches the embedded 314-feature GenePad library.
func ListPlasmidFeatures(category, query string, includeSeq bool) (*FeatureLibraryResponse, error) {
	lib, err := loadFeatureLibrary()
	if err != nil {
		return nil, err
	}

	catCounts := make(map[string]int, len(lib.Categories))
	for _, f := range lib.Features {
		catCounts[f.Category]++
	}
	cats := make([]CategorySummary, 0, len(lib.Categories))
	for _, c := range lib.Categories {
		lbl, col := categoryLabelAndColor(c)
		cats = append(cats, CategorySummary{
			Key:     c,
			LabelZH: lbl,
			Color:   col,
			Count:   catCounts[c],
		})
	}

	catFilter := strings.TrimSpace(strings.ToLower(category))
	qFilter := strings.TrimSpace(strings.ToLower(query))

	matched := make([]PlasmidFeature, 0, len(lib.Features))
	for _, f := range lib.Features {
		if catFilter != "" && catFilter != "all" && strings.ToLower(f.Category) != catFilter {
			continue
		}
		if qFilter != "" {
			hit := strings.Contains(strings.ToLower(f.ID), qFilter) ||
				strings.Contains(strings.ToLower(f.Name), qFilter) ||
				strings.Contains(strings.ToLower(f.Note), qFilter) ||
				strings.Contains(strings.ToLower(f.Source.Accession), qFilter)
			if !hit {
				for _, alias := range f.AKA {
					if strings.Contains(strings.ToLower(alias), qFilter) {
						hit = true
						break
					}
				}
			}
			if !hit {
				continue
			}
		}
		cp := f
		if !includeSeq {
			cp.Sequence = ""
		}
		matched = append(matched, cp)
	}

	return &FeatureLibraryResponse{
		Library:      lib.Library,
		License:      "MIT",
		SourceURL:    "https://github.com/GenePad/genepad-commonfeatures",
		Version:      lib.Version,
		TotalCount:   len(lib.Features),
		MatchedCount: len(matched),
		Categories:   cats,
		Features:     matched,
	}, nil
}

// buildSeedIndex indexes k-mers of haystack for fast candidate lookup.
func buildSeedIndex(haystack string, k int) map[string][]int {
	if len(haystack) < k {
		return nil
	}
	idx := make(map[string][]int, len(haystack))
	limit := len(haystack) - k
	for i := 0; i <= limit; i++ {
		km := haystack[i : i+k]
		idx[km] = append(idx[km], i)
	}
	return idx
}

func scanFeatureOrientation(
	haystack string,
	origLen int,
	circular bool,
	idx8 map[string][]int,
	idx11 map[string][]int,
	featSeq string,
	minIdentity float64,
) []struct {
	start      int
	mismatches int
	identity   float64
} {
	flen := len(featSeq)
	if flen < 8 || flen > len(haystack) {
		return nil
	}
	if !circular && flen > origLen {
		return nil
	}
	if circular && flen > origLen {
		return nil
	}

	// Short features (< 18 bp) require exact match to avoid random false positives.
	maxMM := int(float64(flen) * (1.0 - minIdentity))
	if flen < 18 {
		maxMM = 0
	} else if flen < 25 && maxMM > 1 {
		maxMM = 1
	}

	var k int
	var idx map[string][]int
	if flen >= 20 {
		k = 11
		idx = idx11
	} else {
		k = 8
		idx = idx8
	}
	if idx == nil {
		return nil
	}

	// Choose evenly distributed seeds so at least one seed is error-free under maxMM.
	numSeeds := maxMM + 1
	if numSeeds < 2 {
		numSeeds = 2
	}
	if numSeeds > 24 {
		numSeeds = 24
	}
	maxOff := flen - k
	candSet := make(map[int]struct{}, 8)

	for s := 0; s < numSeeds; s++ {
		off := 0
		if numSeeds > 1 && maxOff > 0 {
			off = (s * maxOff) / (numSeeds - 1)
		}
		seed := featSeq[off : off+k]
		hits, ok := idx[seed]
		if !ok {
			continue
		}
		for _, h := range hits {
			start := h - off
			if start < 0 || start >= origLen {
				continue
			}
			if !circular && start+flen > origLen {
				continue
			}
			if start+flen > len(haystack) {
				continue
			}
			candSet[start] = struct{}{}
		}
	}

	if len(candSet) == 0 {
		return nil
	}

	var results []struct {
		start      int
		mismatches int
		identity   float64
	}
	for start := range candSet {
		mm := 0
		for i := 0; i < flen; i++ {
			if haystack[start+i] != featSeq[i] {
				mm++
				if mm > maxMM {
					break
				}
			}
		}
		if mm <= maxMM {
			idPct := float64(flen-mm) * 100.0 / float64(flen)
			if idPct+1e-9 >= minIdentity*100.0 {
				results = append(results, struct {
					start      int
					mismatches int
					identity   float64
				}{
					start:      start,
					mismatches: mm,
					identity:   float64(int(idPct*100+0.5)) / 100.0,
				})
			}
		}
	}
	return results
}

// AnnotatePlasmid scans a plasmid or vector DNA sequence against the embedded 314-feature GenePad library.
func AnnotatePlasmid(req AnnotateRequest) (*AnnotateResult, error) {
	t0 := time.Now()
	lib, err := loadFeatureLibrary()
	if err != nil {
		return nil, err
	}

	seq, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		return nil, fmt.Errorf("invalid plasmid sequence: %w", err)
	}
	if len(seq) < 20 {
		return nil, fmt.Errorf("sequence too short (%d bp; minimum 20 bp)", len(seq))
	}
	if len(seq) > 500_000 {
		return nil, fmt.Errorf("sequence too long for plasmid annotation (%d bp; maximum 500,000 bp)", len(seq))
	}

	circular := true
	if req.Circular != nil {
		circular = *req.Circular
	}
	minIdentity := req.MinIdentity
	if minIdentity <= 0 {
		minIdentity = 0.95
	}
	if minIdentity > 1.0 {
		minIdentity = minIdentity / 100.0
	}
	if minIdentity < 0.80 {
		minIdentity = 0.80
	}
	if minIdentity > 1.0 {
		minIdentity = 1.0
	}
	dedup := true
	if req.Deduplicate != nil {
		dedup = *req.Deduplicate
	}

	catAllowed := make(map[string]bool)
	for _, c := range req.Categories {
		c = strings.TrimSpace(strings.ToLower(c))
		if c != "" && c != "all" {
			catAllowed[c] = true
		}
	}

	origLen := len(seq)
	haystack := seq
	if circular {
		wrapLen := origLen
		if wrapLen > 7500 {
			wrapLen = 7500
		}
		haystack = seq + seq[:wrapLen]
	}

	idx8 := buildSeedIndex(haystack, 8)
	idx11 := buildSeedIndex(haystack, 11)

	var hits []AnnotatedFeature
	for _, f := range lib.Features {
		if len(catAllowed) > 0 && !catAllowed[strings.ToLower(f.Category)] {
			continue
		}
		lbl, col := categoryLabelAndColor(f.Category)

		// Forward strand (+)
		for _, m := range scanFeatureOrientation(haystack, origLen, circular, idx8, idx11, f.fwdUpper, minIdentity) {
			end := m.start + f.Length
			wraps := false
			if end > origLen {
				end = end % origLen
				wraps = true
			}
			hits = append(hits, AnnotatedFeature{
				ID:            f.ID,
				Name:          f.Name,
				AKA:           f.AKA,
				Category:      f.Category,
				CategoryLabel: lbl,
				FeatureType:   f.FeatureType,
				Color:         col,
				Start:         m.start,
				End:           end,
				Length:        f.Length,
				Strand:        "+",
				Identity:      m.identity,
				Mismatches:    m.mismatches,
				WrapsOrigin:   wraps,
				Source:        f.Source,
				Note:          f.Note,
			})
		}

		// Reverse strand (-) — skip if palindromic sequence identical to forward
		if f.revUpper != f.fwdUpper {
			for _, m := range scanFeatureOrientation(haystack, origLen, circular, idx8, idx11, f.revUpper, minIdentity) {
				end := m.start + f.Length
				wraps := false
				if end > origLen {
					end = end % origLen
					wraps = true
				}
				hits = append(hits, AnnotatedFeature{
					ID:            f.ID,
					Name:          f.Name,
					AKA:           f.AKA,
					Category:      f.Category,
					CategoryLabel: lbl,
					FeatureType:   f.FeatureType,
					Color:         col,
					Start:         m.start,
					End:           end,
					Length:        f.Length,
					Strand:        "-",
					Identity:      m.identity,
					Mismatches:    m.mismatches,
					WrapsOrigin:   wraps,
					Source:        f.Source,
					Note:          f.Note,
				})
			}
		}
	}

	if dedup && len(hits) > 1 {
		hits = deduplicateAnnotatedFeatures(hits, origLen)
	}

	sort.Slice(hits, func(i, j int) bool {
		if hits[i].Start != hits[j].Start {
			return hits[i].Start < hits[j].Start
		}
		if hits[i].Length != hits[j].Length {
			return hits[i].Length > hits[j].Length
		}
		return hits[i].Name < hits[j].Name
	})

	catCounts := make(map[string]int)
	for _, h := range hits {
		catCounts[h.Category]++
	}

	seqName := strings.TrimSpace(req.SequenceName)
	if seqName == "" {
		sum := sha256.Sum256([]byte(seq))
		seqName = fmt.Sprintf("plasmid_%x", sum[:3])
	}

	return &AnnotateResult{
		SequenceName:   seqName,
		SequenceLength: origLen,
		Circular:       circular,
		MinIdentity:    minIdentity,
		Library:        lib.Library,
		License:        "MIT",
		LibraryCount:   len(lib.Features),
		FeatureCount:   len(hits),
		CategoryCounts: catCounts,
		Features:       hits,
		GFF3:           formatAnnotatedGFF3(seqName, origLen, hits),
		ElapsedMs:      float64(time.Since(t0).Microseconds()) / 1000.0,
	}, nil
}

// deduplicateAnnotatedFeatures removes redundant matches in the same category and strand
// when a shorter/lower-identity feature is >= 90% contained within a stronger feature.
func deduplicateAnnotatedFeatures(hits []AnnotatedFeature, seqLen int) []AnnotatedFeature {
	// Sort by priority: higher identity first, then longer length.
	ordered := make([]AnnotatedFeature, len(hits))
	copy(ordered, hits)
	sort.Slice(ordered, func(i, j int) bool {
		if ordered[i].Identity != ordered[j].Identity {
			return ordered[i].Identity > ordered[j].Identity
		}
		return ordered[i].Length > ordered[j].Length
	})

	kept := make([]AnnotatedFeature, 0, len(ordered))
	for _, cand := range ordered {
		cStart := cand.Start
		cEnd := cand.Start + cand.Length
		subsumed := false
		for _, k := range kept {
			if k.Category != cand.Category || k.Strand != cand.Strand {
				continue
			}
			kStart := k.Start
			kEnd := k.Start + k.Length
			ov := intervalOverlap(cStart, cEnd, kStart, kEnd)
			if cand.WrapsOrigin || k.WrapsOrigin {
				ov2 := intervalOverlap(cStart+seqLen, cEnd+seqLen, kStart, kEnd)
				if ov2 > ov {
					ov = ov2
				}
				ov3 := intervalOverlap(cStart, cEnd, kStart+seqLen, kEnd+seqLen)
				if ov3 > ov {
					ov = ov3
				}
			}
			if float64(ov) >= 0.90*float64(cand.Length) {
				subsumed = true
				break
			}
		}
		if !subsumed {
			kept = append(kept, cand)
		}
	}
	return kept
}

func intervalOverlap(a1, a2, b1, b2 int) int {
	lo := a1
	if b1 > lo {
		lo = b1
	}
	hi := a2
	if b2 < hi {
		hi = b2
	}
	if hi <= lo {
		return 0
	}
	return hi - lo
}

func formatAnnotatedGFF3(seqName string, seqLen int, hits []AnnotatedFeature) string {
	var b strings.Builder
	b.WriteString("##gff-version 3\n")
	fmt.Fprintf(&b, "##sequence-region %s 1 %d\n", seqName, seqLen)
	for i, h := range hits {
		ftype := h.FeatureType
		if ftype == "" {
			ftype = "misc_feature"
		}
		start1 := h.Start + 1
		end1 := h.Start + h.Length
		if !h.WrapsOrigin && end1 > seqLen {
			end1 = seqLen
		}
		attrs := fmt.Sprintf("ID=%s_%d;Name=%s;category=%s;identity=%.2f%%",
			h.ID, i+1, gffEscape(h.Name), h.Category, h.Identity)
		if h.Source.Accession != "" {
			attrs += ";Dbxref=NCBI:" + h.Source.Accession
		}
		fmt.Fprintf(&b, "%s\tgenepad-commonfeatures\t%s\t%d\t%d\t%.2f\t%s\t.\t%s\n",
			seqName, ftype, start1, end1, h.Identity, h.Strand, attrs)
	}
	return b.String()
}

func gffEscape(s string) string {
	r := strings.NewReplacer(";", "%3B", "=", "%3D", "&", "%26", ",", "%2C", "\t", " ", "\n", " ")
	return r.Replace(s)
}
