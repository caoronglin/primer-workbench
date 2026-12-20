package presets

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/security"
)

// Preset defines a reusable Primer3 parameter template.
type Preset struct {
	ID          string            `json:"id"`
	Name        string            `json:"name"`
	NameZh      string            `json:"name_zh"`
	Category    string            `json:"category"`
	Description string            `json:"description"`
	Builtin     bool              `json:"builtin"`
	Params      map[string]string `json:"params"`
	UpdatedAt   string            `json:"updated_at"`
}

// Store manages built-in and user-defined Primer3 parameter presets.
type Store struct {
	filePath string
	mu       sync.RWMutex
	user     map[string]Preset
}

var Builtins = []Preset{
	{
		ID:          "standard-pcr",
		Name:        "Standard PCR",
		NameZh:      "标准常规 PCR",
		Category:    "pcr",
		Description: "Balanced Primer3 2.6.1 wet-lab defaults (200-600 bp, Tm 58-62°C, GC 40-60%).",
		Builtin:     true,
		Params: map[string]string{
			"PRIMER_TASK":               "generic",
			"PRIMER_OPT_SIZE":           "20",
			"PRIMER_MIN_SIZE":           "18",
			"PRIMER_MAX_SIZE":           "25",
			"PRIMER_OPT_TM":             "60.0",
			"PRIMER_MIN_TM":             "57.0",
			"PRIMER_MAX_TM":             "63.0",
			"PRIMER_PAIR_MAX_DIFF_TM":   "3.0",
			"PRIMER_MIN_GC":             "40.0",
			"PRIMER_MAX_GC":             "60.0",
			"PRIMER_PRODUCT_SIZE_RANGE": "200-600",
			"PRIMER_MAX_POLY_X":         "4",
			"PRIMER_GC_CLAMP":           "1",
			"PRIMER_MAX_END_STABILITY":  "9.0",
		},
	},
	{
		ID:          "qpcr-sybr",
		Name:        "qPCR (SYBR Green)",
		NameZh:      "荧光定量 qPCR (SYBR)",
		Category:    "qpcr",
		Description: "Short amplicons (80-150 bp) with tight Tm matching (59-61°C, ΔTm ≤ 1.5°C) for MIQE-compliant qPCR.",
		Builtin:     true,
		Params: map[string]string{
			"PRIMER_TASK":               "generic",
			"PRIMER_OPT_SIZE":           "20",
			"PRIMER_MIN_SIZE":           "18",
			"PRIMER_MAX_SIZE":           "24",
			"PRIMER_OPT_TM":             "60.0",
			"PRIMER_MIN_TM":             "59.0",
			"PRIMER_MAX_TM":             "61.5",
			"PRIMER_PAIR_MAX_DIFF_TM":   "1.5",
			"PRIMER_MIN_GC":             "45.0",
			"PRIMER_MAX_GC":             "60.0",
			"PRIMER_PRODUCT_SIZE_RANGE": "80-150",
			"PRIMER_MAX_POLY_X":         "3",
			"PRIMER_MAX_HAIRPIN_TH":     "40.0",
			"PRIMER_MAX_SELF_END_TH":    "40.0",
		},
	},
	{
		ID:          "qpcr-taqman",
		Name:        "qPCR (TaqMan Probe)",
		NameZh:      "TaqMan 探针法 qPCR",
		Category:    "qpcr",
		Description: "Picks primer pair + internal hydrolysis probe (probe Tm 68-70°C, 8-10°C above primers).",
		Builtin:     true,
		Params: map[string]string{
			"PRIMER_TASK":                "generic",
			"PRIMER_PICK_INTERNAL_OLIGO": "1",
			"PRIMER_OPT_TM":              "60.0",
			"PRIMER_MIN_TM":              "58.0",
			"PRIMER_MAX_TM":              "62.0",
			"PRIMER_INTERNAL_OPT_TM":     "69.0",
			"PRIMER_INTERNAL_MIN_TM":     "67.0",
			"PRIMER_INTERNAL_MAX_TM":     "72.0",
			"PRIMER_INTERNAL_OPT_SIZE":   "24",
			"PRIMER_INTERNAL_MIN_SIZE":   "20",
			"PRIMER_INTERNAL_MAX_SIZE":   "30",
			"PRIMER_PRODUCT_SIZE_RANGE":  "75-150",
		},
	},
	{
		ID:          "cloning-orf",
		Name:        "Cloning / Full-Length ORF",
		NameZh:      "基因克隆 / 全长 ORF",
		Category:    "cloning",
		Description: "Fixed boundary cloning primers (pick_cloning_primers) suitable for ORF amplification.",
		Builtin:     true,
		Params: map[string]string{
			"PRIMER_TASK":        "pick_cloning_primers",
			"PRIMER_PICK_ANYWAY": "1",
			"PRIMER_OPT_SIZE":    "22",
			"PRIMER_MIN_SIZE":    "18",
			"PRIMER_MAX_SIZE":    "30",
			"PRIMER_OPT_TM":      "62.0",
			"PRIMER_MIN_TM":      "56.0",
			"PRIMER_MAX_TM":      "68.0",
		},
	},
	{
		ID:          "sanger-seq",
		Name:        "Sanger Sequencing",
		NameZh:      "Sanger 测序引物",
		Category:    "sequencing",
		Description: "Generates tiled sequencing primers spaced 500 bp apart along the template.",
		Builtin:     true,
		Params: map[string]string{
			"PRIMER_TASK":                "pick_sequencing_primers",
			"PRIMER_SEQUENCING_LEAD":     "50",
			"PRIMER_SEQUENCING_SPACING":  "500",
			"PRIMER_SEQUENCING_INTERVAL": "250",
			"PRIMER_OPT_TM":              "58.0",
			"PRIMER_MIN_TM":              "55.0",
			"PRIMER_MAX_TM":              "62.0",
		},
	},
	{
		ID:          "high-gc-pcr",
		Name:        "High-GC Template PCR",
		NameZh:      "高 GC 模板 PCR",
		Category:    "pcr",
		Description: "Relaxed GC ceiling (up to 75%) with 5% DMSO Tm correction for GC-rich promoters/exons.",
		Builtin:     true,
		Params: map[string]string{
			"PRIMER_TASK":               "generic",
			"PRIMER_MIN_GC":             "50.0",
			"PRIMER_MAX_GC":             "75.0",
			"PRIMER_OPT_TM":             "64.0",
			"PRIMER_MIN_TM":             "60.0",
			"PRIMER_MAX_TM":             "68.0",
			"PRIMER_DMSO_CONC":          "5.0",
			"PRIMER_PRODUCT_SIZE_RANGE": "150-500",
		},
	},
}

