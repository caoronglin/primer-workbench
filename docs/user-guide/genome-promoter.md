# Genome & Promoter Design Guide

## Uploading a Genome

1. Navigate to **Genome Workspace** (基因组工作区)
2. Click **Upload Genome** (上传基因组)
3. Select a FASTA file (.fa, .fasta, .fa.gz if decompressed)
   - Small files (< 50MB): direct upload
   - Large files (50-500MB): automatic chunked upload with progress
4. Wait for indexing (progress shown in real-time)
5. Once indexed, genome overview shows sequence count and total length

## Uploading Annotations (Optional)

After genome indexing:
1. Click **Upload Annotation** (上传注释)
2. Select GFF3, GTF, or BED file
3. Annotations appear in the feature browser

## Finding CDS/ORFs

1. With a genome indexed, click **Scan CDS/ORF** (扫描CDS/ORF)
2. Configure:
   - Minimum ORF length (default: 150 nt = 50 amino acids)
   - Start codons (default: ATG)
   - Stop codons (default: TAA, TAG, TGA)
   - Both strands (default: yes)
   - Specific sequence ID (optional, scan one contig only)
3. Submit job — progress updates per sequence
4. Browse results in paginated feature table

## Designing Promoter Primers

To design primers for a gene promoter region:

1. Find your gene/CDS in the feature browser (from ORF scan or GFF annotation)
2. Click **Design Promoter Primers** (设计启动子引物)
3. Configure region:
   - **Upstream**: bp before CDS start (default: 2000 bp)
   - **Downstream**: bp after CDS start (default: 200 bp)
   - Strand is auto-detected from the feature
4. Adjust primer design parameters if needed
5. Submit — the system:
   - Extracts the promoter region from indexed genome
   - Places a target near the transcription start
   - Runs Primer3 with promoter-appropriate defaults
6. Review results in the results panel

## Performance Notes

- Genomes are indexed once and stored locally
- FASTA index allows random access without loading full sequences
- 500MB E. coli genome: ~30 seconds to index
- CDS scan of 500MB genome: ~2-5 minutes depending on min length
- All data stays on your local machine — no cloud uploads
