# Genome & Promoter Design Guide

## Uploading a Genome

1. Navigate to **Template Library** (模板库)
2. Click the **Drag FASTA here, or click to choose** upload area (拖拽 FASTA 到此处，或点击选择)
3. Select a FASTA file (.fa, .fasta, .fna), optionally compressed
   - **BGZF** (`.bgz`, `.bgzf`) is a block-level gzip variant. It is randomly accessible, so the FASTA index is built without expanding the whole file and regions are read straight from the compressed payload.
   - **Plain gzip** (`.gz`) has no random-access blocks. The host expands it into a seekable payload on local disk before indexing, so it needs extra temporary disk space roughly equal to the uncompressed FASTA.
   - Files up to 64 MiB use direct upload; larger files use chunked upload, up to the configured 8 GiB default limit.
   - The upload panel shows transfer progress. Cancel removes staged chunks; interrupted uploads are also cleaned by retention sweeps.
4. Wait for FASTA indexing and BLAST database preparation (job progress is shown while the page is open and resumes after refresh in Template Library). If BLAST is unavailable, its status remains unavailable; Bowtie indexes are prepared only when a separate Bowtie check is requested.
5. Once indexed, genome overview shows sequence count and total length

## Uploading Annotations (Optional)

After genome indexing:
1. Click **Upload Annotation** (上传注释)
2. Select a GFF3, GTF, or BED file, optionally compressed with gzip (`.gz`, `.gff.gz`, `.gtf.gz`, `.bed.gz`) or BGZF (`.bgz`, `.bgzf`); BGZF is the random-access variant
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
- BGZF-compressed genomes keep that random access inside the compressed file; plain `.gz` uploads are expanded once into a seekable payload, costing extra temporary disk until indexing completes.
- Upload and indexing time depends on file size, storage speed, and available local indexing tools; check the job progress for the current file.
- All data stays on your local machine — no cloud uploads


## 按 Gene ID 提取 CDS

1. 在「基因组工作区」选择已索引的 FASTA，为它上传匹配的 GFF3/GTF 注释（必须包含 CDS，BED 或 ORF 扫描不能代替）。
2. 在「按 Gene ID 提取 CDS」中输入完整 Gene ID，点击「提取 CDS」。默认按拼接后 CDS 长度选择最长转录本；等长时按 Transcript ID 排序取首个。需要其它转录本时填写可选的 Transcript ID。
3. 查看选中转录本、比较数量、链向及片段，复制或下载 FASTA。负链按转录方向反向互补，内含子不进入结果。任务可取消，错误与无匹配不会产生可下载序列。

Gene ID 精确匹配注释的 ID/gene_id，不猜测命名后缀。片段坐标为染色体 **1-based 闭区间**；FASTA 保留注释 CDS 的全部碱基与 phase 信息，不逐片段删去 phase 个碱基，不补起止密码子，也不声称完成翻译或实验验证。最大拼接长度 1,000,000 bp、目标基因最多 1,000 个转录本及 20,000 个 CDS 片段关联。重复位点、未知链向、越界或重叠注释会明确失败。

API：`POST /api/v1/genomes/{genome_id}/cds/extract`，JSON 为 `{"gene_id":"..."}` 或加 `"transcript_id":"..."`。返回 HTTP 202 与 `job_id`；通过 `GET /api/v1/jobs/{job_id}` 取得状态及完成后的 `result`，通过既有 `/jobs/{job_id}/cancel` 取消。
