package synthesis

import (
	"fmt"
	"strings"

	"github.com/caoronglin/primer/internal/cloning"
	"github.com/caoronglin/primer/internal/sequence"
)

// OptimizeRequest configures protein back-translation or CDS codon optimization.
type OptimizeRequest struct {
	InputType      string   `json:"input_type"`      // "protein" or "dna"
	Sequence       string   `json:"sequence"`
	Host           string   `json:"host"`            // "ecoli", "human", "yeast", "arabidopsis"
	AvoidEnzymes   []string `json:"avoid_enzymes"`
	MaxHomopolymer int      `json:"max_homopolymer"` // default 5
}

// IndependentVerification proves the optimized DNA matches the target protein and constraints
// using a separate, independent code path from the optimizer.
type IndependentVerification struct {
	ProteinIdentityExact bool     `json:"protein_identity_exact"`
	RetranslatedProtein  string   `json:"retranslated_protein"`
	ForbiddenSitesFound  []string `json:"forbidden_sites_found"`
	MaxHomopolymerFound  int      `json:"max_homopolymer_found"`
	GCPercent            float64  `json:"gc_percent"`
	GC3Percent           float64  `json:"gc3_percent"`
	Passed               bool     `json:"passed"`
}

// OptimizeResult holds the codon-optimized CDS and its independent verification.
type OptimizeResult struct {
	Host            string                  `json:"host"`
	OriginalProtein string                  `json:"original_protein"`
	OptimizedDNA    string                  `json:"optimized_dna"`
	LengthBP        int                     `json:"length_bp"`
	LengthAA        int                     `json:"length_aa"`
	Verification    IndependentVerification `json:"verification"`
}

// Ranked preferred codons by host organism (most frequent first).
var hostCodons = map[string]map[byte][]string{
	"ecoli": {
		'A': {"GCG", "GCC", "GCA", "GCT"}, 'C': {"TGC", "TGT"}, 'D': {"GAT", "GAC"},
		'E': {"GAA", "GAG"}, 'F': {"TTT", "TTC"}, 'G': {"GGC", "GGT", "GGG", "GGA"},
		'H': {"CAT", "CAC"}, 'I': {"ATT", "ATC", "ATA"}, 'K': {"AAA", "AAG"},
		'L': {"CTG", "TTA", "TTG", "CTT", "CTC", "CTA"}, 'M': {"ATG"}, 'N': {"AAC", "AAT"},
		'P': {"CCG", "CCA", "CCT", "CCC"}, 'Q': {"CAG", "CAA"}, 'R': {"CGT", "CGC", "CGG", "CGA", "AGA", "AGG"},
		'S': {"AGC", "TCT", "TCC", "TCG", "AGT", "TCA"}, 'T': {"ACC", "ACG", "ACT", "ACA"},
		'V': {"GTG", "GTT", "GTC", "GTA"}, 'W': {"TGG"}, 'Y': {"TAT", "TAC"}, '*': {"TAA", "TGA", "TAG"},
	},
	"human": {
		'A': {"GCC", "GCT", "GCA", "GCG"}, 'C': {"TGC", "TGT"}, 'D': {"GAC", "GAT"},
		'E': {"GAG", "GAA"}, 'F': {"TTC", "TTT"}, 'G': {"GGC", "GGG", "GGA", "GGT"},
		'H': {"CAC", "CAT"}, 'I': {"ATC", "ATT", "ATA"}, 'K': {"AAG", "AAA"},
		'L': {"CTG", "CTC", "TTG", "CTT", "TTA", "CTA"}, 'M': {"ATG"}, 'N': {"AAC", "AAT"},
		'P': {"CCC", "CCT", "CCA", "CCG"}, 'Q': {"CAG", "CAA"}, 'R': {"AGA", "AGG", "CGG", "CGC", "CGA", "CGT"},
		'S': {"AGC", "TCC", "TCT", "AGT", "TCA", "TCG"}, 'T': {"ACC", "ACA", "ACT", "ACG"},
		'V': {"GTG", "GTC", "GTT", "GTA"}, 'W': {"TGG"}, 'Y': {"TAC", "TAT"}, '*': {"TGA", "TAA", "TAG"},
	},
	"yeast": {
		'A': {"GCT", "GCC", "GCA", "GCG"}, 'C': {"TGT", "TGC"}, 'D': {"GAT", "GAC"},
		'E': {"GAA", "GAG"}, 'F': {"TTT", "TTC"}, 'G': {"GGT", "GGA", "GGC", "GGG"},
		'H': {"CAT", "CAC"}, 'I': {"ATT", "ATC", "ATA"}, 'K': {"AAA", "AAG"},
		'L': {"TTG", "TTA", "CTA", "CTT", "CTG", "CTC"}, 'M': {"ATG"}, 'N': {"AAT", "AAC"},
		'P': {"CCA", "CCT", "CCC", "CCG"}, 'Q': {"CAA", "CAG"}, 'R': {"AGA", "AGG", "CGT", "CGA", "CGC", "CGG"},
		'S': {"TCT", "TCC", "TCA", "AGT", "AGC", "TCG"}, 'T': {"ACT", "ACA", "ACC", "ACG"},
		'V': {"GTT", "GTC", "GTA", "GTG"}, 'W': {"TGG"}, 'Y': {"TAT", "TAC"}, '*': {"TAA", "TGA", "TAG"},
	},
	"arabidopsis": {
		'A': {"GCT", "GCA", "GCC", "GCG"}, 'C': {"TGT", "TGC"}, 'D': {"GAT", "GAC"},
		'E': {"GAA", "GAG"}, 'F': {"TTT", "TTC"}, 'G': {"GGA", "GGT", "GGC", "GGG"},
		'H': {"CAT", "CAC"}, 'I': {"ATT", "ATC", "ATA"}, 'K': {"AAG", "AAA"},
		'L': {"CTT", "TTG", "CTC", "TTA", "CTG", "CTA"}, 'M': {"ATG"}, 'N': {"AAC", "AAT"},
		'P': {"CCA", "CCT", "CCG", "CCC"}, 'Q': {"CAA", "CAG"}, 'R': {"AGA", "AGG", "CGT", "CGC", "CGA", "CGG"},
		'S': {"TCT", "TCC", "TCA", "AGT", "AGC", "TCG"}, 'T': {"ACT", "ACA", "ACC", "ACG"},
		'V': {"GTT", "GTG", "GTC", "GTA"}, 'W': {"TGG"}, 'Y': {"TAC", "TAT"}, '*': {"TGA", "TAA", "TAG"},
	},
}

