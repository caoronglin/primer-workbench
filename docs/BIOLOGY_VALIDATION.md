# Real Biological Validation Report

All validations below are executed automatically by `go test -v -race ./...` against compiled official **Primer3 2.6.1 (C)** (`libprimer3 release 2.6.1`).

## 1. Thermodynamic Golden Fixtures (SantaLucia 1998)
Conditions: `PRIMER_SALT_MONOVALENT=50 mM`, `PRIMER_SALT_DIVALENT=1.5 mM`, `PRIMER_DNTP_CONC=0.6 mM`, `PRIMER_DNA_CONC=50 nM`, SantaLucia (1998) nearest-neighbor parameters (`tm_method=1`, `salt_corrections=1`).

| Oligo ID | Sequence (5′→3′) | Golden Reference Tm (°C) | Primer3 2.6.1 C Result (°C) | Delta (Δ°C) | Status |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `polyA` | `AAAAAAAAAAAAAAAAAAAA` | `41.5085` | `41.5085` | `0.000000` | PASS |
| `polyT` | `TTTTTTTTTTTTTTTTTTTT` | `41.5085` | `41.5085` | `0.000000` | PASS |
| `polyG` | `GGGGGGGGGGGGGGGGGGGG` | `77.8278` | `77.8278` | `0.000000` | PASS |
| `polyC` | `CCCCCCCCCCCCCCCCCCCC` | `77.8278` | `77.8278` | `0.000000` | PASS |

### Secondary Structure (`ntthal`)
- **Known Hairpin** `CCGCAGTAAGCTGCGG`:
  - `structure_found = true`
  - `Tm = 75.23°C`
  - `ΔG = -5553.0 cal/mol`, `ΔH = -50600.0 cal/mol`

## 2. Real Gene Primer Design Verification

### 2.1 *Homo sapiens* GAPDH (`NM_002046.7`)
- **Task**: Generic PCR (`product_size_range=150-350`, `opt_tm=60°C`, `num_return=5`)
- **Result**: 5 valid pairs returned.
- **Top Pair (#1)**:
  - Forward: `GATTTGGTCGTATTGGGCGC` (`Tm = 59.97°C`, `GC = 55.0%`)
  - Reverse: `AAATGAGCCCCAGCCTTCTC` (`Tm = 60.03°C`, `GC = 55.0%`)
  - Product size: `307 bp`, Penalty: `0.0626`
- **Coordinate & Strand Verification**: Forward sequence matches template substring `[left.start, left.end)` verbatim; Reverse sequence matches exact reverse-complement of template substring `[right.start, right.end)`.

### 2.2 SARS-CoV-2 N-Gene (`NC_045512.2`) TaqMan qPCR
- **Task**: qPCR with internal hydrolysis probe (`pick_internal=true`, `product_size_range=80-160`)
- **Top Result**:
  - Amplicon: `138 bp`
  - Forward `Tm = 60.04°C`, Reverse `Tm = 59.97°C`
  - Internal Probe: `TGGCTGGCAATGGCGGTGATGCTGC` (`Tm = 66.30°C`), strictly positioned between forward end and reverse start.

## 3. Cloning & Codon Synthesis Verification
- **Circular Restriction Digest** (`EcoRI` + `BamHI`): 2 cut sites yield 2 circular wrap-around fragments whose lengths sum exactly to template length.
- **GFP Codon Optimization** (*E. coli*, avoiding `EcoRI`, `BamHI`, `BsaI`, max homopolymer `5 bp`): Independent re-translation confirms 100% amino acid identity, 0 forbidden enzyme sites, and homopolymer length ≤ 5 bp.

## 4. Scientific Honesty Guarantees
- Specificity screening is **opt-in**; unscreened runs report `not_requested`.
- When external `blastn` or `bowtie` binaries are absent, the API reports `available: false` and never fabricates a passing specificity result.
