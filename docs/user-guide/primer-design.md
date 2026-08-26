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

## Upload behavior

- Sequence, FASTA, annotation, and batch files are checked in the browser for an empty file and an unsupported extension before a request is sent.
- Upload cards show the selected filename, byte-level progress, percentage, and the current phase. Large FASTA files use chunked transfer rather than loading the whole file into browser memory.
- Use **Cancel upload** to abort an active transfer or cancel the pending genome-indexing task. The host remains authoritative for indexing state, so reopening the page does not create a duplicate index job.
- Reference FASTA uploads support `.fasta`, `.fa`, `.fna`, `.fas`, and gzip-compressed `.gz` files, up to the configured 4 GiB default limit.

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
- **Design score**: 0–100 Primer3/mismatch score; lower Primer3 penalty and lower template mismatch rate rank higher
- **Validation score**: 0–100 final multi-factor score combining Primer3 penalty, template match, Tm/GC/product-size fit, thermo risks, sequence complexity, terminal GC, and optional local specificity
- **Quality**: Excellent/Good/Acceptable/Poor (based on the composite design score)
- **Left/Right primer**: Sequence, start position, length, Tm, GC%
- **Product size**: Expected PCR amplicon length
- **Pair penalty**: Lower is better (0 = perfect match to Primer3 targets)
- **Mismatch rate**: Total mismatches divided by total primer bases; template N bases are treated as wildcards
- **Returned candidates**: Number of pairs controls final output. The backend generates and validates 100× that count (for example, 300 candidates for 3 requested pairs), then returns only the highest-scoring pairs; Candidate rank records the original pool rank
- **Thermo reports**: ΔG values for hairpin, homodimer, heterodimer
  - ΔG < -6 kcal/mol: High risk (red)
  - ΔG < -3 kcal/mol: Warning (yellow)
  - Otherwise: Pass (green)

## Region-based design

Primer design supports both ordinary coordinate-based design and region-based design. All three region inputs are template-relative **0-based, half-open** intervals (start,length):

- **Included regions** are the only windows where primers may be placed. If blank, the whole template is eligible.
- **Target regions** are the sequence that the amplicon should amplify or cover; the primer pair normally flanks the target.
- **Excluded regions** are forbidden primer-placement windows, useful for repeats, variants, or unwanted sequence.

## Specificity scope

Designing a primer pair automatically starts the Python BLAST workflow when an indexed reference genome is selected. The design API returns the persisted specificity job ID, and the BLAST result is polled and displayed asynchronously.

- With an indexed reference genome selected, the backend queues a local NCBI BLAST+ genome-wide scan for every returned primer pair. The result reports checked pairs, candidate-specific pairs, potential off-target pairs, and their binding sites.
- With no reference genome selected, no genome-wide claim is made. If template screening is enabled, the application checks only the supplied template sequence.

## FASTA identity and genomic context

FASTA uploads use the first record for a single design. The first token after the header marker is retained as the sequence ID and the complete header is retained as the sequence name. When a reference genome and chromosome coordinate are selected, the page reads a fixed 10 KB coordinate window by indexed random access and displays gene and mRNA/transcript annotations without scanning the entire chromosome.

## Exporting Results

Use the **Export** button in Quality Review to download results as CSV, TSV, or XLSX. The first four columns remain pair_id, name, left_seq, and right_seq. Following columns contain explicit left/right genomic start/end coordinates, product size and product sequence, the template sequence, strand/orientation, template identity, existing Primer3 parameters, thermodynamic values, and quality/mismatch metrics. Coordinates are human-readable 1-based inclusive values and the coordinate_system column identifies whether they are chromosome or template-relative.
