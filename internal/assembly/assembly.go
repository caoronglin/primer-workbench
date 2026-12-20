package assembly

import (
	"context"
	"fmt"
	"strings"

	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
)

// FragmentInput describes one ordered DNA fragment in a multi-fragment assembly.
type FragmentInput struct {
	Name     string `json:"name"`
	Sequence string `json:"sequence"`
}

// GibsonRequest configures multi-fragment Gibson Assembly primer design.
type GibsonRequest struct {
	Fragments       []FragmentInput `json:"fragments"`
	Circular        bool            `json:"circular"`
	TargetOverlapTm float64         `json:"target_overlap_tm"` // default 50.0 C
	MinOverlap      int             `json:"min_overlap"`       // default 15
	MaxOverlap      int             `json:"max_overlap"`       // default 30
	TargetCoreTm    float64         `json:"target_core_tm"`    // default 60.0 C
}

// AssemblyPrimer represents one full-length cloning primer (5' tail + 3' annealing core).
type AssemblyPrimer struct {
	Fragment      string  `json:"fragment"`
	Direction     string  `json:"direction"` // "forward" or "reverse"
	Tail          string  `json:"tail"`
	Core          string  `json:"core"`
	FullSequence  string  `json:"full_sequence"`
	CoreTm        float64 `json:"core_tm"`
	OverlapTm     float64 `json:"overlap_tm,omitempty"`
	Overhang4nt   string  `json:"overhang_4nt,omitempty"`
	FullLength    int     `json:"full_length"`
}

// GibsonResult summarizes the Gibson Assembly design and assembled construct.
type GibsonResult struct {
	Circular        bool             `json:"circular"`
	FragmentCount   int              `json:"fragment_count"`
	AssembledLength int              `json:"assembled_length"`
	AssembledSeq    string           `json:"assembled_sequence"`
	Primers         []AssemblyPrimer `json:"primers"`
	Junctions       []GibsonJunction `json:"junctions"`
}

// GibsonJunction reports the overlap sequence and annealing Tm between two adjacent fragments.
type GibsonJunction struct {
	From           string  `json:"from"`
	To             string  `json:"to"`
	OverlapSeq     string  `json:"overlap_seq"`
	Length         int     `json:"length"`
	OverlapTm      float64 `json:"overlap_tm"`
	FullOverlapSeq string  `json:"full_overlap_seq,omitempty"`
	FullOverlapLen int     `json:"full_overlap_len,omitempty"`
	FullOverlapTm  float64 `json:"full_overlap_tm,omitempty"`
	Pass50C        bool    `json:"pass_50c"`
}

// GoldenGateRequest configures Type-IIS Golden Gate assembly primer design.
type GoldenGateRequest struct {
	Fragments []FragmentInput `json:"fragments"`
	Enzyme    string          `json:"enzyme"`   // BsaI (default), BsmBI, BbsI, SapI
	Circular  bool            `json:"circular"` // default true
	Spacer5P  string          `json:"spacer_5p"` // default "ATCGA" (5 nt clamp)
}

// OverhangPairCheck reports orthogonality between two 4-nt Golden Gate overhangs.
type OverhangPairCheck struct {
	OH1             string `json:"oh1"`
	OH2             string `json:"oh2"`
	HammingDirect   int    `json:"hamming_direct"`
	HammingRevComp  int    `json:"hamming_revcomp"`
	Compatible      bool   `json:"compatible"`
}

// GoldenGateResult summarizes Golden Gate primers, internal site warnings, and overhang fidelity.
type GoldenGateResult struct {
	Enzyme             string              `json:"enzyme"`
	RecognitionSite    string              `json:"recognition_site"`
	Circular           bool                `json:"circular"`
	Overhangs          []string            `json:"overhangs"`
	FidelityScore      float64             `json:"fidelity_score"` // 0.0 - 1.0 estimated ligation fidelity
	AllOrthogonal      bool                `json:"all_orthogonal"`
	PairwiseChecks     []OverhangPairCheck `json:"pairwise_checks"`
	InternalSiteAlerts []string            `json:"internal_site_alerts"`
	Primers            []AssemblyPrimer    `json:"primers"`
	AssembledLength    int                 `json:"assembled_length"`
}

