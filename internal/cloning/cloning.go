package cloning

import (
	"context"
	"fmt"
	"sort"
	"strings"

	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
)

// Enzyme defines a REBASE Type-II restriction endonuclease.
type Enzyme struct {
	Name        string `json:"name"`
	Site        string `json:"site"`         // 5'->3' recognition site
	CutTop      int    `json:"cut_top"`      // Cut offset on top strand (0-based from site start)
	CutBottom   int    `json:"cut_bottom"`   // Cut offset on bottom strand (0-based from site start)
	Overhang    string `json:"overhang"`     // "5'", "3'", or "blunt"
	Methylation string `json:"methylation,omitempty"`
}

// CutSite represents a single restriction cut location on a template.
type CutSite struct {
	Enzyme   string `json:"enzyme"`
	Position int    `json:"position"` // 0-based cut position on top strand
	SiteStart int   `json:"site_start"`
	SiteEnd  int    `json:"site_end"`
	Strand   string `json:"strand,omitempty"`
	Overhang string `json:"overhang"`
}

// Fragment represents a DNA fragment produced by virtual restriction digest.
type Fragment struct {
	Index    int    `json:"index"`
	Start    int    `json:"start"`
	End      int    `json:"end"`
	Length   int    `json:"length"`
	LeftEnd  string `json:"left_end"`
	RightEnd string `json:"right_end"`
	WrapsOrigin bool `json:"wraps_origin,omitempty"`
}

// DigestResult summarizes a virtual restriction digest.
type DigestResult struct {
	Available      bool             `json:"available"`
	Circular       bool             `json:"circular"`
	TemplateLength int              `json:"template_length"`
	Cuts           []CutSite        `json:"cuts"`
	Fragments      []Fragment       `json:"fragments"`
	EnzymeCounts   map[string]int   `json:"enzyme_counts"`
	NonCutters     []string         `json:"non_cutters"`
	SingleCutters  []string         `json:"single_cutters"`
}

// Curated REBASE Type-II restriction enzymes commonly used in molecular cloning.
var EnzymeCatalog = []Enzyme{
	{Name: "EcoRI", Site: "GAATTC", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "BamHI", Site: "GGATCC", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "HindIII", Site: "AAGCTT", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "XhoI", Site: "CTCGAG", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "NheI", Site: "GCTAGC", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "NdeI", Site: "CATATG", CutTop: 2, CutBottom: 4, Overhang: "5'"},
	{Name: "NotI", Site: "GCGGCCGC", CutTop: 2, CutBottom: 6, Overhang: "5'"},
	{Name: "KpnI", Site: "GGTACC", CutTop: 5, CutBottom: 1, Overhang: "3'"},
	{Name: "SacI", Site: "GAGCTC", CutTop: 5, CutBottom: 1, Overhang: "3'"},
	{Name: "SalI", Site: "GTCGAC", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "PstI", Site: "CTGCAG", CutTop: 5, CutBottom: 1, Overhang: "3'"},
	{Name: "SmaI", Site: "CCCGGG", CutTop: 3, CutBottom: 3, Overhang: "blunt"},
	{Name: "EcoRV", Site: "GATATC", CutTop: 3, CutBottom: 3, Overhang: "blunt"},
	{Name: "SpeI", Site: "ACTAGT", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "XbaI", Site: "TCTAGA", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "AgeI", Site: "ACCGGT", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "MluI", Site: "ACGCGT", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "ClaI", Site: "ATCGAT", CutTop: 2, CutBottom: 4, Overhang: "5'"},
	{Name: "ApaI", Site: "GGGCCC", CutTop: 5, CutBottom: 1, Overhang: "3'"},
	{Name: "AscI", Site: "GGCGCGCC", CutTop: 2, CutBottom: 6, Overhang: "5'"},
	{Name: "PacI", Site: "TTAATTAA", CutTop: 5, CutBottom: 3, Overhang: "3'"},
	{Name: "BglII", Site: "AGATCT", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "NcoI", Site: "CCATGG", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "SphI", Site: "GCATGC", CutTop: 5, CutBottom: 1, Overhang: "3'"},
	{Name: "AvrII", Site: "CCTAGG", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "BsaI", Site: "GGTCTC", CutTop: 7, CutBottom: 11, Overhang: "5'"},
	{Name: "BsmBI", Site: "CGTCTC", CutTop: 7, CutBottom: 11, Overhang: "5'"},
	{Name: "BbsI", Site: "GAAGAC", CutTop: 8, CutBottom: 12, Overhang: "5'"},
	{Name: "SapI", Site: "GCTCTTC", CutTop: 8, CutBottom: 11, Overhang: "5'"},
	{Name: "PvuII", Site: "CAGCTG", CutTop: 3, CutBottom: 3, Overhang: "blunt"},
	{Name: "ScaI", Site: "AGTACT", CutTop: 3, CutBottom: 3, Overhang: "blunt"},
	{Name: "StuI", Site: "AGGCCT", CutTop: 3, CutBottom: 3, Overhang: "blunt"},
	{Name: "HpaI", Site: "GTTAAC", CutTop: 3, CutBottom: 3, Overhang: "blunt"},
	{Name: "BsrGI", Site: "TGTACA", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "MfeI", Site: "CAATTG", CutTop: 1, CutBottom: 5, Overhang: "5'"},
	{Name: "SbfI", Site: "CCTGCAGG", CutTop: 6, CutBottom: 2, Overhang: "3'"},
}

