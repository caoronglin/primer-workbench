package primer3

import (
	"context"
	"fmt"
	"math"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

// ThermoParams configures Primer3 C thermodynamic chemistry parameters.
type ThermoParams struct {
	MvConc     float64 `json:"mv_conc"`      // Monovalent cation mM (default 50.0)
	DvConc     float64 `json:"dv_conc"`      // Divalent cation mM (default 1.5)
	DntpConc   float64 `json:"dntp_conc"`    // dNTP mM (default 0.6)
	DnaConc    float64 `json:"dna_conc"`     // DNA strand nM (default 50.0)
	TempC      float64 `json:"temp_c"`       // Calculation temp C (default 37.0)
	MaxLoop    int     `json:"max_loop"`     // Max loop size (default 30)
	TmFormula  int     `json:"tm_formula"`   // 1 = SantaLucia 1998 (default), 0 = Breslauer
	SaltMethod int     `json:"salt_method"`  // 1 = SantaLucia (default), 0 = Schildkraut, 2 = Owczarzy
	DmsoConc   float64 `json:"dmso_conc"`    // DMSO %
	DmsoFactor float64 `json:"dmso_factor"`  // DMSO factor (default 0.6)
	Formamide  float64 `json:"formamide"`    // Formamide mol/L
}

// DefaultThermoParams returns standard Primer3 2.6.1 chemistry defaults.
func DefaultThermoParams() ThermoParams {
	return ThermoParams{
		MvConc:     50.0,
		DvConc:     1.5,
		DntpConc:   0.6,
		DnaConc:    50.0,
		TempC:      37.0,
		MaxLoop:    30,
		TmFormula:  1,
		SaltMethod: 1,
		DmsoConc:   0.0,
		DmsoFactor: 0.6,
		Formamide:  0.0,
	}
}

// Normalize fills zero defaults safely while allowing explicit 0 for dv/dntp when intended.
func (p ThermoParams) Normalize() ThermoParams {
	if p.MvConc <= 0 {
		p.MvConc = 50.0
	}
	if p.DnaConc <= 0 {
		p.DnaConc = 50.0
	}
	if p.TempC == 0 {
		p.TempC = 37.0
	}
	if p.MaxLoop <= 0 || p.MaxLoop > 30 {
		p.MaxLoop = 30
	}
	if p.DmsoFactor <= 0 {
		p.DmsoFactor = 0.6
	}
	return p
}

// StructureResult holds Primer3 ntthal secondary structure thermodynamics.
type StructureResult struct {
	StructureFound bool    `json:"structure_found"`
	Tm             float64 `json:"tm"`
	DG             float64 `json:"dg"` // cal/mol (matches Primer3 ntthal & primer3-py)
	DH             float64 `json:"dh"` // cal/mol
	DS             float64 `json:"ds"` // cal/(mol*K)
	ASCIIStructure string  `json:"ascii_structure,omitempty"`
}

// MeltPoint is a single point on an amplicon melting curve.
type MeltPoint struct {
	TempC      float64 `json:"temp_c"`
	Helicity   float64 `json:"helicity"`
	Derivative float64 `json:"derivative"`
}

// ThermoEngine wraps compiled Primer3 C binaries (oligotm, ntthal, amplicon3_core)
// with a thread-safe bounded cache.
type ThermoEngine struct {
	cfg   Config
	mu    sync.RWMutex
	cache map[string]any
	maxSz int
}

// NewThermoEngine creates a new C-backed thermodynamic engine.
func NewThermoEngine(cfg Config) *ThermoEngine {
	return &ThermoEngine{
		cfg:   cfg,
		cache: make(map[string]any, 1024),
		maxSz: 4096,
	}
}

func (t *ThermoEngine) getCache(key string) (any, bool) {
	t.mu.RLock()
	v, ok := t.cache[key]
	t.mu.RUnlock()
	return v, ok
}

func (t *ThermoEngine) setCache(key string, val any) {
	t.mu.Lock()
	if len(t.cache) >= t.maxSz {
		// Evict half on saturation to keep O(1) amortized cost
		i := 0
		for k := range t.cache {
			delete(t.cache, k)
			i++
			if i >= t.maxSz/2 {
				break
			}
		}
	}
	t.cache[key] = val
	t.mu.Unlock()
}

var (
	ntthalMetricsRe = regexp.MustCompile(`dS\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+dH\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+dG\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+t\s*=\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)`)
)

// CalcTm calculates exact oligo melting temperature via Primer3 C `oligotm`.
func (t *ThermoEngine) CalcTm(ctx context.Context, seq string, p ThermoParams) (float64, error) {
	seq = strings.ToUpper(strings.TrimSpace(seq))
	if len(seq) < 2 {
		return 0, fmt.Errorf("sequence too short for Tm calculation: %d bp", len(seq))
	}
	p = p.Normalize()

	key := fmt.Sprintf("tm|%s|%.3f|%.3f|%.3f|%.3f|%d|%d|%.3f|%.3f|%.3f",
		seq, p.MvConc, p.DvConc, p.DntpConc, p.DnaConc, p.TmFormula, p.SaltMethod, p.DmsoConc, p.DmsoFactor, p.Formamide)
	if v, ok := t.getCache(key); ok {
		return v.(float64), nil
	}

	if len(seq) <= 36 && t.cfg.OligoTmBin != "" {
		if _, ok := ctx.Deadline(); !ok {
			var cancel context.CancelFunc
			ctx, cancel = context.WithTimeout(ctx, 10*time.Second)
			defer cancel()
		}
		args := []string{
			"-mv", strconv.FormatFloat(p.MvConc, 'f', 4, 64),
			"-dv", strconv.FormatFloat(p.DvConc, 'f', 4, 64),
			"-n", strconv.FormatFloat(p.DntpConc, 'f', 4, 64),
			"-d", strconv.FormatFloat(p.DnaConc, 'f', 4, 64),
			"-tp", strconv.Itoa(p.TmFormula),
			"-sc", strconv.Itoa(p.SaltMethod),
			"-dm", strconv.FormatFloat(p.DmsoConc, 'f', 4, 64),
			"-df", strconv.FormatFloat(p.DmsoFactor, 'f', 4, 64),
			"-fo", strconv.FormatFloat(p.Formamide, 'f', 4, 64),
			seq,
		}
		out, err := exec.CommandContext(ctx, t.cfg.OligoTmBin, args...).CombinedOutput()
		if err != nil {
			return 0, fmt.Errorf("oligotm failed: %w (%s)", err, string(out))
		}
		tm, err := strconv.ParseFloat(strings.TrimSpace(string(out)), 64)
		if err != nil {
			return 0, fmt.Errorf("failed to parse oligotm output %q: %w", string(out), err)
		}
		t.setCache(key, tm)
		return tm, nil
	}

	// Long sequence (>36 bp): Bolton-McCarthy / Primer3 amplicon formula
	gc := CalcGCPercent(seq)
	monovalentM := (p.MvConc + 120.0*math.Sqrt(math.Max(0, p.DvConc-p.DntpConc))) / 1000.0
	if monovalentM <= 0 {
		monovalentM = 0.05
	}
	tm := 81.5 + 16.6*math.Log10(monovalentM) + 0.41*gc - 600.0/float64(len(seq))
	t.setCache(key, tm)
	return tm, nil
}

// CalcStructure invokes Primer3 C `ntthal` for HAIRPIN, ANY (homodimer/heterodimer), END1, END2.
func (t *ThermoEngine) CalcStructure(ctx context.Context, mode, seq1, seq2 string, p ThermoParams) (StructureResult, error) {
	seq1 = strings.ToUpper(strings.TrimSpace(seq1))
	seq2 = strings.ToUpper(strings.TrimSpace(seq2))
	mode = strings.ToUpper(strings.TrimSpace(mode))
	if mode == "" {
		mode = "ANY"
	}
	if seq1 == "" {
		return StructureResult{}, fmt.Errorf("seq1 is required")
	}
	if mode != "HAIRPIN" && seq2 == "" {
		seq2 = seq1
	}
	p = p.Normalize()

	key := fmt.Sprintf("th|%s|%s|%s|%.3f|%.3f|%.3f|%.3f|%.2f|%d",
		mode, seq1, seq2, p.MvConc, p.DvConc, p.DntpConc, p.DnaConc, p.TempC, p.MaxLoop)
	if v, ok := t.getCache(key); ok {
		return v.(StructureResult), nil
	}
	if t.cfg.NtthalBin == "" {
		return StructureResult{}, fmt.Errorf("ntthal C binary not found")
	}
	if _, ok := ctx.Deadline(); !ok {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, 10*time.Second)
		defer cancel()
	}

	args := []string{
		"-mv", strconv.FormatFloat(p.MvConc, 'f', 4, 64),
		"-dv", strconv.FormatFloat(p.DvConc, 'f', 4, 64),
		"-n", strconv.FormatFloat(p.DntpConc, 'f', 4, 64),
		"-d", strconv.FormatFloat(p.DnaConc, 'f', 4, 64),
		"-t", strconv.FormatFloat(p.TempC, 'f', 4, 64),
		"-maxloop", strconv.Itoa(p.MaxLoop),
		"-a", mode,
	}
	if t.cfg.ConfigDir != "" {
		args = append(args, "-path", t.cfg.ConfigDir)
	}
	args = append(args, "-s1", seq1)
	if mode != "HAIRPIN" {
		args = append(args, "-s2", seq2)
	}

	out, err := exec.CommandContext(ctx, t.cfg.NtthalBin, args...).CombinedOutput()
	if err != nil {
		return StructureResult{}, fmt.Errorf("ntthal failed: %w (%s)", err, string(out))
	}

	text := string(out)
	if strings.Contains(text, "No structure found") {
		res := StructureResult{StructureFound: false}
		t.setCache(key, res)
		return res, nil
	}

	m := ntthalMetricsRe.FindStringSubmatch(text)
	if len(m) != 5 {
		res := StructureResult{StructureFound: false}
		t.setCache(key, res)
		return res, nil
	}
	ds, _ := strconv.ParseFloat(m[1], 64)
	dh, _ := strconv.ParseFloat(m[2], 64)
	dg, _ := strconv.ParseFloat(m[3], 64)
	tm, _ := strconv.ParseFloat(m[4], 64)

	// Extract ASCII structure lines (lines after the metrics line)
	lines := strings.Split(strings.TrimRight(text, "\r\n"), "\n")
	var asciiLines []string
	for i, l := range lines {
		if i > 0 && strings.TrimSpace(l) != "" {
			asciiLines = append(asciiLines, l)
		}
	}

	res := StructureResult{
		StructureFound: true,
		Tm:             tm,
		DG:             dg,
		DH:             dh,
		DS:             ds,
		ASCIIStructure: strings.Join(asciiLines, "\n"),
	}
	t.setCache(key, res)
	return res, nil
}