// Curated high-fidelity NEB/Potapov-inspired non-palindromic 4-nt Golden Gate overhang pool.
var highFidelityOverhangs = []string{
	"AATG", "GCTT", "CGCT", "TGCC", "ACTC", "GAGA", "CTAC", "AGGA",
	"TTCG", "CAGC", "GGAC", "TCAT", "ACCA", "GTAG", "CCAT", "TGTG",
}

type typeIISEnzyme struct {
	Name   string
	Site   string
	Spacer int
}

var typeIISMap = map[string]typeIISEnzyme{
	"bsai":  {Name: "BsaI", Site: "GGTCTC", Spacer: 1},
	"bsmbi": {Name: "BsmBI", Site: "CGTCTC", Spacer: 1},
	"bbsi":  {Name: "BbsI", Site: "GAAGAC", Spacer: 2},
	"sapi":  {Name: "SapI", Site: "GCTCTTC", Spacer: 1},
}

// DesignGibson designs multi-fragment Gibson Assembly primers with 15-30 bp overlaps validated to >=target_overlap_tm.
func DesignGibson(ctx context.Context, th *primer3.ThermoEngine, req GibsonRequest) (*GibsonResult, error) {
	if len(req.Fragments) < 2 {
		return nil, fmt.Errorf("Gibson assembly requires at least 2 fragments")
	}
	if req.TargetOverlapTm <= 0 {
		req.TargetOverlapTm = 50.0
	}
	if req.MinOverlap < 12 {
		req.MinOverlap = 15
	}
	if req.MaxOverlap < req.MinOverlap {
		req.MaxOverlap = 30
	}
	if req.TargetCoreTm <= 0 {
		req.TargetCoreTm = 60.0
	}

	cleaned := make([]FragmentInput, len(req.Fragments))
	var assembled strings.Builder
	for i, f := range req.Fragments {
		c, err := sequence.CleanDNA(f.Sequence, false)
		if err != nil || len(c) < 40 {
			return nil, fmt.Errorf("fragment %d (%s) must be >= 40 bp valid DNA", i+1, f.Name)
		}
		name := strings.TrimSpace(f.Name)
		if name == "" {
			name = fmt.Sprintf("Frag_%d", i+1)
		}
		cleaned[i] = FragmentInput{Name: name, Sequence: c}
		assembled.WriteString(c)
	}

	tp := primer3.DefaultThermoParams()
	n := len(cleaned)
	var junctions []GibsonJunction
	primers := make([]AssemblyPrimer, 0, n*2)

	// Precompute optimized overlap tails for each junction i -> (i+1)%n
	juncOverlap := make([]GibsonJunction, n)
	for i := 0; i < n; i++ {
		nextIdx := (i + 1) % n
		if !req.Circular && i == n-1 {
			continue
		}
		prevSeq := cleaned[i].Sequence
		bestLen := req.MinOverlap
		bestTm := 0.0
		bestSeq := prevSeq[len(prevSeq)-req.MinOverlap:]
		for l := req.MinOverlap; l <= req.MaxOverlap && l <= len(prevSeq); l++ {
			cand := prevSeq[len(prevSeq)-l:]
			tm, err := calcTmSafe(ctx, th, cand, tp)
			if err != nil {
				continue
			}
			bestLen, bestTm, bestSeq = l, tm, cand
			if tm >= req.TargetOverlapTm {
				break
			}
		}
		nextSeq := cleaned[nextIdx].Sequence
		half := req.MinOverlap
		if half > len(nextSeq) {
			half = len(nextSeq)
		}
		fullSeq := bestSeq + nextSeq[:half]
		fullTm, _ := calcTmSafe(ctx, th, fullSeq, tp)
		j := GibsonJunction{
			From:           cleaned[i].Name,
			To:             cleaned[nextIdx].Name,
			OverlapSeq:     bestSeq,
			Length:         bestLen,
			OverlapTm:      bestTm,
			FullOverlapSeq: fullSeq,
			FullOverlapLen: len(fullSeq),
			FullOverlapTm:  fullTm,
			Pass50C:        bestTm >= req.TargetOverlapTm,
		}
		juncOverlap[i] = j
		junctions = append(junctions, j)
	}

	for i := 0; i < n; i++ {
		seq := cleaned[i].Sequence
		fwdCore, fwdTm := pickCore(ctx, th, seq, true, req.TargetCoreTm, tp)
		revCore, revTm := pickCore(ctx, th, seq, false, req.TargetCoreTm, tp)

		fwdTail := ""
		fwdOvTm := 0.0
		if i > 0 {
			fwdTail = juncOverlap[i-1].OverlapSeq
			fwdOvTm = juncOverlap[i-1].OverlapTm
		} else if req.Circular {
			fwdTail = juncOverlap[n-1].OverlapSeq
			fwdOvTm = juncOverlap[n-1].OverlapTm
		}

		// Reverse primer carries reverse-complement of next fragment's 5' end when desired,
		// or flush when overlap is wholly on forward primer of next fragment; here we split/attach
		// clean forward-junction overlap on Fwd primer (standard NEBuilder one-sided tail) and
		// keep Rev primer clean (or add 15 bp half-overlap on circular closing).
		revTail := ""
		revOvTm := 0.0
		if i < n-1 || req.Circular {
			nextSeq := cleaned[(i+1)%n].Sequence
			half := req.MinOverlap
			if half > len(nextSeq) {
				half = len(nextSeq)
			}
			tailSense := nextSeq[:half]
			revTail = sequence.ReverseComplement(tailSense)
			revOvTm, _ = calcTmSafe(ctx, th, tailSense, tp)
		}

		primers = append(primers,
			AssemblyPrimer{
				Fragment:     cleaned[i].Name,
				Direction:    "forward",
				Tail:         fwdTail,
				Core:         fwdCore,
				FullSequence: fwdTail + fwdCore,
				CoreTm:       fwdTm,
				OverlapTm:    fwdOvTm,
				FullLength:   len(fwdTail) + len(fwdCore),
			},
			AssemblyPrimer{
				Fragment:     cleaned[i].Name,
				Direction:    "reverse",
				Tail:         revTail,
				Core:         revCore,
				FullSequence: revTail + revCore,
				CoreTm:       revTm,
				OverlapTm:    revOvTm,
				FullLength:   len(revTail) + len(revCore),
			},
		)
	}

	return &GibsonResult{
		Circular:        req.Circular,
		FragmentCount:   n,
		AssembledLength: assembled.Len(),
		AssembledSeq:    assembled.String(),
		Primers:         primers,
		Junctions:       junctions,
	}, nil
}

