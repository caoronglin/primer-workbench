package sequence

import (
	"fmt"
	"math"
	"strings"
)

// Record represents a parsed FASTA or raw sequence entry.
type Record struct {
	ID          string `json:"id"`
	Description string `json:"description,omitempty"`
	Sequence    string `json:"sequence"`
	Length      int    `json:"length"`
}

// Stats summarizes sequence nucleotide composition.
type Stats struct {
	Length    int            `json:"length"`
	GCPercent float64        `json:"gc_percent"`
	ATPercent float64        `json:"at_percent"`
	Counts    map[string]int `json:"counts"`
	Ambiguous int            `json:"ambiguous"`
	HasLower  bool           `json:"has_lowercase"`
}

// ORF represents an open reading frame found in 6-frame scan.
type ORF struct {
	Frame       int    `json:"frame"`  // +1,+2,+3,-1,-2,-3
	Strand      string `json:"strand"` // "+" or "-"
	Start       int    `json:"start"`  // 0-based inclusive on forward strand
	End         int    `json:"end"`    // 0-based exclusive on forward strand
	LengthBP    int    `json:"length_bp"`
	LengthAA    int    `json:"length_aa"`
	Protein     string `json:"protein"`
}

// MotifHit represents a regex/IUPAC motif match.
type MotifHit struct {
	Start   int    `json:"start"`
	End     int    `json:"end"`
	Strand  string `json:"strand"`
	Matched string `json:"matched"`
}

var compTable = [256]byte{}

func init() {
	for i := range compTable {
		compTable[i] = byte(i)
	}
	pairs := [][2]byte{
		{'A', 'T'}, {'T', 'A'}, {'U', 'A'}, {'G', 'C'}, {'C', 'G'},
		{'R', 'Y'}, {'Y', 'R'}, {'S', 'S'}, {'W', 'W'}, {'K', 'M'}, {'M', 'K'},
		{'B', 'V'}, {'V', 'B'}, {'D', 'H'}, {'H', 'D'}, {'N', 'N'},
		{'a', 't'}, {'t', 'a'}, {'u', 'a'}, {'g', 'c'}, {'c', 'g'},
		{'r', 'y'}, {'y', 'r'}, {'s', 's'}, {'w', 'w'}, {'k', 'm'}, {'m', 'k'},
		{'b', 'v'}, {'v', 'b'}, {'d', 'h'}, {'h', 'd'}, {'n', 'n'},
	}
	for _, p := range pairs {
		compTable[p[0]] = p[1]
	}
}

// CleanDNA strips whitespace/digits/FASTA headers (if single sequence) and validates IUPAC DNA bases.
// Preserves case if preserveCase is true (important for Primer3 PRIMER_LOWERCASE_MASKING).
func CleanDNA(raw string, preserveCase bool) (string, error) {
	lines := strings.Split(raw, "\n")
	var b strings.Builder
	b.Grow(len(raw))
	for _, line := range lines {
		t := strings.TrimSpace(line)
		if t == "" || strings.HasPrefix(t, ">") || strings.HasPrefix(t, ";") {
			continue
		}
		for i := 0; i < len(t); i++ {
			c := t[i]
			if c == ' ' || c == '\t' || c == '\r' || (c >= '0' && c <= '9') {
				continue
			}
			u := c
			if u >= 'a' && u <= 'z' {
				u -= 32
			}
			if u == 'U' {
				if preserveCase && c == 'u' {
					c = 't'
				} else {
					c = 'T'
				}
				u = 'T'
			}
			switch u {
			case 'A', 'T', 'G', 'C', 'N', 'R', 'Y', 'S', 'W', 'K', 'M', 'B', 'D', 'H', 'V':
				if preserveCase {
					b.WriteByte(c)
				} else {
					b.WriteByte(u)
				}
			default:
				return "", fmt.Errorf("invalid nucleotide character %q", c)
			}
		}
	}
	out := b.String()
	if out == "" {
		return "", fmt.Errorf("sequence is empty")
	}
	return out, nil
}