// Optimize performs codon optimization avoiding restriction sites & homopolymers
// (with 1-codon backtracking for junction constraints), then runs independent re-verification.
func Optimize(req OptimizeRequest) (*OptimizeResult, error) {
	host := strings.ToLower(strings.TrimSpace(req.Host))
	if host == "" {
		host = "ecoli"
	}
	table, ok := hostCodons[host]
	if !ok {
		return nil, fmt.Errorf("unsupported host organism %q (supported: ecoli, human, yeast, arabidopsis)", host)
	}
	maxHomo := req.MaxHomopolymer
	if maxHomo <= 0 {
		maxHomo = 5
	}

	var protein string
	inputType := strings.ToLower(strings.TrimSpace(req.InputType))
	if inputType == "dna" || inputType == "cds" {
		dna, err := sequence.CleanDNA(req.Sequence, false)
		if err != nil {
			return nil, err
		}
		if len(dna)%3 != 0 {
			return nil, fmt.Errorf("CDS length %d is not a multiple of 3", len(dna))
		}
		protein = sequence.Translate(dna, false)
	} else {
		var sb strings.Builder
		for _, ch := range strings.ToUpper(req.Sequence) {
			if ch == ' ' || ch == '\n' || ch == '\r' || ch == '\t' {
				continue
			}
			if _, exists := table[byte(ch)]; !exists {
				return nil, fmt.Errorf("invalid amino acid %q", ch)
			}
			sb.WriteByte(byte(ch))
		}
		protein = sb.String()
	}
	if protein == "" {
		return nil, fmt.Errorf("empty protein sequence")
	}

	type forbidden struct {
		name string
		site string
	}
	var avoid []forbidden
	for _, ename := range req.AvoidEnzymes {
		if e, ok := cloning.LookupEnzyme(ename); ok {
			avoid = append(avoid, forbidden{name: e.Name, site: e.Site})
			rc := sequence.ReverseComplement(e.Site)
			if rc != e.Site {
				avoid = append(avoid, forbidden{name: e.Name + "(RC)", site: rc})
			}
		}
	}

	isClean := func(window string) bool {
		if longestRun(window) > maxHomo {
			return false
		}
		for _, f := range avoid {
			if strings.Contains(window, f.site) {
				return false
			}
		}
		return true
	}

	codons := make([]string, len(protein))
	for i := 0; i < len(protein); i++ {
		cands := table[protein[i]]
		// Last 4 codons before i
		startIdx := i - 4
		if startIdx < 0 {
			startIdx = 0
		}
		prefix := strings.Join(codons[startIdx:i], "")

		picked := ""
		for _, cand := range cands {
			if isClean(prefix + cand) {
				picked = cand
				break
			}
		}
		// 1-codon backtracking if junction with i-1 violated homopolymer or site constraint
		if picked == "" && i > 0 {
			prevCands := table[protein[i-1]]
			prevStart := i - 5
			if prevStart < 0 {
				prevStart = 0
			}
			prevPrefix := strings.Join(codons[prevStart:i-1], "")
			for _, pc := range prevCands {
				if !isClean(prevPrefix + pc) {
					continue
				}
				for _, cand := range cands {
					if isClean(prevPrefix + pc + cand) {
						codons[i-1] = pc
						picked = cand
						break
					}
				}
				if picked != "" {
					break
				}
			}
		}
		if picked == "" {
			picked = cands[0]
		}
		codons[i] = picked
	}

	optDNA := strings.Join(codons, "")

	// Independent re-verification pass (separate translation + site/homopolymer check)
	retranslated := sequence.Translate(optDNA, false)
	exactMatch := retranslated == protein
	var foundSites []string
	for _, f := range avoid {
		if strings.Contains(optDNA, f.site) {
			foundSites = append(foundSites, f.name)
		}
	}
	maxRun := longestRun(optDNA)
	stats := sequence.Analyze(optDNA)

	ver := IndependentVerification{
		ProteinIdentityExact: exactMatch,
		RetranslatedProtein:  retranslated,
		ForbiddenSitesFound:  foundSites,
		MaxHomopolymerFound:  maxRun,
		GCPercent:            stats.GCPercent,
		GC3Percent:           sequence.CalcGC3(optDNA),
		Passed:               exactMatch && len(foundSites) == 0 && maxRun <= maxHomo,
	}

	return &OptimizeResult{
		Host:            host,
		OriginalProtein: protein,
		OptimizedDNA:    optDNA,
		LengthBP:        len(optDNA),
		LengthAA:        len(protein),
		Verification:    ver,
	}, nil
}

func longestRun(s string) int {
	if s == "" {
		return 0
	}
	best, cur := 1, 1
	for i := 1; i < len(s); i++ {
		if s[i] == s[i-1] {
			cur++
			if cur > best {
				best = cur
			}
		} else {
			cur = 1
		}
	}
	return best
}