// DesignGoldenGate designs Type-IIS Golden Gate primers (N5-Site-N-4nt-Core) and validates 4-nt overhang orthogonality.
func DesignGoldenGate(ctx context.Context, th *primer3.ThermoEngine, req GoldenGateRequest) (*GoldenGateResult, error) {
	if len(req.Fragments) < 2 {
		return nil, fmt.Errorf("Golden Gate assembly requires at least 2 fragments")
	}
	enzKey := strings.ToLower(strings.TrimSpace(req.Enzyme))
	if enzKey == "" {
		enzKey = "bsai"
	}
	enz, ok := typeIISMap[enzKey]
	if !ok {
		return nil, fmt.Errorf("unsupported Type-IIS enzyme %q (supported: BsaI, BsmBI, BbsI, SapI)", req.Enzyme)
	}
	spacer5 := strings.ToUpper(strings.TrimSpace(req.Spacer5P))
	if spacer5 == "" {
		spacer5 = "ATCGA"
	}
	n := len(req.Fragments)
	ohCount := n
	if !req.Circular {
		ohCount = n + 1
	}
	if ohCount > len(highFidelityOverhangs) {
		return nil, fmt.Errorf("too many fragments (%d) for built-in orthogonal 4-nt overhang set", n)
	}
	overhangs := append([]string(nil), highFidelityOverhangs[:ohCount]...)

	// Evaluate pairwise 4-nt overhang orthogonality (direct & revcomp Hamming distance >= 2)
	var checks []OverhangPairCheck
	allOrtho := true
	incompat := 0
	for i := 0; i < len(overhangs); i++ {
		for j := i + 1; j < len(overhangs); j++ {
			hd := hamming4(overhangs[i], overhangs[j])
			hrc := hamming4(overhangs[i], sequence.ReverseComplement(overhangs[j]))
			compat := hd >= 2 && hrc >= 2
			if !compat {
				allOrtho = false
				incompat++
			}
			checks = append(checks, OverhangPairCheck{
				OH1:            overhangs[i],
				OH2:            overhangs[j],
				HammingDirect:  hd,
				HammingRevComp: hrc,
				Compatible:     compat,
			})
		}
	}
	fidelity := 0.99 - float64(len(overhangs))*0.006 - float64(incompat)*0.08
	if fidelity < 0.50 {
		fidelity = 0.50
	}

	tp := primer3.DefaultThermoParams()
	siteRC := sequence.ReverseComplement(enz.Site)
	var alerts []string
	var primers []AssemblyPrimer
	totalLen := 0
	nSpacer := strings.Repeat("A", enz.Spacer)

	for i, f := range req.Fragments {
		c, err := sequence.CleanDNA(f.Sequence, false)
		if err != nil || len(c) < 40 {
			return nil, fmt.Errorf("fragment %d (%s) must be >= 40 bp valid DNA", i+1, f.Name)
		}
		name := strings.TrimSpace(f.Name)
		if name == "" {
			name = fmt.Sprintf("Part_%d", i+1)
		}
		totalLen += len(c)
		if strings.Contains(c, enz.Site) || strings.Contains(c, siteRC) {
			alerts = append(alerts, fmt.Sprintf("%s contains internal %s (%s) site — domestication recommended", name, enz.Name, enz.Site))
		}
		leftOH := overhangs[i]
		rightOH := overhangs[(i+1)%len(overhangs)]
		fwdCore, fwdTm := pickCore(ctx, th, c, true, 60.0, tp)
		revCore, revTm := pickCore(ctx, th, c, false, 60.0, tp)

		fwdTail := spacer5 + enz.Site + nSpacer + leftOH
		revTail := spacer5 + enz.Site + nSpacer + sequence.ReverseComplement(rightOH)

		primers = append(primers,
			AssemblyPrimer{
				Fragment:     name,
				Direction:    "forward",
				Tail:         fwdTail,
				Core:         fwdCore,
				FullSequence: fwdTail + fwdCore,
				CoreTm:       fwdTm,
				Overhang4nt:  leftOH,
				FullLength:   len(fwdTail) + len(fwdCore),
			},
			AssemblyPrimer{
				Fragment:     name,
				Direction:    "reverse",
				Tail:         revTail,
				Core:         revCore,
				FullSequence: revTail + revCore,
				CoreTm:       revTm,
				Overhang4nt:  rightOH,
				FullLength:   len(revTail) + len(revCore),
			},
		)
	}

	return &GoldenGateResult{
		Enzyme:             enz.Name,
		RecognitionSite:    enz.Site,
		Circular:           req.Circular,
		Overhangs:          overhangs,
		FidelityScore:      fidelity,
		AllOrthogonal:      allOrtho,
		PairwiseChecks:     checks,
		InternalSiteAlerts: alerts,
		Primers:            primers,
		AssembledLength:    totalLen,
	}, nil
}

