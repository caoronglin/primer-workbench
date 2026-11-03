# Primer Design Guide

## In-app help

Open **Help & Guide** (使用帮助) from the sidebar or top-bar help icon (`#/usage`). The bilingual guide covers four-step onboarding, searchable workflows, computational versus experimental evidence, coordinate conversion, and troubleshooting.

Genome-wide `screen_specificity` is **off by default**; choosing a genome alone neither enables screening nor proves specificity. Enable it deliberately and inspect complete BLAST evidence before drawing a reference-scoped conclusion. While it stays off, the design result is marked as not screened rather than as a verified pass.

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
- Reference FASTA uploads support `.fasta`, `.fa`, `.fna`, `.fas`, and compressed FASTA: gzip (`.gz`) and BGZF (`.bgz`, `.bgzf`), up to the configured 8 GiB default limit. Annotation uploads accept `.gff`, `.gff3`, `.gtf`, and `.bed`, compressed the same way.
- BGZF is a block-level gzip variant and is randomly accessible, so indexing reads it in place. Plain gzip has no seekable blocks, so the host expands it into a seekable payload first, which costs extra temporary disk roughly the size of the uncompressed FASTA.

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
- **Design score**: 0–100 composite Primer3 score; lower Primer3 penalty and stronger template match rank higher
- **Validation score**: 0–100 final multi-factor score combining Primer3 penalty, template match, Tm/GC/product-size fit, thermo risks, sequence complexity, terminal GC, and optional background whole-genome specificity
- **Quality**: Excellent/Good/Acceptable/Poor (based on the composite design score)
- **Left/Right primer**: Sequence, start position, length, Tm, GC%
- **Product size**: Expected PCR amplicon length
- **Pair penalty**: Lower is better (0 = perfect match to Primer3 targets)
- **Mismatch evidence**: Template and whole-genome mismatch fields remain available in exported/audit data; the design cards keep this backend evidence out of the primary result display
- **Returned candidates**: Number of pairs controls final output. The backend generates 100× that count (for example, 300 candidates for 3 requested pairs), ranks the broad pool, and returns only the highest-scoring pairs; Candidate rank records the original pool rank
- **Specificity prefilter**: Before the whole-genome BLAST job, candidates below the Primer3 score or composite validation threshold, or with high thermodynamic risk, are removed. The default thresholds are 60/60, with at most 10 candidates per requested pair and 200 candidates total. Pairs reusing an identical left or right oligo are placed after sequence-diverse pairs. The collapsible specificity-policy panel lets advanced users tune these limits; the final display count remains unchanged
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

When **screen_specificity** is enabled and an indexed reference genome is selected, the design flow can start a persisted BLAST whole-genome specificity job. Preliminary candidates remain visible while the job is pending; evidence and rank update on completion. Missing, failed, unavailable, or truncated evidence never means a verified pass.

- When specificity screening is enabled with an indexed reference, the backend queues a whole-genome BLAST background job for the screened candidates. It records checked pairs, potential off-target pairs, binding sites, and unavailable or incomplete evidence. API clients can explicitly enable Bowtie as supplementary evidence.
- The automatic specificity score and recommendation use BLAST evidence only. A missing or low Bowtie score cannot block or change the BLAST result. The BLAST ranking score is a heuristic, not an estimated PCR success probability.
- With no reference genome selected, no genome-wide claim is made. If template screening is enabled, the application checks only the supplied template sequence.

## FASTA identity and genomic context

FASTA uploads use the first record for a single design. The first token after the header marker is retained as the sequence ID and the complete header is retained as the sequence name. When a reference genome and chromosome coordinate are selected, the page reads a fixed 10 KB coordinate window by indexed random access and displays gene and mRNA/transcript annotations without scanning the entire chromosome.

Coordinate design supports either a target position with editable upstream/downstream lengths or a custom 1-based inclusive interval. In custom-interval mode, the target position may be left blank and defaults to the interval midpoint; the extracted interval is converted to the template-relative Primer3 coordinates automatically.

## Exporting Results

Use the **Export** button in Quality Review to download results as CSV, TSV, or XLSX. The first four columns remain pair_id, name, left_seq, and right_seq. Following columns contain explicit left/right genomic start/end coordinates, product size and product sequence, the template sequence, strand/orientation, template identity, existing Primer3 parameters, thermodynamic values, and quality/mismatch metrics. Coordinates are human-readable 1-based inclusive values and the coordinate_system column identifies whether they are chromosome or template-relative.