var enzymeByName = func() map[string]Enzyme {
	m := make(map[string]Enzyme, len(EnzymeCatalog))
	for _, e := range EnzymeCatalog {
		m[strings.ToLower(e.Name)] = e
	}
	return m
}()

// LookupEnzyme returns an enzyme definition by case-insensitive name.
func LookupEnzyme(name string) (Enzyme, bool) {
	e, ok := enzymeByName[strings.ToLower(strings.TrimSpace(name))]
	return e, ok
}

// Digest performs a linear or circular virtual restriction digest.
func Digest(rawSeq string, enzymeNames []string, circular bool) (*DigestResult, error) {
	seq, err := sequence.CleanDNA(rawSeq, false)
	if err != nil {
		return nil, err
	}
	n := len(seq)
	var selected []Enzyme
	if len(enzymeNames) == 0 {
		selected = EnzymeCatalog
	} else {
		for _, name := range enzymeNames {
			if e, ok := LookupEnzyme(name); ok {
				selected = append(selected, e)
			}
		}
	}

	searchSeq := seq
	if circular && n > 16 {
		searchSeq = seq + seq[:16]
	}

	counts := make(map[string]int, len(selected))
	var cuts []CutSite

	for _, e := range selected {
		site := e.Site
		rcSite := sequence.ReverseComplement(site)
		palindromic := site == rcSite
		counts[e.Name] = 0
		for i := 0; i < n; i++ {
			if i+len(site) > len(searchSeq) {
				break
			}
			win := searchSeq[i : i+len(site)]
			if win == site {
				pos := (i + e.CutTop) % n
				cuts = append(cuts, CutSite{
					Enzyme:    e.Name,
					Position:  pos,
					SiteStart: i,
					SiteEnd:   (i + len(site)) % n,
					Strand:    "+",
					Overhang:  e.Overhang,
				})
				counts[e.Name]++
			} else if !palindromic && win == rcSite {
				pos := (i + len(site) - e.CutTop) % n
				if pos < 0 {
					pos += n
				}
				cuts = append(cuts, CutSite{
					Enzyme:    e.Name,
					Position:  pos,
					SiteStart: i,
					SiteEnd:   (i + len(site)) % n,
					Strand:    "-",
					Overhang:  e.Overhang,
				})
				counts[e.Name]++
			}
		}
	}

	sort.Slice(cuts, func(i, j int) bool { return cuts[i].Position < cuts[j].Position })

	var frags []Fragment
	if len(cuts) == 0 {
		frags = append(frags, Fragment{
			Index: 1, Start: 0, End: n, Length: n, LeftEnd: "template", RightEnd: "template",
		})
	} else if !circular {
		prev := 0
		prevEnd := "5'-end"
		for _, c := range cuts {
			if c.Position > prev {
				frags = append(frags, Fragment{
					Index: len(frags) + 1, Start: prev, End: c.Position, Length: c.Position - prev,
					LeftEnd: prevEnd, RightEnd: c.Enzyme,
				})
			}
			prev = c.Position
			prevEnd = c.Enzyme
		}
		if prev < n {
			frags = append(frags, Fragment{
				Index: len(frags) + 1, Start: prev, End: n, Length: n - prev,
				LeftEnd: prevEnd, RightEnd: "3'-end",
			})
		}
	} else {
		for i := 0; i < len(cuts); i++ {
			c1 := cuts[i]
			c2 := cuts[(i+1)%len(cuts)]
			length := c2.Position - c1.Position
			wraps := false
			if length <= 0 {
				length += n
				wraps = true
			}
			frags = append(frags, Fragment{
				Index: len(frags) + 1, Start: c1.Position, End: c2.Position, Length: length,
				LeftEnd: c1.Enzyme, RightEnd: c2.Enzyme, WrapsOrigin: wraps,
			})
		}
	}

	var nonCutters, singleCutters []string
	for _, e := range selected {
		switch counts[e.Name] {
		case 0:
			nonCutters = append(nonCutters, e.Name)
		case 1:
			singleCutters = append(singleCutters, e.Name)
		}
	}

	return &DigestResult{
		Available:      true,
		Circular:       circular,
		TemplateLength: n,
		Cuts:           cuts,
		Fragments:      frags,
		EnzymeCounts:   counts,
		NonCutters:     nonCutters,
		SingleCutters:  singleCutters,
	}, nil
}

