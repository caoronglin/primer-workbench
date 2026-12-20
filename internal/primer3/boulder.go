package primer3

import (
	"fmt"
	"sort"
	"strconv"
	"strings"

	"github.com/caoronglin/primer/internal/security"
)

// Record represents a Primer3 Boulder-IO key/value record.
type Record map[string]string

// EncodeBoulder serializes a Boulder-IO record with strict sanitization.
func EncodeBoulder(rec Record) (string, error) {
	keys := make([]string, 0, len(rec))
	for k := range rec {
		keys = append(keys, k)
	}
	sort.Strings(keys)

	var b strings.Builder
	for _, k := range keys {
		ck, err := security.SanitizeBoulderKey(k)
		if err != nil {
			return "", err
		}
		cv, err := security.SanitizeBoulderValue(rec[k])
		if err != nil {
			return "", fmt.Errorf("tag %s: %w", ck, err)
		}
		b.WriteString(ck)
		b.WriteByte('=')
		b.WriteString(cv)
		b.WriteByte('\n')
	}
	b.WriteString("=\n")
	return b.String(), nil
}

// ParseBoulder parses a single Boulder-IO record (up to the terminating "=" line).
func ParseBoulder(raw string) Record {
	out := make(Record, 64)
	lines := strings.Split(raw, "\n")
	for _, line := range lines {
		line = strings.TrimRight(line, "\r")
		if line == "" || line == "=" {
			continue
		}
		idx := strings.IndexByte(line, '=')
		if idx <= 0 {
			continue
		}
		k := line[:idx]
		v := line[idx+1:]
		out[k] = v
	}
	return out
}

// PrimerOligo represents a single primer or internal probe returned by Primer3 C.
type PrimerOligo struct {
	Sequence       string  `json:"sequence"`
	Start          int     `json:"start"`
	Length         int     `json:"length"`
	End            int     `json:"end"`
	Tm             float64 `json:"tm"`
	GCPercent      float64 `json:"gc_percent"`
	Penalty        float64 `json:"penalty"`
	SelfAnyTH      float64 `json:"self_any_th"`
	SelfEndTH      float64 `json:"self_end_th"`
	HairpinTH      float64 `json:"hairpin_th"`
	EndStability   float64 `json:"end_stability"`
	BoundFraction  float64 `json:"bound_fraction,omitempty"`
	HairpinStruct  string  `json:"hairpin_struct,omitempty"`
	SelfAnyStruct  string  `json:"self_any_struct,omitempty"`
	SelfEndStruct  string  `json:"self_end_struct,omitempty"`
	Problems       string  `json:"problems,omitempty"`
}

// PrimerPair represents a complete primer pair (plus optional internal probe) from Primer3 C.
type PrimerPair struct {
	Index           int          `json:"index"`
	Penalty         float64      `json:"penalty"`
	ProductSize     int          `json:"product_size"`
	ProductTm       float64      `json:"product_tm,omitempty"`
	TmDiff          float64      `json:"tm_diff"`
	ComplAnyTH      float64      `json:"compl_any_th"`
	ComplEndTH      float64      `json:"compl_end_th"`
	ComplAnyStruct  string       `json:"compl_any_struct,omitempty"`
	ComplEndStruct  string       `json:"compl_end_struct,omitempty"`
	Left            PrimerOligo  `json:"left"`
	Right           PrimerOligo  `json:"right"`
	Internal        *PrimerOligo `json:"internal,omitempty"`
	AmpliconSeq     string       `json:"amplicon_sequence,omitempty"`
	AmpliconStart   int          `json:"amplicon_start"`
	AmpliconEnd     int          `json:"amplicon_end"`
}

// DesignResult is the structured output parsed from Primer3 2.6.1 C Boulder-IO output.
type DesignResult struct {
	SequenceID      string       `json:"sequence_id"`
	EngineVersion   string       `json:"engine_version"`
	Pairs           []PrimerPair `json:"pairs"`
	LeftOnly        []PrimerOligo `json:"left_only,omitempty"`
	RightOnly       []PrimerOligo `json:"right_only,omitempty"`
	InternalOnly    []PrimerOligo `json:"internal_only,omitempty"`
	PairCount       int          `json:"pair_count"`
	LeftExplain     string       `json:"left_explain,omitempty"`
	RightExplain    string       `json:"right_explain,omitempty"`
	InternalExplain string       `json:"internal_explain,omitempty"`
	PairExplain     string       `json:"pair_explain,omitempty"`
	Error           string       `json:"error,omitempty"`
	Warning         string       `json:"warning,omitempty"`
	Raw             Record       `json:"raw,omitempty"`
}

func parseFloat(rec Record, key string) float64 {
	v, ok := rec[key]
	if !ok || v == "" {
		return 0
	}
	f, _ := strconv.ParseFloat(v, 64)
	return f
}

func parseInt(rec Record, key string) int {
	v, ok := rec[key]
	if !ok || v == "" {
		return 0
	}
	n, _ := strconv.Atoi(v)
	return n
}

func parsePosLen(val string) (int, int) {
	parts := strings.Split(val, ",")
	if len(parts) != 2 {
		return 0, 0
	}
	pos, _ := strconv.Atoi(strings.TrimSpace(parts[0]))
	length, _ := strconv.Atoi(strings.TrimSpace(parts[1]))
	return pos, length
}

func unescapeStruct(s string) string {
	if s == "" {
		return ""
	}
	return strings.ReplaceAll(s, `\n`, "\n")
}