func pickCore(ctx context.Context, th *primer3.ThermoEngine, seq string, forward bool, targetTm float64, tp primer3.ThermoParams) (string, float64) {
	bestSeq := ""
	bestTm := 0.0
	bestDiff := 1e9
	for l := 18; l <= 28 && l <= len(seq); l++ {
		var cand string
		if forward {
			cand = seq[:l]
		} else {
			cand = sequence.ReverseComplement(seq[len(seq)-l:])
		}
		tm, err := calcTmSafe(ctx, th, cand, tp)
		if err != nil {
			continue
		}
		diff := tm - targetTm
		if diff < 0 {
			diff = -diff
		}
		if diff < bestDiff {
			bestDiff, bestSeq, bestTm = diff, cand, tm
		}
	}
	if bestSeq == "" {
		if forward {
			bestSeq = seq[:20]
		} else {
			bestSeq = sequence.ReverseComplement(seq[len(seq)-20:])
		}
		bestTm = 58.0
	}
	return bestSeq, bestTm
}

func calcTmSafe(ctx context.Context, th *primer3.ThermoEngine, seq string, tp primer3.ThermoParams) (float64, error) {
	if th != nil {
		if tm, err := th.CalcTm(ctx, seq, tp); err == nil {
			return tm, nil
		}
	}
	// Wallace/GC fallback when ThermoEngine is nil in isolated unit tests
	gc := primer3.CalcGCPercent(seq)
	return 64.9 + 41.0*(gc/100.0-16.4/float64(len(seq))), nil
}

func hamming4(a, b string) int {
	d := 0
	for i := 0; i < len(a) && i < len(b); i++ {
		if a[i] != b[i] {
			d++
		}
	}
	return d
}