// ParseFASTA parses one or more FASTA records (or a single raw sequence).
func ParseFASTA(text string, preserveCase bool) ([]Record, error) {
	trimmed := strings.TrimSpace(text)
	if trimmed == "" {
		return nil, fmt.Errorf("empty FASTA input")
	}
	if !strings.HasPrefix(trimmed, ">") {
		clean, err := CleanDNA(trimmed, preserveCase)
		if err != nil {
			return nil, err
		}
		return []Record{{ID: "seq_1", Sequence: clean, Length: len(clean)}}, nil
	}

	var recs []Record
	var curID, curDesc string
	var sb strings.Builder

	flush := func() error {
		if curID == "" && sb.Len() == 0 {
			return nil
		}
		clean, err := CleanDNA(sb.String(), preserveCase)
		if err != nil {
			return fmt.Errorf("record %q: %w", curID, err)
		}
		recs = append(recs, Record{
			ID:          curID,
			Description: curDesc,
			Sequence:    clean,
			Length:      len(clean),
		})
		sb.Reset()
		return nil
	}

	for _, line := range strings.Split(trimmed, "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		if strings.HasPrefix(line, ">") {
			if err := flush(); err != nil {
				return nil, err
			}
			hdr := strings.TrimSpace(line[1:])
			fields := strings.Fields(hdr)
			if len(fields) > 0 {
				curID = fields[0]
				if len(fields) > 1 {
					curDesc = strings.TrimSpace(hdr[len(curID):])
				} else {
					curDesc = ""
				}
			} else {
				curID = fmt.Sprintf("seq_%d", len(recs)+1)
				curDesc = ""
			}
		} else {
			sb.WriteString(line)
		}
	}
	if err := flush(); err != nil {
		return nil, err
	}
	return recs, nil
}

// ReverseComplement returns the 5'->3' reverse complement of a DNA sequence.
func ReverseComplement(seq string) string {
	n := len(seq)
	out := make([]byte, n)
	for i := 0; i < n; i++ {
		out[n-1-i] = compTable[seq[i]]
	}
	return string(out)
}

// Analyze computes nucleotide composition statistics.
func Analyze(seq string) Stats {
	counts := map[string]int{"A": 0, "T": 0, "G": 0, "C": 0, "N": 0}
	ambig := 0
	hasLower := false
	for i := 0; i < len(seq); i++ {
		c := seq[i]
		if c >= 'a' && c <= 'z' {
			hasLower = true
			c -= 32
		}
		switch c {
		case 'A', 'T', 'G', 'C':
			counts[string(c)]++
		case 'N':
			counts["N"]++
			ambig++
		default:
			ambig++
		}
	}
	atgc := counts["A"] + counts["T"] + counts["G"] + counts["C"]
	gcPct, atPct := 0.0, 0.0
	if atgc > 0 {
		gcPct = math.Round(float64(counts["G"]+counts["C"])*10000.0/float64(atgc)) / 100.0
		atPct = math.Round(float64(counts["A"]+counts["T"])*10000.0/float64(atgc)) / 100.0
	}
	return Stats{
		Length:    len(seq),
		GCPercent: gcPct,
		ATPercent: atPct,
		Counts:    counts,
		Ambiguous: ambig,
		HasLower:  hasLower,
	}
}

// CalcGC3 computes GC content at the 3rd codon position (0-100).
func CalcGC3(seq string) float64 {
	u := strings.ToUpper(seq)
	var gc, total int
	for i := 2; i < len(u); i += 3 {
		switch u[i] {
		case 'G', 'C':
			gc++
			total++
		case 'A', 'T':
			total++
		}
	}
	if total == 0 {
		return 0
	}
	return math.Round(float64(gc)*10000.0/float64(total)) / 100.0
}

// StandardCodonTable maps DNA codons to 1-letter amino acids (* = stop).
var StandardCodonTable = map[string]byte{
	"TTT": 'F', "TTC": 'F', "TTA": 'L', "TTG": 'L',
	"CTT": 'L', "CTC": 'L', "CTA": 'L', "CTG": 'L',
	"ATT": 'I', "ATC": 'I', "ATA": 'I', "ATG": 'M',
	"GTT": 'V', "GTC": 'V', "GTA": 'V', "GTG": 'V',
	"TCT": 'S', "TCC": 'S', "TCA": 'S', "TCG": 'S',
	"CCT": 'P', "CCC": 'P', "CCA": 'P', "CCG": 'P',
	"ACT": 'T', "ACC": 'T', "ACA": 'T', "ACG": 'T',
	"GCT": 'A', "GCC": 'A', "GCA": 'A', "GCG": 'A',
	"TAT": 'Y', "TAC": 'Y', "TAA": '*', "TAG": '*',
	"CAT": 'H', "CAC": 'H', "CAA": 'Q', "CAG": 'Q',
	"AAT": 'N', "AAC": 'N', "AAA": 'K', "AAG": 'K',
	"GAT": 'D', "GAC": 'D', "GAA": 'E', "GAG": 'E',
	"TGT": 'C', "TGC": 'C', "TGA": '*', "TGG": 'W',
	"CGT": 'R', "CGC": 'R', "CGA": 'R', "CGG": 'R',
	"AGT": 'S', "AGC": 'S', "AGA": 'R', "AGG": 'R',
	"GGT": 'G', "GGC": 'G', "GGA": 'G', "GGG": 'G',
}