func parseOligo(rec Record, kind string, idx int, isRight bool) PrimerOligo {
	prefix := fmt.Sprintf("PRIMER_%s_%d", kind, idx)
	pos, length := parsePosLen(rec[prefix])
	firstBase := parseInt(rec, "PRIMER_FIRST_BASE_INDEX")
	if firstBase != 0 {
		pos -= firstBase
	}
	start := pos
	end := pos + length
	if isRight {
		// Primer3 reports PRIMER_RIGHT_<i> as 0-based index of the 5' base (rightmost base on template), length
		end = pos + 1
		start = end - length
		if start < 0 {
			start = 0
		}
	}
	return PrimerOligo{
		Sequence:      rec[prefix+"_SEQUENCE"],
		Start:         start,
		Length:        length,
		End:           end,
		Tm:            parseFloat(rec, prefix+"_TM"),
		GCPercent:     parseFloat(rec, prefix+"_GC_PERCENT"),
		Penalty:       parseFloat(rec, prefix+"_PENALTY"),
		SelfAnyTH:     parseFloat(rec, prefix+"_SELF_ANY_TH"),
		SelfEndTH:     parseFloat(rec, prefix+"_SELF_END_TH"),
		HairpinTH:     parseFloat(rec, prefix+"_HAIRPIN_TH"),
		EndStability:  parseFloat(rec, prefix+"_END_STABILITY"),
		BoundFraction: parseFloat(rec, prefix+"_BOUND"),
		HairpinStruct: unescapeStruct(rec[prefix+"_HAIRPIN_STUCT"]),
		SelfAnyStruct: unescapeStruct(rec[prefix+"_SELF_ANY_STUCT"]),
		SelfEndStruct: unescapeStruct(rec[prefix+"_SELF_END_STUCT"]),
		Problems:      rec[prefix+"_PROBLEMS"],
	}
}

// ParseDesignResult converts raw Boulder-IO output from primer3_core into DesignResult.
func ParseDesignResult(rec Record, template string, engineVersion string, includeRaw bool) *DesignResult {
	res := &DesignResult{
		SequenceID:      rec["SEQUENCE_ID"],
		EngineVersion:   engineVersion,
		Pairs:           make([]PrimerPair, 0),
		LeftExplain:     rec["PRIMER_LEFT_EXPLAIN"],
		RightExplain:    rec["PRIMER_RIGHT_EXPLAIN"],
		InternalExplain: rec["PRIMER_INTERNAL_EXPLAIN"],
		PairExplain:     rec["PRIMER_PAIR_EXPLAIN"],
		Error:           rec["PRIMER_ERROR"],
		Warning:         rec["PRIMER_WARNING"],
	}
	if includeRaw {
		res.Raw = rec
	}

	pairCount := parseInt(rec, "PRIMER_PAIR_NUM_RETURNED")
	res.PairCount = pairCount

	for i := 0; i < pairCount; i++ {
		left := parseOligo(rec, "LEFT", i, false)
		right := parseOligo(rec, "RIGHT", i, true)
		prefix := fmt.Sprintf("PRIMER_PAIR_%d", i)

		tmDiff := left.Tm - right.Tm
		if tmDiff < 0 {
			tmDiff = -tmDiff
		}

		pair := PrimerPair{
			Index:          i,
			Penalty:        parseFloat(rec, prefix+"_PENALTY"),
			ProductSize:    parseInt(rec, prefix+"_PRODUCT_SIZE"),
			ProductTm:      parseFloat(rec, prefix+"_PRODUCT_TM"),
			TmDiff:         tmDiff,
			ComplAnyTH:     parseFloat(rec, prefix+"_COMPL_ANY_TH"),
			ComplEndTH:     parseFloat(rec, prefix+"_COMPL_END_TH"),
			ComplAnyStruct: unescapeStruct(rec[prefix+"_COMPL_ANY_STUCT"]),
			ComplEndStruct: unescapeStruct(rec[prefix+"_COMPL_END_STUCT"]),
			Left:           left,
			Right:          right,
			AmpliconStart:  left.Start,
			AmpliconEnd:    right.End,
		}

		if rec[fmt.Sprintf("PRIMER_INTERNAL_%d_SEQUENCE", i)] != "" {
			intl := parseOligo(rec, "INTERNAL", i, false)
			pair.Internal = &intl
		}
		if template != "" && pair.AmpliconStart >= 0 && pair.AmpliconEnd <= len(template) && pair.AmpliconStart < pair.AmpliconEnd {
			pair.AmpliconSeq = template[pair.AmpliconStart:pair.AmpliconEnd]
		}
		res.Pairs = append(res.Pairs, pair)
	}

	// Single-sided / pick_primer_list outputs when pairCount == 0
	if pairCount == 0 {
		leftN := parseInt(rec, "PRIMER_LEFT_NUM_RETURNED")
		for i := 0; i < leftN; i++ {
			res.LeftOnly = append(res.LeftOnly, parseOligo(rec, "LEFT", i, false))
		}
		rightN := parseInt(rec, "PRIMER_RIGHT_NUM_RETURNED")
		for i := 0; i < rightN; i++ {
			res.RightOnly = append(res.RightOnly, parseOligo(rec, "RIGHT", i, true))
		}
		intN := parseInt(rec, "PRIMER_INTERNAL_NUM_RETURNED")
		for i := 0; i < intN; i++ {
			res.InternalOnly = append(res.InternalOnly, parseOligo(rec, "INTERNAL", i, false))
		}
	}

	return res
}