// NewStore loads or initializes user presets in dataDir/presets.json.
func NewStore(dataDir string) (*Store, error) {
	if err := os.MkdirAll(dataDir, 0o755); err != nil {
		return nil, err
	}
	s := &Store{
		filePath: filepath.Join(dataDir, "presets.json"),
		user:     make(map[string]Preset),
	}
	if raw, err := os.ReadFile(s.filePath); err == nil {
		var list []Preset
		if json.Unmarshal(raw, &list) == nil {
			for _, p := range list {
				if p.ID != "" {
					s.user[p.ID] = p
				}
			}
		}
	}
	return s, nil
}

func (s *Store) persistLocked() error {
	list := make([]Preset, 0, len(s.user))
	for _, p := range s.user {
		list = append(list, p)
	}
	data, err := json.MarshalIndent(list, "", "  ")
	if err != nil {
		return err
	}
	tmp := s.filePath + ".tmp"
	if err := os.WriteFile(tmp, data, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, s.filePath)
}

// List returns built-in presets followed by user-defined presets.
func (s *Store) List() []Preset {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]Preset, 0, len(Builtins)+len(s.user))
	out = append(out, Builtins...)
	for _, p := range s.user {
		out = append(out, p)
	}
	return out
}

// Save creates or updates a user preset.
func (s *Store) Save(p Preset) (Preset, error) {
	if p.ID == "" {
		p.ID = fmt.Sprintf("user-%d", time.Now().UnixNano())
	}
	if err := security.ValidateID(p.ID); err != nil {
		return Preset{}, err
	}
	for _, b := range Builtins {
		if b.ID == p.ID {
			return Preset{}, fmt.Errorf("cannot overwrite built-in preset %q", p.ID)
		}
	}
	p.Builtin = false
	p.UpdatedAt = time.Now().UTC().Format(time.RFC3339)

	s.mu.Lock()
	defer s.mu.Unlock()
	s.user[p.ID] = p
	return p, s.persistLocked()
}

// Delete removes a user preset.
func (s *Store) Delete(id string) error {
	if err := security.ValidateID(id); err != nil {
		return err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.user[id]; !ok {
		return fmt.Errorf("user preset %q not found", id)
	}
	delete(s.user, id)
	return s.persistLocked()
}