// CalcHairpin computes hairpin thermodynamics via Primer3 C ntthal.
func (t *ThermoEngine) CalcHairpin(ctx context.Context, seq string, p ThermoParams) (StructureResult, error) {
	return t.CalcStructure(ctx, "HAIRPIN", seq, "", p)
}

// CalcHomodimer computes homodimer thermodynamics via Primer3 C ntthal.
func (t *ThermoEngine) CalcHomodimer(ctx context.Context, seq string, p ThermoParams) (StructureResult, error) {
	return t.CalcStructure(ctx, "ANY", seq, seq, p)
}

// CalcHeterodimer computes heterodimer thermodynamics via Primer3 C ntthal.
func (t *ThermoEngine) CalcHeterodimer(ctx context.Context, seq1, seq2 string, p ThermoParams) (StructureResult, error) {
	return t.CalcStructure(ctx, "ANY", seq1, seq2, p)
}

// CalcEndStability computes 3'-end 5-mer duplex disruption ΔG (kcal/mol) using SantaLucia 1998 NN table.
func CalcEndStability(seq string) float64 {
	seq = strings.ToUpper(strings.TrimSpace(seq))
	if len(seq) < 2 {
		return 0
	}
	tail := seq
	if len(tail) > 5 {
		tail = tail[len(tail)-5:]
	}
	// SantaLucia 1998 ΔG°37 (kcal/mol) nearest-neighbor stack values (positive = stability of disruption)
	nn := map[string]float64{
		"AA": 1.00, "TT": 1.00, "AT": 0.88, "TA": 0.58,
		"CA": 1.45, "TG": 1.45, "GT": 1.44, "AC": 1.44,
		"CT": 1.28, "AG": 1.28, "GA": 1.30, "TC": 1.30,
		"CG": 2.17, "GC": 2.24, "GG": 1.84, "CC": 1.84,
	}
	sum := 0.0
	for i := 0; i < len(tail)-1; i++ {
		if v, ok := nn[tail[i:i+2]]; ok {
			sum += v
		}
	}
	return math.Round(sum*100) / 100
}