// OutwardRequest configures circular plasmid outward amplification (inverse PCR / deletion).
type OutwardRequest struct {
	Sequence    string  `json:"sequence"`
	DeleteStart int     `json:"delete_start"` // 0-based inclusive
	DeleteEnd   int     `json:"delete_end"`   // 0-based exclusive (== DeleteStart for linearization)
	OptTm       float64 `json:"opt_tm,omitempty"`
	MinTm       float64 `json:"min_tm,omitempty"`
	MaxTm       float64 `json:"max_tm,omitempty"`
	NumReturn   int     `json:"num_return,omitempty"`
	OverhangL   string  `json:"overhang_left,omitempty"`
	OverhangR   string  `json:"overhang_right,omitempty"`
}

// CircularSegment represents a 0-based half-open segment on a circular template.
type CircularSegment struct {
	Start int `json:"start"`
	End   int `json:"end"`
}

// OutwardPair represents a designed outward primer pair mapped back to circular coordinates.
type OutwardPair struct {
	Index          int                  `json:"index"`
	Penalty        float64              `json:"penalty"`
	BackboneSize   int                  `json:"backbone_size"`
	Forward        primer3.PrimerOligo  `json:"forward"`
	Reverse        primer3.PrimerOligo  `json:"reverse"`
	CoveredRegions []CircularSegment    `json:"covered_regions"`
}

// OutwardResult is the response for circular outward amplification.
type OutwardResult struct {
	TemplateLength int           `json:"template_length"`
	DeleteStart    int           `json:"delete_start"`
	DeleteEnd      int           `json:"delete_end"`
	BackboneLength int           `json:"backbone_length"`
	EngineVersion  string        `json:"engine_version"`
	Pairs          []OutwardPair `json:"pairs"`
	Error          string        `json:"error,omitempty"`
}

// DesignOutward rotates a circular plasmid around [DeleteStart, DeleteEnd) and calls Primer3 C
// in pick_cloning_primers / forced-boundary mode to amplify the remaining backbone outward.
func DesignOutward(ctx context.Context, eng *primer3.Engine, req OutwardRequest) (*OutwardResult, error) {
	seq, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		return nil, err
	}
	n := len(seq)
	if n < 100 {
		return nil, fmt.Errorf("circular template too short (%d bp < 100 bp)", n)
	}
	if req.DeleteStart < 0 || req.DeleteStart >= n || req.DeleteEnd < req.DeleteStart || req.DeleteEnd > n {
		return nil, fmt.Errorf("invalid deletion interval [%d, %d) for template length %d", req.DeleteStart, req.DeleteEnd, n)
	}

	// Backbone is the complement of [DeleteStart, DeleteEnd) on the circle:
	// starts at DeleteEnd, wraps around 0, ends at DeleteStart.
	backbone := seq[req.DeleteEnd:] + seq[:req.DeleteStart]
	if len(backbone) < 80 {
		return nil, fmt.Errorf("remaining backbone too short (%d bp)", len(backbone))
	}

	optTm := req.OptTm
	if optTm <= 0 {
		optTm = 60.0
	}
	minTm := req.MinTm
	if minTm <= 0 {
		minTm = optTm - 4.0
	}
	maxTm := req.MaxTm
	if maxTm <= 0 {
		maxTm = optTm + 4.0
	}
	numRet := req.NumReturn
	if numRet <= 0 || numRet > 20 {
		numRet = 5
	}

	rec := primer3.Record{
		"SEQUENCE_ID":             "circular_outward",
		"SEQUENCE_TEMPLATE":       backbone,
		"SEQUENCE_INCLUDED_REGION": fmt.Sprintf("0,%d", len(backbone)),
		"PRIMER_TASK":             "pick_cloning_primers",
		"PRIMER_PICK_LEFT_PRIMER": "1",
		"PRIMER_PICK_RIGHT_PRIMER": "1",
		"PRIMER_PICK_ANYWAY":      "1",
		"PRIMER_OPT_TM":           fmt.Sprintf("%.2f", optTm),
		"PRIMER_MIN_TM":           fmt.Sprintf("%.2f", minTm),
		"PRIMER_MAX_TM":           fmt.Sprintf("%.2f", maxTm),
		"PRIMER_NUM_RETURN":       fmt.Sprintf("%d", numRet),
		"PRIMER_EXPLAIN_FLAG":     "1",
	}
	if req.OverhangL != "" {
		rec["SEQUENCE_OVERHANG_LEFT"] = strings.ToUpper(strings.TrimSpace(req.OverhangL))
	}
	if req.OverhangR != "" {
		rec["SEQUENCE_OVERHANG_RIGHT"] = strings.ToUpper(strings.TrimSpace(req.OverhangR))
	}

	raw, err := eng.RunBoulder(ctx, rec)
	if err != nil {
		return nil, err
	}
	parsed := primer3.ParseDesignResult(raw, backbone, eng.Version(), false)

	// Map circular segments (0-based half-open, split across origin if DeleteEnd > DeleteStart)
	var segments []CircularSegment
	if req.DeleteEnd < n {
		segments = append(segments, CircularSegment{Start: req.DeleteEnd, End: n})
	}
	if req.DeleteStart > 0 {
		segments = append(segments, CircularSegment{Start: 0, End: req.DeleteStart})
	}

	pairs := make([]OutwardPair, 0, len(parsed.Pairs))
	for _, p := range parsed.Pairs {
		fwd := p.Left
		rev := p.Right
		fwd.Start = (req.DeleteEnd + fwd.Start) % n
		fwd.End = (fwd.Start + fwd.Length) % n
		rev.Start = (req.DeleteEnd + rev.Start) % n
		rev.End = (rev.Start + rev.Length) % n
		pairs = append(pairs, OutwardPair{
			Index:          p.Index,
			Penalty:        p.Penalty,
			BackboneSize:   len(backbone),
			Forward:        fwd,
			Reverse:        rev,
			CoveredRegions: segments,
		})
	}

	return &OutwardResult{
		TemplateLength: n,
		DeleteStart:    req.DeleteStart,
		DeleteEnd:      req.DeleteEnd,
		BackboneLength: len(backbone),
		EngineVersion:  eng.Version(),
		Pairs:          pairs,
		Error:          parsed.Error,
	}, nil
}

