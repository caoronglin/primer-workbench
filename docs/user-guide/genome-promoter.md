# Genome & Promoter Design Guide

## Uploading a Genome

1. Navigate to **Template Library** (模板库)
2. Click the **Drag FASTA here, or click to choose** upload area (拖拽 FASTA 到此处，或点击选择)
3. Select a FASTA file (.fa, .fasta, .fna, or a gzip-compressed FASTA)
   - Files up to 8 MiB use direct upload; larger files use chunked upload, up to the configured 4 GiB default limit.
   - The upload panel shows transfer progress. Cancel removes staged chunks; interrupted uploads are also cleaned by retention sweeps.
4. Wait for FASTA indexing and BLAST database preparation (job progress is shown while the page is open and resumes after refresh in Template Library). If BLAST is unavailable, its status remains unavailable; Bowtie indexes are prepared only when a separate Bowtie check is requested.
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
- Upload and indexing time depends on file size, storage speed, and available local indexing tools; check the job progress for the current file.
- All data stays on your local machine — no cloud uploads