// CalcGCPercent returns GC percentage (0-100) over standard A/T/G/C bases.
func CalcGCPercent(seq string) float64 {
	var gc, total int
	for i := 0; i < len(seq); i++ {
		switch seq[i] {
		case 'G', 'C', 'g', 'c':
			gc++
			total++
		case 'A', 'T', 'U', 'a', 't', 'u':
			total++
		}
	}
	if total == 0 {
		return 0
	}
	return float64(gc) * 100.0 / float64(total)
}

// CalcAmpliconMeltCurve computes amplicon Tm (using Primer3 amplicon3_core when available)
// and generates a smooth melting curve (Helicity & -dF/dT derivative) for visualization.
func (t *ThermoEngine) CalcAmpliconMeltCurve(ctx context.Context, amplicon string, p ThermoParams) (float64, []MeltPoint) {
	amplicon = strings.ToUpper(strings.TrimSpace(amplicon))
	p = p.Normalize()
	tm := 0.0

	if len(amplicon) > 36 && t.cfg.Amplicon3Bin != "" {
		cctx, cancel := context.WithTimeout(ctx, 10*time.Second)
		defer cancel()
		args := []string{
			"-mv", strconv.FormatFloat(p.MvConc, 'f', 4, 64),
			"-dv", strconv.FormatFloat(p.DvConc, 'f', 4, 64),
			"-n", strconv.FormatFloat(p.DntpConc, 'f', 4, 64),
			amplicon,
		}
		if out, err := exec.CommandContext(cctx, t.cfg.Amplicon3Bin, args...).CombinedOutput(); err == nil {
			// amplicon3_core prints lines like "Melt Temp: 84.32" or a bare float
			for _, line := range strings.Split(string(out), "\n") {
				line = strings.TrimSpace(line)
				if f, ferr := strconv.ParseFloat(line, 64); ferr == nil && f > 20 && f < 120 {
					tm = f
					break
				}
				if strings.Contains(strings.ToLower(line), "tm") {
					fields := strings.Fields(line)
					for _, fld := range fields {
						fld = strings.Trim(fld, ":;,C°")
						if f, ferr := strconv.ParseFloat(fld, 64); ferr == nil && f > 20 && f < 120 {
							tm = f
							break
						}
					}
				}
			}
		}
	}
	if tm <= 0 {
		tm, _ = t.CalcTm(ctx, amplicon, p)
	}

	// Generate 41-point melting transition curve around Tm (sigmoidal two-state model)
	startT := math.Max(45.0, math.Floor(tm-15.0))
	endT := math.Min(100.0, math.Ceil(tm+15.0))
	steps := 40
	dt := (endT - startT) / float64(steps)
	k := 0.55 // cooperativity steepness
	pts := make([]MeltPoint, 0, steps+1)
	for i := 0; i <= steps; i++ {
		temp := startT + float64(i)*dt
		expVal := math.Exp(k * (temp - tm))
		helicity := 1.0 / (1.0 + expVal)
		deriv := k * helicity * (1.0 - helicity)
		pts = append(pts, MeltPoint{
			TempC:      math.Round(temp*10) / 10,
			Helicity:   math.Round(helicity*1000) / 1000,
			Derivative: math.Round(deriv*1000) / 1000,
		})
	}
	return math.Round(tm*100) / 100, pts
}