// Translate translates a DNA sequence in frame 0 (stopping at stop codon if toStop is true).
func Translate(dna string, toStop bool) string {
	u := strings.ToUpper(dna)
	var b strings.Builder
	b.Grow(len(u) / 3)
	for i := 0; i+3 <= len(u); i += 3 {
		aa, ok := StandardCodonTable[u[i:i+3]]
		if !ok {
			aa = 'X'
		}
		if toStop && aa == '*' {
			break
		}
		b.WriteByte(aa)
	}
	return b.String()
}

// FindORFs scans all 6 reading frames for ATG..stop ORFs with minimum amino acid length.
func FindORFs(dna string, minAA int) []ORF {
	if minAA <= 0 {
		minAA = 30
	}
	u := strings.ToUpper(dna)
	n := len(u)
	var out []ORF

	scan := func(seq string, strand string, sign int) {
		for frame := 0; frame < 3; frame++ {
			inORF := false
			orfStart := 0
			var prot strings.Builder
			for i := frame; i+3 <= len(seq); i += 3 {
				codon := seq[i : i+3]
				if !inORF {
					if codon == "ATG" {
						inORF = true
						orfStart = i
						prot.Reset()
						prot.WriteByte('M')
					}
					continue
				}
				aa, ok := StandardCodonTable[codon]
				if !ok {
					aa = 'X'
				}
				if aa == '*' {
					if prot.Len() >= minAA {
						endPos := i + 3
						fStart, fEnd := orfStart, endPos
						if strand == "-" {
							fStart = n - endPos
							fEnd = n - orfStart
						}
						out = append(out, ORF{
							Frame:    sign * (frame + 1),
							Strand:   strand,
							Start:    fStart,
							End:      fEnd,
							LengthBP: endPos - orfStart,
							LengthAA: prot.Len(),
							Protein:  prot.String(),
						})
					}
					inORF = false
				} else {
					prot.WriteByte(aa)
				}
			}
		}
	}

	scan(u, "+", 1)
	scan(ReverseComplement(u), "-", -1)
	return out
}

func iupacMatches(base, pat byte) bool {
	if base >= 'a' && base <= 'z' {
		base -= 32
	}
	if pat >= 'a' && pat <= 'z' {
		pat -= 32
	}
	switch pat {
	case 'N':
		return true
	case 'A', 'T', 'G', 'C':
		return base == pat
	case 'R':
		return base == 'A' || base == 'G'
	case 'Y':
		return base == 'C' || base == 'T'
	case 'S':
		return base == 'G' || base == 'C'
	case 'W':
		return base == 'A' || base == 'T'
	case 'K':
		return base == 'G' || base == 'T'
	case 'M':
		return base == 'A' || base == 'C'
	case 'B':
		return base == 'C' || base == 'G' || base == 'T'
	case 'D':
		return base == 'A' || base == 'G' || base == 'T'
	case 'H':
		return base == 'A' || base == 'C' || base == 'T'
	case 'V':
		return base == 'A' || base == 'C' || base == 'G'
	default:
		return base == pat
	}
}

// FindMotifs finds all IUPAC motif occurrences on both strands (0-based half-open).
func FindMotifs(dna, motif string, bothStrands bool) []MotifHit {
	u := strings.ToUpper(dna)
	m := strings.ToUpper(strings.TrimSpace(motif))
	if m == "" || len(m) > len(u) {
		return nil
	}
	var hits []MotifHit
	for i := 0; i+len(m) <= len(u); i++ {
		ok := true
		for j := 0; j < len(m); j++ {
			if !iupacMatches(u[i+j], m[j]) {
				ok = false
				break
			}
		}
		if ok {
			hits = append(hits, MotifHit{Start: i, End: i + len(m), Strand: "+", Matched: u[i : i+len(m)]})
		}
	}
	if bothStrands {
		rc := ReverseComplement(m)
		if rc != m {
			for i := 0; i+len(rc) <= len(u); i++ {
				ok := true
				for j := 0; j < len(rc); j++ {
					if !iupacMatches(u[i+j], rc[j]) {
						ok = false
						break
					}
				}
				if ok {
					hits = append(hits, MotifHit{Start: i, End: i + len(rc), Strand: "-", Matched: u[i : i+len(rc)]})
				}
			}
		}
	}
	return hits
}