// EnzymeScanEntry summarizes cut count and sites for a single enzyme across the template.
type EnzymeScanEntry struct {
	Name      string    `json:"name"`
	Site      string    `json:"site"`
	Overhang  string    `json:"overhang"`
	CutCount  int       `json:"cut_count"`
	Positions []int     `json:"positions"`
	Cuts      []CutSite `json:"cuts,omitempty"`
}

// SiteScanResult categorizes all REBASE enzymes into unique cutters, non-cutters, and multi-cutters.
type SiteScanResult struct {
	TemplateLength int               `json:"template_length"`
	Circular       bool              `json:"circular"`
	TotalEnzymes   int               `json:"total_enzymes"`
	TotalCuts      int               `json:"total_cuts"`
	UniqueCutters  []EnzymeScanEntry `json:"unique_cutters"`
	MultiCutters   []EnzymeScanEntry `json:"multi_cutters"`
	NonCutters     []EnzymeScanEntry `json:"non_cutters"`
	AllCuts        []CutSite         `json:"all_cuts"`
}

// ScanAllEnzymes scans a template against the entire curated REBASE Type-II/IIS catalog.
func ScanAllEnzymes(rawSeq string, circular bool) (*SiteScanResult, error) {
	dig, err := Digest(rawSeq, nil, circular)
	if err != nil {
		return nil, err
	}
	byEnz := make(map[string][]CutSite, len(EnzymeCatalog))
	for _, c := range dig.Cuts {
		byEnz[c.Enzyme] = append(byEnz[c.Enzyme], c)
	}
	res := &SiteScanResult{
		TemplateLength: dig.TemplateLength,
		Circular:       circular,
		TotalEnzymes:   len(EnzymeCatalog),
		TotalCuts:      len(dig.Cuts),
		AllCuts:        dig.Cuts,
	}
	for _, e := range EnzymeCatalog {
		cs := byEnz[e.Name]
		pos := make([]int, len(cs))
		for i, c := range cs {
			pos[i] = c.Position
		}
		entry := EnzymeScanEntry{
			Name:      e.Name,
			Site:      e.Site,
			Overhang:  e.Overhang,
			CutCount:  len(cs),
			Positions: pos,
			Cuts:      cs,
		}
		switch len(cs) {
		case 0:
			res.NonCutters = append(res.NonCutters, entry)
		case 1:
			res.UniqueCutters = append(res.UniqueCutters, entry)
		default:
			res.MultiCutters = append(res.MultiCutters, entry)
		}
	}
	return res, nil
}
