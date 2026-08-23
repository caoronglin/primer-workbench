# Primer Design Guide

## Quick Start

1. Navigate to **Sequence Prep** (序列准备)
2. Paste or upload your DNA template sequence (ACGTN, FASTA format accepted)
3. Click **Analyze** to check GC%, length, and quality
4. Switch to **Primer Design** (引物设计)
5. Select a preset: qPCR, Standard PCR, Cloning, or Sequencing
6. Adjust product size, primer length, Tm, GC ranges as needed
7. Click **Design Primers** (设计引物)
8. Review results in **Quality Review** (质量复核)

## Parameters

### Basic Parameters

- **Product Size Range**: Expected PCR product length (e.g., 80-400 bp for qPCR)
- **Primer Length**: Min/Opt/Max (default 18/20/27)
- **Tm**: Melting temperature (default 56-64°C, opt 60°C)
- **GC%**: GC content range (default 30-70%)

### Advanced Parameters

Access all Primer3 parameters in the advanced panel:
- Stability parameters (dG thresholds for hairpins, dimers)
- Internal probe parameters (for dual-labeled probes)
- Mispriming library parameters
- Position penalties and weights
- Salt and dNTP concentrations

### Boundary Protection

When enabled, automatically constrains primers to within N bp of target regions. Useful for:
- Site-directed mutagenesis
- SNP genotyping
- Exon boundary placement

### Auto-Optimize

If no primers are found with current parameters, auto-optimize progressively relaxes:
1. Widens Tm range by ±2°C
2. Widens GC range by ±5%
3. Expands product size range to 60-1200 bp

## Interpreting Results

Each primer pair shows:
- **Quality**: Excellent/Good/Acceptable/Poor (based on penalty score)
- **Left/Right primer**: Sequence, start position, length, Tm, GC%
- **Product size**: Expected PCR amplicon length
- **Pair penalty**: Lower is better (0 = perfect match to targets)
- **Thermo reports**: ΔG values for hairpin, homodimer, heterodimer
  - ΔG < -6 kcal/mol: High risk (red)
  - ΔG < -3 kcal/mol: Warning (yellow)
  - Otherwise: Pass (green)

## Exporting Results

Use the **Export** button in Quality Review to download results as CSV, TSV, or XLSX.
