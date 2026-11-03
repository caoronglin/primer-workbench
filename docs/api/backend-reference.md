# 后端函数 / API 参考

> 本文件由 `scripts/docgen_backend_reference.py` 从源码 AST 生成；生成时间 2026-11-03 07:12 UTC。
> 状态：`参考`。无 `spec.md`，行为以当前实现为准（来源逐条标注）。

## 范围与约定

- 覆盖 `primer3/web/api/v1/`、`primer3/web/services/`、`primer3/web/schemas/`、`primer3/web/settings.py`。
- 不含 vendored `primer3/src/`（C 库）与前端。
- 每条目的 `来源：path:line` 可点击到源码核对；标注 `待确认` 表示来源中未给出明确说明。

## v1 端点

由 `api/v1/*.py` 的 `@router.<method>` 装饰器抽取。

| Method | Path | 处理函数 | 说明 | 来源 |
|---|---|---|---|---|
| `POST` | `/analysis/export` | `export_analysis` | Export a completed quality or thermodynamic analysis as a workbook. | `primer3/web/api/v1/batch.py:321` |
| `POST` | `/batch/design` | `batch_design` | Submit a batch design job. | `primer3/web/api/v1/batch.py:115` |
| `GET` | `/batch/{job_id}` | `get_batch_job` | Get batch job status and partial results. | `primer3/web/api/v1/batch.py:255` |
| `POST` | `/cloning/digest` | `digest` | Digest a pasted sequence or one stored template with an enzyme set. | `primer3/web/api/v1/cloning.py:45` |
| `GET` | `/cloning/enzymes` | `list_enzymes` | Enzyme catalogue with the cut notation this build can stand behind. | `primer3/web/api/v1/cloning.py:31` |
| `POST` | `/cloning/outward-design` | `outward_design` | Design an outward-facing pair on a circular template. | `primer3/web/api/v1/cloning.py:56` |
| `POST` | `/cloning/outward-design/jobs` | `outward_design_job` | Queue a bounded circular design; cancellation is checked before publication. | `primer3/web/api/v1/cloning.py:76` |
| `POST` | `/design` | `design_primers` | Design primers for a given sequence. | `primer3/web/api/v1/design.py:15` |
| `GET` | `/engine` | `engine_info` | Get information about the Primer3 engine. | `primer3/web/api/v1/engine.py:12` |
| `GET` | `/exports/{job_id}` | `export_results` | Export job results as CSV/TSV. | `primer3/web/api/v1/batch.py:336` |
| `GET` | `/genome/resources` | `list_reference_resources` | List packaged demo/reference manifests available for local installation. | `primer3/web/api/v1/genome.py:465` |
| `POST` | `/genome/resources/{resource_id}/install` | `install_reference_resource` | Install and index one packaged FASTA plus its bundled annotation. | `primer3/web/api/v1/genome.py:471` |
| `GET` | `/genomes` | `list_genomes` | List indexed genomes, optionally filtered and paginated. | `primer3/web/api/v1/genome.py:517` |
| `POST` | `/genomes` | `upload_genome` | Upload a FASTA file (multipart/form-data) and immediately start indexing. | `primer3/web/api/v1/genome.py:50` |
| `POST` | `/genomes/from-sequence` | `create_genome_from_sequence` | Save a pasted template sequence as a single-contig FASTA genome. | `primer3/web/api/v1/genome.py:87` |
| `DELETE` | `/genomes/{genome_id}` | `delete_genome` | Delete a genome and all derived indexes/reference sidecars. | `primer3/web/api/v1/genome.py:782` |
| `GET` | `/genomes/{genome_id}` | `get_genome` | Get genome info (metadata, stats). | `primer3/web/api/v1/genome.py:494` |
| `PATCH` | `/genomes/{genome_id}` | `rename_genome` | Rename a genome display label without changing its content hash. | `primer3/web/api/v1/genome.py:546` |
| `POST` | `/genomes/{genome_id}/annotations` | `upload_annotation` | Upload a reference or repeat GFF, GTF, or BED annotation. | `primer3/web/api/v1/genome.py:683` |
| `POST` | `/genomes/{genome_id}/cds/extract` | `extract_gene_cds` | 按精确 Gene ID 排队提取拼接 CDS；通过 jobs API 查询或取消。 | `primer3/web/api/v1/genome.py:762` |
| `GET` | `/genomes/{genome_id}/feature-types` | `get_feature_types` | List the annotation types a genome carries, with whole-selection counts. | `primer3/web/api/v1/genome.py:500` |
| `GET` | `/genomes/{genome_id}/features` | `get_features` | Get paginated CDS/ORF/annotation features with optional GFF/GTF parent closure. | `primer3/web/api/v1/genome.py:553` |
| `GET` | `/genomes/{genome_id}/region` | `extract_genome_region` | Extract sequence around a 1-based chromosome coordinate. | `primer3/web/api/v1/genome.py:748` |
| `POST` | `/genomes/{genome_id}/repeat-annotations` | `upload_repeat_annotation` | Upload or replace the current TE/repeat overlay without replacing gene models. | `primer3/web/api/v1/genome.py:694` |
| `POST` | `/genomes/{genome_id}/supporting-files` | `upload_supporting_files` | Attach gene annotation, the current TE/repeat overlay, and/or samtools .fai. | `primer3/web/api/v1/genome.py:704` |
| `GET` | `/health` | `health_check` | Liveness check. | `primer3/web/api/v1/health.py:11` |
| `GET` | `/jobs` | `list_jobs` | List recent owned jobs as compact summaries by default. | `primer3/web/api/v1/jobs.py:34` |
| `GET` | `/jobs/queue` | `get_queue_status` | Return bounded-queue telemetry scoped to this browser capability. | `primer3/web/api/v1/jobs.py:17` |
| `GET` | `/jobs/{job_id}` | `get_job` | Get job status and result. | `primer3/web/api/v1/jobs.py:24` |
| `POST` | `/jobs/{job_id}/cancel` | `cancel_job` | Cancel a running job. | `primer3/web/api/v1/jobs.py:57` |
| `GET` | `/jobs/{job_id}/events` | `job_events` | Stream job updates as named Server-Sent Events. | `primer3/web/api/v1/jobs.py:65` |
| `POST` | `/local-data/catalog` | `scan_local_data` | List supported reference/template files under the configured local root. | `primer3/web/api/v1/local_data.py:11` |
| `POST` | `/methylation/design` | `design_methylation_primers` | Design experimental BSP or MSP primers with MethPrimer-inspired rules. | `primer3/web/api/v1/methylation.py:11` |
| `GET` | `/presets` | `list_presets` | List all presets (built-in + custom). | `primer3/web/api/v1/presets.py:12` |
| `POST` | `/presets` | `create_preset` | Create a custom preset. | `primer3/web/api/v1/presets.py:18` |
| `DELETE` | `/presets/{preset_id}` | `delete_preset` | Delete a custom preset. | `primer3/web/api/v1/presets.py:39` |
| `GET` | `/presets/{preset_id}` | `get_preset` | Get a preset by ID. | `primer3/web/api/v1/presets.py:24` |
| `PATCH` | `/presets/{preset_id}` | `update_preset` | Update a custom preset. | `primer3/web/api/v1/presets.py:33` |
| `GET` | `/primer3/params` | `get_params` | Get Primer3 parameter registry. | `primer3/web/api/v1/primer3.py:80` |
| `POST` | `/primer3/run` | `primer3_run` | Run a validated low-level Primer3 utility operation. | `primer3/web/api/v1/primer3.py:98` |
| `POST` | `/promoters/design` | `design_promoter` | Design promoter primers for a CDS region. | `primer3/web/api/v1/genome.py:608` |
| `POST` | `/quality/analyze` | `quality_analyze` | Analyze primer-pair quality and optional qPCR validation evidence. | `primer3/web/api/v1/batch.py:292` |
| `GET` | `/ready` | `readiness_check` | Readiness check - verifies data directories exist and Primer3 engine is available. | `primer3/web/api/v1/health.py:17` |
| `POST` | `/sequence/analyze` | `analyze_sequence` | Analyze a sequence (GC%, length, N count, windowed GC). | `primer3/web/api/v1/sequence.py:34` |
| `POST` | `/sequence/extract` | `extract_subsequence` | Extract a subsequence by coordinates. | `primer3/web/api/v1/sequence.py:54` |
| `POST` | `/sequence/filter` | `filter_sequence` | Preview strict base filtering (ACGTN only). | `primer3/web/api/v1/sequence.py:73` |
| `POST` | `/sequence/reverse-complement` | `reverse_complement` | Get reverse complement of a sequence. | `primer3/web/api/v1/sequence.py:46` |
| `POST` | `/sequence/upload` | `upload_sequence` | Upload and parse a sequence file (FASTA/FASTQ/plain). | `primer3/web/api/v1/sequence.py:64` |
| `POST` | `/specificity/blast` | `blast_specificity` | Start a local NCBI BLAST+ Primer-BLAST-style specificity job. | `primer3/web/api/v1/specificity.py:147` |
| `GET` | `/specificity/blast/status` | `blast_status` | Report whether local NCBI BLAST+ can be used without unpacking archives. | `primer3/web/api/v1/specificity.py:72` |
| `POST` | `/specificity/bowtie` | `bowtie_specificity` | Start a Bowtie 1 mismatch-scoring job. | `primer3/web/api/v1/specificity.py:167` |
| `GET` | `/specificity/bowtie/status` | `bowtie_status` | Report whether Bowtie 1 and bowtie-build are available. | `primer3/web/api/v1/specificity.py:78` |
| `POST` | `/specificity/genome` | `genome_specificity` | Start a bounded genome-wide specificity check job. | `primer3/web/api/v1/specificity.py:113` |
| `POST` | `/specificity/local` | `local_specificity` | Check a primer or pair within a supplied local template. | `primer3/web/api/v1/specificity.py:83` |
| `POST` | `/synthesis/jobs/{job_id}/save-template` | `save_synthesis_template` | Persist a finished run as a new library entry derived from its source. | `primer3/web/api/v1/synthesis.py:78` |
| `POST` | `/synthesis/optimize` | `optimize` | Start a codon-optimisation job. | `primer3/web/api/v1/synthesis.py:30` |
| `POST` | `/thermo` | `thermo_analysis` | Run Primer3 nearest-neighbor thermodynamic analysis. | `primer3/web/api/v1/thermo.py:19` |
| `POST` | `/uploads` | `init_or_direct_upload` | Handle uploads: small files via multipart, large via chunked init. | `primer3/web/api/v1/genome.py:297` |
| `DELETE` | `/uploads/{upload_id}` | `cancel_upload` | Remove staged chunks when a browser cancels or fails an upload. | `primer3/web/api/v1/genome.py:458` |
| `POST` | `/uploads/{upload_id}/chunks` | `upload_chunk` | Stream one raw chunk to disk before atomically publishing it to storage. | `primer3/web/api/v1/genome.py:335` |
| `POST` | `/uploads/{upload_id}/complete` | `complete_upload` | Accept a finished chunked upload and queue finalize + indexing. | `primer3/web/api/v1/genome.py:372` |

## 服务层公开 API

按模块列出 `primer3/web/services/` 的模块级公开函数/类。下划线前缀的内部符号已省略；参数/返回标注原样取自源码签名。

### `primer3/web/services/batch_service.py`

_Batch primer design service._

#### class `BatchService`

- 来源：`primer3/web/services/batch_service.py:115`
- 说明：Handles batch primer design from table input (CSV/TSV/XLSX).
- `def process_batch(self, table_data: bytes | pd.DataFrame, params: dict[str, Any] | None = None, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/batch_service.py:128`
- `def get_result(self, job_id: str) -> dict[str, Any] | None` — 来源 `primer3/web/services/batch_service.py:385`
- `def export_results(self, job_id: str, fmt: str = 'csv') -> tuple[bytes, str, str]` — 来源 `primer3/web/services/batch_service.py:398`
- `def export_result_dict(self, result: dict[str, Any], fmt: str = 'csv', filename: str = 'primer3-batch-results') -> tuple[bytes, str, str]` — 来源 `primer3/web/services/batch_service.py:409`

```python
def get_batch_service() -> BatchService
```

- 来源：`primer3/web/services/batch_service.py:485`

### `primer3/web/services/blast_service.py`

_Local NCBI BLAST+ integration used by the Primer-BLAST-style checker._

#### class `BlastService`

- 来源：`primer3/web/services/blast_service.py:138`
- 说明：Resolve, lazily extract, and run the locally bundled NCBI BLAST+ tools.
- `def availability(self) -> dict[str, Any]` — 来源 `primer3/web/services/blast_service.py:214`
- `def index_status(self, genome_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/blast_service.py:415`
- `def prepare_genome_database(self, genome_id: str, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/blast_service.py:448`
- `def check_genome(self, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any] | None = None, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/blast_service.py:656`

```python
def get_blast_service() -> BlastService
```

- 来源：`primer3/web/services/blast_service.py:871`

### `primer3/web/services/bowtie_service.py`

_Bowtie 1 primer mismatch scoring and amplicon validation._

#### class `BowtieService`

- 来源：`primer3/web/services/bowtie_service.py:217`
- 说明：Resolve Bowtie 1 and score primer pairs against indexed references.
- `def availability(self) -> dict[str, Any]` — 来源 `primer3/web/services/bowtie_service.py:314`
- `def index_status(self, genome_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/bowtie_service.py:337`
- `def prepare_genome_index(self, genome_id: str, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/bowtie_service.py:366`
- `def score_window(self, genome_id: str, seqid: str, start: int, end: int, pairs: list[dict[str, Any]], params: dict[str, Any] | None = None, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/bowtie_service.py:896`
- `def check_genome(self, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any] | None = None, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/bowtie_service.py:973`

```python
def get_bowtie_service() -> BowtieService
```

- 来源：`primer3/web/services/bowtie_service.py:1052`

### `primer3/web/services/cloning_service.py`

_Virtual restriction digestion for the cloning check._

#### class `DigestUnavailableError` (RuntimeError)

- 来源：`primer3/web/services/cloning_service.py:51`
- 说明：The enzyme library is not installed, or the requested name is unknown.

#### class `ResolvedEnzyme`

- 来源：`primer3/web/services/cloning_service.py:56`
- `def public(self) -> dict[str, Any]` — 来源 `primer3/web/services/cloning_service.py:69`

```python
def resolve_enzyme(name: str) -> ResolvedEnzyme
```

- 来源：`primer3/web/services/cloning_service.py:161`
- 说明：Look an enzyme up by name; an unknown name is an error, not a no-op.
- 可能抛出：`DigestUnavailableError`

```python
def plan_fragments(top_cuts: Sequence[int], topology: str, length: int) -> dict[str, Any]
```

- 来源：`primer3/web/services/cloning_service.py:180`
- 说明：Fragment plan for a set of top-strand cut boundaries.
- 可能抛出：`ValueError`

#### class `CloningService`

- 来源：`primer3/web/services/cloning_service.py:309`
- 说明：Digest a pasted sequence or one stored template with an enzyme set.
- `def catalog(self) -> dict[str, Any]` — 来源 `primer3/web/services/cloning_service.py:366`
- `def digest(self, payload: dict[str, Any]) -> dict[str, Any]` — 来源 `primer3/web/services/cloning_service.py:380`

### `primer3/web/services/design_service.py`

_Primer design business logic._

```python
def reset_thermo_report_cache() -> None
```

- 来源：`primer3/web/services/design_service.py:98`
- 说明：Public hook used by tests and long-running processes.

```python
def clean_sequence(sequence: str) -> str
```

- 来源：`primer3/web/services/design_service.py:122`
- 说明：Normalize FASTA/plain DNA input into uppercase sequence without whitespace or headers.

```python
def first_fasta_record(sequence: str) -> tuple[str, str | None, str | None]
```

- 来源：`primer3/web/services/design_service.py:132`
- 说明：Return first FASTA sequence plus stable id and full header name.

```python
def clean_sequence_strict(sequence: str) -> tuple[str, list[str]]
```

- 来源：`primer3/web/services/design_service.py:148`
- 说明：Return Primer3-safe sequence plus sorted list of removed invalid characters.

#### class `DesignService`

- 来源：`primer3/web/services/design_service.py:1576`
- 说明：Primer3 design service - orchestrates primer design with preset merging, auto-optimization, and thermodynamic analysis.
- `def design(self, request_data: dict[str, Any]) -> dict[str, Any]` — 来源 `primer3/web/services/design_service.py:1665`

```python
def get_design_service() -> DesignService
```

- 来源：`primer3/web/services/design_service.py:2128`

### `primer3/web/services/design_specificity_workflow.py`

_Automatic whole-genome specificity workflow for completed primer designs._

```python
def queue_automatic_blast(*, executor: Any, design_job_id: str, genome_id: str | None, pairs: list[dict[str, Any]], max_mismatches: int = 0, prefilter_metadata: dict[str, Any] | None = None) -> dict[str, Any]
```

- 来源：`primer3/web/services/design_specificity_workflow.py:37`
- 说明：Queue genome-wide BLAST for a successful design when a genome is selected.

```python
def queue_automatic_bowtie(*, executor: Any, design_job_id: str, genome_id: str | None, pairs: list[dict[str, Any]], max_mismatches: int = 2, prefilter_metadata: dict[str, Any] | None = None) -> dict[str, Any]
```

- 来源：`primer3/web/services/design_specificity_workflow.py:116`
- 说明：Queue Bowtie 1 whole-genome specificity when local scoring was skipped.

```python
def queue_automatic_specificity(*, executor: Any, design_job_id: str, genome_id: str | None, pairs: list[dict[str, Any]], max_bowtie_mismatches: int = 2, max_blast_mismatches: int = 0, prefilter_metadata: dict[str, Any] | None = None) -> dict[str, Any]
```

- 来源：`primer3/web/services/design_specificity_workflow.py:317`
- 说明：Queue Bowtie and BLAST together for silent whole-genome verification.

### `primer3/web/services/export_service.py`

_Export service - CSV/TSV/XLSX/Boulder-IO serialization._

#### class `ExportService`

- 来源：`primer3/web/services/export_service.py:64`
- 说明：Serializes primer design results to various export formats.
- `def pairs_to_dataframe(self, pairs: list[dict[str, Any]], row_id: str | None = None, name: str | None = None, template_sequence: str | None = None) -> pd.DataFrame` — 来源 `primer3/web/services/export_service.py:67`
- `def primers_to_dataframe(self, result: dict[str, Any]) -> pd.DataFrame` — 来源 `primer3/web/services/export_service.py:163`
- `def design_result_to_dataframe(self, result: dict[str, Any]) -> pd.DataFrame` — 来源 `primer3/web/services/export_service.py:185`
- `def batch_result_to_dataframe(self, batch_result: dict[str, Any]) -> pd.DataFrame` — 来源 `primer3/web/services/export_service.py:194`
- `def to_csv(self, df: pd.DataFrame) -> bytes` — 来源 `primer3/web/services/export_service.py:230`
- `def to_tsv(self, df: pd.DataFrame) -> bytes` — 来源 `primer3/web/services/export_service.py:233`
- `def to_xlsx(self, df: pd.DataFrame) -> bytes` — 来源 `primer3/web/services/export_service.py:236`
- `def to_boulder_io(self, pairs: list[dict[str, Any]], seq_args: dict[str, Any] | None = None, global_args: dict[str, Any] | None = None) -> bytes` — 来源 `primer3/web/services/export_service.py:282`
- `def export(self, data: dict[str, Any] | list[dict[str, Any]] | pd.DataFrame, fmt: str = 'csv', filename: str = 'primer3-results') -> tuple[bytes, str, str]` — 来源 `primer3/web/services/export_service.py:315`

```python
def get_export_service() -> ExportService
```

- 来源：`primer3/web/services/export_service.py:377`

### `primer3/web/services/genome_service.py`

_Genome / CDS / promoter workflow service._

#### class `GenomeService`

- 来源：`primer3/web/services/genome_service.py:557`
- 说明：Handles genome upload, indexing, CDS scanning, and promoter primer design.
- `def save_direct_upload(self, data: bytes, filename: str, content_type: str | None = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:638`
- `def save_direct_stream(self, stream: BinaryIO, filename: str, content_type: str | None = None, format_hint: str | None = 'fasta') -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:642`
- `def save_sequence_as_genome(self, name: str, sequence: str, content_type: str = 'text/plain') -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:652`
- `def store_fasta(self, name: str, fasta: str) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:688`
- `def write_upload_chunk(self, upload_id: str, chunk_index: int, data: bytes, expected_sha256: str | None = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:733`
- `def write_upload_chunk_file(self, upload_id: str, chunk_index: int, staged_path: Path, expected_sha256: str | None = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:736`
- `def init_upload(self, filename: str, file_size: int) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:742`
- `def complete_upload(self, upload_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:746`
- `def install_builtin_resource(self, resource_id: str, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:750`
- `def index_genome(self, file_hash: str, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:833`
- `def index_uploaded_genome(self, file_hash: str, filename: str = '', stored_path: str = '', job = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:915`
- `def get_genome_info(self, genome_id: str, *, copy: bool = True) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:1014`
- `def list_genomes_summary_page(self, *, limit: int | None = None, offset: int = 0, query: str | None = None, source: str | None = None) -> tuple[list[dict[str, Any]], int]` — 来源 `primer3/web/services/genome_service.py:1433`
- `def list_genomes_page(self, *, limit: int | None = None, offset: int = 0, query: str | None = None, source: str | None = None) -> tuple[list[dict[str, Any]], int]` — 来源 `primer3/web/services/genome_service.py:1514`
- `def list_genomes(self) -> list[dict[str, Any]]` — 来源 `primer3/web/services/genome_service.py:1534`
- `def get_feature_types(self, genome_id: str, seqid: str | None = None, annotation_track: str | None = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:1674`
- `def rename_genome(self, genome_id: str, name: str) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:1957`
- `def delete_genome(self, genome_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:1967`
- `def validate_fai(cls, data: bytes) -> int` — 来源 `primer3/web/services/genome_service.py:2013`
- `def validate_fai_stream(cls, stream: BinaryIO) -> int` — 来源 `primer3/web/services/genome_service.py:2023`
- `def add_fai(self, genome_id: str, data: bytes, filename: str) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2043`
- `def add_fai_stream(self, genome_id: str, stream: BinaryIO, filename: str) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2047`
- `def add_annotation(self, genome_id: str, data: bytes, filename: str, fmt: str = 'auto', role: str = 'reference')` — 来源 `primer3/web/services/genome_service.py:2096`
- `def add_annotation_stream(self, genome_id: str, stream: BinaryIO, filename: str, fmt: str = 'auto', role: str = 'reference') -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2109`
- `def get_features(self, genome_id: str, feature_type: str | None = None, seqid: str | None = None, search: str | None = None, min_length: int | None = None, max_length: int | None = None, offset: int = 0, limit: int = 50, page: int | None = None, page_size: int | None = None, strand: str | None = None, region_start: int | None = None, region_end: int | None = None, include_ancestors: bool = False, annotation_track: str | None = None, **_) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2414`
- `def design_promoter_primers(self, genome_id: str, feature_id: str | None = None, seqid: str | None = None, cds_start: int | None = None, cds_end: int | None = None, strand: str = '+', upstream: int = 2000, downstream: int = 200, design_params: dict[str, Any] | None = None, job = None, **_) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2531`
- `def extract_gene_cds(self, genome_id: str, gene_id: str, transcript_id: str | None = None, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2658`
- `def read_sequence_region(self, genome_id: str, seqid: str, start: int, end: int) -> str` — 来源 `primer3/web/services/genome_service.py:2724`
- `def extract_coordinate_region(self, genome_id: str, seqid: str, position: int, upstream: int = 500, downstream: int = 500) -> dict[str, Any]` — 来源 `primer3/web/services/genome_service.py:2733`

```python
def get_genome_service() -> GenomeService
```

- 来源：`primer3/web/services/genome_service.py:2770`

### `primer3/web/services/job_service.py`

_Job management service with SSE event stream support._

#### class `JobService`

- 来源：`primer3/web/services/job_service.py:12`
- 说明：Manages job lifecycle and provides SSE streaming of job updates.
- `def get_job(self, job_id: str) -> dict[str, Any] | None` — 来源 `primer3/web/services/job_service.py:18`
- `def require_job(self, job_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/job_service.py:21`
- `def list_jobs(self, job_type: str | None = None, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]` — 来源 `primer3/web/services/job_service.py:28`
- `def cancel_job(self, job_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/job_service.py:36`
- `def submit_job(self, job_type: str, func, *, metadata: dict[str, Any] | None = None, **kwargs) -> dict[str, Any]` — 来源 `primer3/web/services/job_service.py:44`

```python
def get_job_service() -> JobService
```

- 来源：`primer3/web/services/job_service.py:58`

### `primer3/web/services/local_data_service.py`

_Safe discovery of local reference and template files._

```python
def catalog_local_data(directory: str | None = None) -> dict
```

- 来源：`primer3/web/services/local_data_service.py:49`

### `primer3/web/services/methylation_service.py`

_Experimental MethPrimer-inspired bisulfite primer design service._

```python
def reverse_complement(sequence: str) -> str
```

- 来源：`primer3/web/services/methylation_service.py:35`

```python
def bisulfite_convert(sequence: str, methylated: bool) -> str
```

- 来源：`primer3/web/services/methylation_service.py:40`
- 说明：Convert unmethylated C to T, preserving CpG C only in M mode.

```python
def predict_cpg_islands(sequence: str, window_size: int = 200, shift: int = 1, min_gc: float = 50.0, min_obs_exp: float = 0.6) -> list[dict[str, Any]]
```

- 来源：`primer3/web/services/methylation_service.py:110`
- 说明：Predict CpG islands using the paper's sliding-window defaults.

#### class `MethylationDesignService`

- 来源：`primer3/web/services/methylation_service.py:365`
- `def design(self, request_data: dict[str, Any]) -> dict[str, Any]` — 来源 `primer3/web/services/methylation_service.py:366`

```python
def get_methylation_design_service() -> MethylationDesignService
```

- 来源：`primer3/web/services/methylation_service.py:509`

### `primer3/web/services/outward_design_service.py`

_Outward amplification on a circular template (deletion PCR / linearisation)._

#### class `OutwardDesignError` (RuntimeError)

- 来源：`primer3/web/services/outward_design_service.py:61`
- 说明：Primer3 could not produce a pair within the declared windows.

#### class `OutwardDesignService`

- 来源：`primer3/web/services/outward_design_service.py:96`
- `def design(self, request: OutwardDesignRequest, job = None) -> OutwardDesignResponse` — 来源 `primer3/web/services/outward_design_service.py:182`

### `primer3/web/services/preset_service.py`

_Preset management service - delegates to PresetRepository._

#### class `PresetService`

- 来源：`primer3/web/services/preset_service.py:12`
- 说明：Business logic for preset CRUD operations.
- `def list_presets(self) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:18`
- `def get_preset(self, preset_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:27`
- `def create_preset(self, data: dict[str, Any]) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:30`
- `def update_preset(self, preset_id: str, data: dict[str, Any]) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:33`
- `def delete_preset(self, preset_id: str) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:36`
- `def import_presets(self, json_str: str) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:40`
- `def export_presets(self) -> str` — 来源 `primer3/web/services/preset_service.py:43`
- `def reset_defaults(self) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:46`
- `def get_preset_global_args(self, preset_id: str | None) -> dict[str, Any]` — 来源 `primer3/web/services/preset_service.py:50`

```python
def get_preset_service() -> PresetService
```

- 来源：`primer3/web/services/preset_service.py:58`

### `primer3/web/services/quality_service.py`

_Evidence-based primer-pair quality and qPCR validation checks._

#### class `QualityService`

- 来源：`primer3/web/services/quality_service.py:340`
- 说明：Detailed, auditable primer-pair and optional qPCR quality analysis.
- `def analyze_pair_quality(self, left_seq: str, right_seq: str, left_tm: float | None = None, right_tm: float | None = None, left_gc: float | None = None, right_gc: float | None = None, mismatch_rate: float = 0.0, product_size: float | None = None, product_sequence: str | None = None, assay_type: str = 'qpcr', efficiency_percent: float | None = None, standard_curve_r2: float | None = None, ntc_clean: bool | None = None, melt_curve_single_peak: bool | None = None, no_rt_control: bool | None = None, **thermo_params) -> dict[str, Any]` — 来源 `primer3/web/services/quality_service.py:346`

```python
def get_quality_service() -> QualityService
```

- 来源：`primer3/web/services/quality_service.py:583`

### `primer3/web/services/sequence_service.py`

_Sequence operations service._

```python
def clean_sequence(sequence: str) -> str
```

- 来源：`primer3/web/services/sequence_service.py:22`
- 说明：Normalize FASTA/plain DNA input to uppercase, no whitespace, no FASTA headers.

```python
def reverse_complement(sequence: str) -> str
```

- 来源：`primer3/web/services/sequence_service.py:32`
- 说明：Return reverse complement of a DNA/IUPAC sequence.

```python
def subsequence(sequence: str, start: int, end: int) -> str
```

- 来源：`primer3/web/services/sequence_service.py:38`
- 说明：Return a 0-based half-open subsequence from cleaned sequence.
- 可能抛出：`ValidationError`

```python
def analyze_sequence(seq: str, window_size: int = 60) -> dict[str, Any]
```

- 来源：`primer3/web/services/sequence_service.py:57`
- 说明：Compute sequence metrics.

```python
def parse_uploaded_file(data: bytes, filename: str) -> list[dict[str, str]]
```

- 来源：`primer3/web/services/sequence_service.py:100`
- 说明：Parse uploaded file bytes as FASTA/FASTQ/plain sequence.
- 可能抛出：`ValidationError`

```python
def clean_strict(sequence: str) -> tuple[str, int]
```

- 来源：`primer3/web/services/sequence_service.py:174`
- 说明：Filter sequence to strict bases (ACGTN only, uppercase), removing all others.

#### class `SequenceService`

- 来源：`primer3/web/services/sequence_service.py:190`
- 说明：Provides sequence analysis and manipulation operations.
- `def clean_sequence(self, seq: str) -> str` — 来源 `primer3/web/services/sequence_service.py:193`
- `def clean_strict(self, seq: str) -> tuple[str, int]` — 来源 `primer3/web/services/sequence_service.py:196`
- `def reverse_complement(self, seq: str) -> str` — 来源 `primer3/web/services/sequence_service.py:199`
- `def subsequence(self, seq: str, start: int, end: int) -> str` — 来源 `primer3/web/services/sequence_service.py:202`
- `def analyze(self, seq: str, window_size: int = 60) -> dict[str, Any]` — 来源 `primer3/web/services/sequence_service.py:205`
- `def parse_file(self, data: bytes, filename: str) -> list[dict[str, str]]` — 来源 `primer3/web/services/sequence_service.py:208`
- `def parse_uploaded_file(self, data: bytes, filename: str) -> list[dict[str, str]]` — 来源 `primer3/web/services/sequence_service.py:211`

```python
def get_sequence_service() -> SequenceService
```

- 来源：`primer3/web/services/sequence_service.py:219`

### `primer3/web/services/specificity_service.py`

_Primer specificity checking service._

#### class `SpecificityService`

- 来源：`primer3/web/services/specificity_service.py:131`
- 说明：Checks primer specificity against templates and genomes.
- `def check_local_single(self, primer_seq: str, template_seq: str, max_mismatches: int = 0) -> dict[str, Any]` — 来源 `primer3/web/services/specificity_service.py:141`
- `def local_check(self, template_sequence: str, pairs: list[dict[str, Any]], max_mismatches: int = 0) -> dict[str, Any]` — 来源 `primer3/web/services/specificity_service.py:214`
- `def check_local(self, template_sequence: str, pairs: list[dict[str, Any]], max_mismatches: int = 0) -> dict[str, Any]` — 来源 `primer3/web/services/specificity_service.py:330`
- `def genome_check(self, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any] | None = None, job = None) -> dict[str, Any]` — 来源 `primer3/web/services/specificity_service.py:338`

```python
def get_specificity_service() -> SpecificityService
```

- 来源：`primer3/web/services/specificity_service.py:594`

### `primer3/web/services/synthesis_service.py`

_Codon and synthesis optimisation: protein to DNA, or a CDS rewritten._

#### class `SynthesisEngineUnavailableError` (RuntimeError)

- 来源：`primer3/web/services/synthesis_service.py:100`
- 说明：The solver is not installed, or the pinned codon table is missing.

```python
def codon_table_snapshot() -> tuple[dict[str, dict[str, float]], str, str]
```

- 来源：`primer3/web/services/synthesis_service.py:135`
- 说明：Return the locked table, its id and its hash.
- 可能抛出：`SynthesisEngineUnavailableError`

```python
def translate(dna: str) -> str
```

- 来源：`primer3/web/services/synthesis_service.py:162`
- 说明：Translate with the standard code, refusing anything ambiguous.
- 可能抛出：`SynthesisEngineUnavailableError`, `ValueError`

#### class `SynthesisService`

- 来源：`primer3/web/services/synthesis_service.py:256`
- 说明：Optimise a protein or CDS and re-check the result independently.
- `def optimize(self, request: SynthesisRequest, job = None, timeout_seconds: float | None = None) -> SynthesisReport` — 来源 `primer3/web/services/synthesis_service.py:348`
- `def save_derived_template(self, *, job: dict[str, Any], name: str) -> dict[str, Any]` — 来源 `primer3/web/services/synthesis_service.py:470`

### `primer3/web/services/thermo_service.py`

_Thermodynamic analysis service using Primer3 nearest-neighbor calculations._

#### class `ThermoService`

- 来源：`primer3/web/services/thermo_service.py:328`
- 说明：Accurate Primer3 nearest-neighbor analysis for primers and pairs.
- `def analyze_single(self, sequence: str, **params) -> dict[str, Any]` — 来源 `primer3/web/services/thermo_service.py:355`
- `def analyze_pair(self, left_seq: str, right_seq: str, product_sequence: str | None = None, **params) -> dict[str, Any]` — 来源 `primer3/web/services/thermo_service.py:442`
- `def clear_cache(self)` — 来源 `primer3/web/services/thermo_service.py:646`
- `def cache_stats(self) -> dict[str, int]` — 来源 `primer3/web/services/thermo_service.py:652`

```python
def get_thermo_service() -> ThermoService
```

- 来源：`primer3/web/services/thermo_service.py:664`

## 请求 / 响应模型（Pydantic）

字段的默认值与校验约束直接取自 `Field(...)`；`—` 表示无显式默认（必填或继承）。

### `primer3/web/schemas/cloning.py`

#### `DigestRequest` — 来源 `primer3/web/schemas/cloning.py:25`

Digest a pasted sequence or one stored template with an enzyme set.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str | None` | `None` | `max_length=MAX_DIGEST_SEQUENCE_LENGTH` |
| `template_id` | `str | None` | `None` | `max_length=128` |
| `seqid` | `str | None` | `None` | `max_length=200` |
| `topology` | `Literal['linear', 'circular']` | `'linear'` | `—` |
| `enzymes` | `list[str]` | `—` | `min_length=1, max_length=MAX_DIGEST_ENZYMES` |

#### `EnzymeCatalogEntry` — 来源 `primer3/web/schemas/cloning.py:77`

One enzyme as the catalogue reports it.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `name` | `str` | `—` | `—` |
| `site` | `str` | `—` | `—` |
| `elucidate` | `str` | `—` | `—` |
| `overhang` | `int` | `—` | `—` |
| `overhang_sequence` | `str` | `—` | `—` |
| `site_length` | `int` | `—` | `—` |
| `cuts_outside_site` | `bool` | `—` | `—` |
| `cuts_both_strands_separately` | `bool` | `—` | `—` |
| `capability` | `Literal['supported', 'unverified_type_ijs', 'unavailable_uncharacterised']` | `—` | `—` |
| `note` | `str` | `—` | `—` |

#### `OutwardDesignRequest` — 来源 `primer3/web/schemas/cloning.py:106`

Design an outward-facing pair on one circular template.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str | None` | `None` | `max_length=MAX_OUTWARD_SEQUENCE_LENGTH` |
| `template_id` | `str | None` | `None` | `max_length=128` |
| `seqid` | `str | None` | `None` | `max_length=200` |
| `operation` | `Literal['delete', 'linearize']` | `—` | `—` |
| `start` | `int` | `—` | `ge=0` |
| `end` | `int | None` | `None` | `ge=0` |
| `forward_window` | `int` | `60` | `ge=MIN_BINDING_WINDOW, le=MAX_BINDING_WINDOW` |
| `reverse_window` | `int` | `60` | `ge=MIN_BINDING_WINDOW, le=MAX_BINDING_WINDOW` |
| `forward_tail` | `str` | `''` | `max_length=MAX_TAIL_LENGTH` |
| `reverse_tail` | `str` | `''` | `max_length=MAX_TAIL_LENGTH` |
| `num_return` | `int` | `3` | `ge=1, le=10` |
| `product_size_range` | `str` | `''` | `max_length=64` |
| `extra_args` | `dict[str, str]` | `factory(dict)` | `—` |

#### `OriginalSegment` — 来源 `primer3/web/schemas/cloning.py:176`

One half-open interval of the original circular molecule.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `start` | `int` | `—` | `—` |
| `end` | `int` | `—` | `—` |
| `length` | `int` | `—` | `—` |

#### `OutwardPrimer` — 来源 `primer3/web/schemas/cloning.py:184`

One oligo, reported both on the backbone and on the original circle.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `strand` | `Literal['forward', 'reverse']` | `—` | `—` |
| `backbone_start` | `int` | `—` | `—` |
| `backbone_end` | `int` | `—` | `—` |
| `original_segments` | `list[OriginalSegment]` | `—` | `—` |
| `annealing_seq` | `str` | `—` | `—` |
| `oligo` | `str` | `—` | `—` |
| `tail` | `str` | `''` | `—` |
| `gc_percent` | `float` | `0.0` | `—` |
| `tm` | `float` | `0.0` | `—` |

#### `OutwardPair` — 来源 `primer3/web/schemas/cloning.py:200`

One outward-facing pair and the stretch it actually amplifies.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `pair_id` | `int` | `—` | `—` |
| `forward` | `OutwardPrimer` | `—` | `—` |
| `reverse` | `OutwardPrimer` | `—` | `—` |
| `amplicon_segments` | `list[OriginalSegment]` | `—` | `—` |
| `amplicon_length` | `int` | `—` | `—` |
| `retained_length` | `int` | `—` | `—` |
| `covers_whole_backbone` | `bool` | `—` | `—` |

#### `OutwardTransformation` — 来源 `primer3/web/schemas/cloning.py:214`

What the circle was turned into before Primer3 saw it.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `operation` | `Literal['delete', 'linearize']` | `—` | `—` |
| `rotation_origin` | `int` | `—` | `—` |
| `sequence_length` | `int` | `—` | `—` |
| `deleted_length` | `int` | `—` | `—` |
| `retained_length` | `int` | `—` | `—` |
| `deleted_start` | `int` | `—` | `—` |
| `deleted_end` | `int` | `—` | `—` |

#### `OutwardDesignResponse` — 来源 `primer3/web/schemas/cloning.py:226`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `Literal['completed']` | `'completed'` | `—` |
| `coordinate_system` | `Literal['0-based-half-open']` | `DIGEST_COORDINATE_SYSTEM` | `—` |
| `topology` | `Literal['circular']` | `'circular'` | `—` |
| `source` | `dict` | `—` | `—` |
| `transformation` | `OutwardTransformation` | `—` | `—` |
| `pairs` | `list[OutwardPair]` | `—` | `—` |
| `rejected_candidates` | `list[dict]` | `factory(list)` | `—` |
| `position_constraint_enforced` | `bool` | `False` | `—` |
| `position_constraint_note` | `str` | `''` | `—` |
| `amplicon_covers_backbone` | `bool` | `—` | `—` |
| `product_size_range` | `str` | `''` | `—` |
| `warnings` | `list[str]` | `factory(list)` | `—` |

### `primer3/web/schemas/common.py`

#### `StatusResponse` — 来源 `primer3/web/schemas/common.py:15`

Generic status response.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `str` | `'ok'` | `—` |
| `message` | `str | None` | `None` | `—` |

#### `DataResponse` — 来源 `primer3/web/schemas/common.py:21`

Response wrapping data payload.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `data` | `T` | `—` | `—` |

#### `ErrorDetail` — 来源 `primer3/web/schemas/common.py:26`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `code` | `str` | `—` | `—` |
| `message` | `str` | `—` | `—` |
| `details` | `dict[str, Any]` | `factory(dict)` | `—` |
| `request_id` | `str | None` | `None` | `—` |

#### `ErrorResponse` — 来源 `primer3/web/schemas/common.py:33`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `str` | `'error'` | `—` |
| `error` | `ErrorDetail` | `—` | `—` |

#### `PaginatedParams` — 来源 `primer3/web/schemas/common.py:38`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `offset` | `int` | `0` | `ge=0` |
| `limit` | `int` | `50` | `ge=1, le=500` |

#### `PaginatedResponse` — 来源 `primer3/web/schemas/common.py:43`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `items` | `list[T]` | `—` | `—` |
| `total` | `int` | `—` | `—` |
| `offset` | `int` | `—` | `—` |
| `limit` | `int` | `—` | `—` |
| `has_more` | `bool` | `—` | `—` |

### `primer3/web/schemas/design.py`

#### `SequenceRegion` — 来源 `primer3/web/schemas/design.py:14`

A region within a sequence (start, length).

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `start` | `int` | `—` | `ge=0` |
| `length` | `int` | `—` | `ge=0` |

#### `PrimerDesignRequest` — 来源 `primer3/web/schemas/design.py:38`

Request body for POST /api/v1/design.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str` | `—` | `min_length=10, max_length=MAX_DESIGN_SEQUENCE_LENGTH` |
| `sequence_id` | `str | None` | `None` | `—` |
| `sequence_name` | `str | None` | `None` | `—` |
| `genome_id` | `str | None` | `None` | `—` |
| `coordinate_seqid` | `str | None` | `None` | `—` |
| `coordinate_offset` | `int` | `0` | `ge=0` |
| `coordinate_position` | `int | None` | `None` | `ge=1` |
| `coordinate_start` | `int | None` | `None` | `ge=1` |
| `coordinate_end` | `int | None` | `None` | `ge=1` |
| `context_window_start` | `int | None` | `None` | `ge=0` |
| `context_window_end` | `int | None` | `None` | `ge=1` |
| `sequence_quality` | `str | None` | `None` | `—` |
| `preset_id` | `str | None` | `'qpcr'` | `—` |
| `task_mode` | `str` | `'pick_pcr_primers'` | `—` |
| `primer_type` | `str` | `'pair'` | `—` |
| `auto_optimize` | `bool` | `False` | `—` |
| `prefer_terminal_gc` | `bool` | `False` | `—` |
| `explain_results` | `bool` | `False` | `—` |
| `include_raw_result` | `bool` | `False` | `—` |
| `screen_specificity` | `bool` | `False` | `—` |
| `specificity_max_mismatches` | `int` | `2` | `ge=0, le=5` |
| `specificity_prefilter_min_primer3_score` | `float` | `60.0` | `ge=0.0, le=100.0` |
| `specificity_prefilter_min_validation_score` | `float` | `60.0` | `ge=0.0, le=100.0` |
| `specificity_candidate_multiplier` | `int` | `10` | `ge=1, le=20` |
| `specificity_candidate_cap` | `int` | `200` | `ge=1, le=200` |
| `bowtie_enabled` | `bool` | `False` | `—` |
| `bowtie_window_scoring` | `bool` | `False` | `—` |
| `bowtie_max_mismatches` | `int` | `2` | `ge=0, le=3` |
| `bowtie_window_size` | `int` | `10000` | `ge=1000, le=10000` |
| `num_return` | `int` | `3` | `ge=1, le=100` |
| `primer_size_min` | `int` | `18` | `ge=10, le=40` |
| `primer_size_opt` | `int` | `20` | `ge=10, le=40` |
| `primer_size_max` | `int` | `27` | `ge=10, le=50` |
| `primer_tm_min` | `float` | `56.0` | `ge=30, le=80` |
| `primer_tm_opt` | `float` | `60.0` | `ge=30, le=80` |
| `primer_tm_max` | `float` | `64.0` | `ge=30, le=80` |
| `primer_gc_min` | `float` | `30.0` | `ge=0, le=100` |
| `primer_gc_max` | `float` | `70.0` | `ge=0, le=100` |
| `product_size_ranges` | `list[tuple[int, int]]` | `[(80, 400)]` | `—` |
| `included_regions` | `list[SequenceRegion]` | `factory(list)` | `—` |
| `target_regions` | `list[SequenceRegion]` | `factory(list)` | `—` |
| `excluded_regions` | `list[SequenceRegion]` | `factory(list)` | `—` |
| `boundary_protection` | `dict[str, Any] | bool | None` | `None` | `—` |
| `seq_args` | `dict[str, Any]` | `factory(dict)` | `—` |
| `global_args` | `dict[str, Any]` | `factory(dict)` | `—` |
| `strict_bases_only` | `bool` | `True` | `—` |

#### `ThermoResult` — 来源 `primer3/web/schemas/design.py:180`

Thermodynamic analysis result for a single primer.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str` | `—` | `—` |
| `tm` | `float | None` | `None` | `—` |
| `hairpin_dg` | `float | None` | `None` | `—` |
| `hairpin_tm` | `float | None` | `None` | `—` |
| `homodimer_dg` | `float | None` | `None` | `—` |
| `homodimer_tm` | `float | None` | `None` | `—` |
| `hairpin_risk` | `str` | `'pass'` | `—` |
| `homodimer_risk` | `str` | `'pass'` | `—` |

#### `PairThermoResult` — 来源 `primer3/web/schemas/design.py:192`

Thermodynamic analysis for a primer pair.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `heterodimer_dg` | `float | None` | `None` | `—` |
| `heterodimer_tm` | `float | None` | `None` | `—` |
| `heterodimer_risk` | `str` | `'pass'` | `—` |
| `tm_diff` | `float | None` | `None` | `—` |
| `tm_diff_risk` | `str` | `'pass'` | `—` |
| `end_stability_left` | `float | None` | `None` | `—` |
| `end_stability_right` | `float | None` | `None` | `—` |

#### `PrimerPair` — 来源 `primer3/web/schemas/design.py:203`

A single primer pair result.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `pair_id` | `int` | `—` | `—` |
| `left_seq` | `str` | `—` | `—` |
| `right_seq` | `str` | `—` | `—` |
| `left_start` | `int | None` | `None` | `—` |
| `left_length` | `int | None` | `None` | `—` |
| `right_start` | `int | None` | `None` | `—` |
| `right_length` | `int | None` | `None` | `—` |
| `product_size` | `int` | `—` | `—` |
| `left_tm` | `float` | `—` | `—` |
| `right_tm` | `float` | `—` | `—` |
| `left_gc` | `float` | `—` | `—` |
| `right_gc` | `float` | `—` | `—` |
| `pair_penalty` | `float` | `—` | `—` |
| `quality` | `str` | `—` | `—` |
| `internal_seq` | `str` | `''` | `—` |
| `internal_start` | `int | None` | `None` | `—` |
| `internal_length` | `int | None` | `None` | `—` |
| `internal_tm` | `float | None` | `None` | `—` |
| `internal_gc` | `float | None` | `None` | `—` |
| `left_end` | `int | None` | `None` | `—` |
| `right_binding_start` | `int | None` | `None` | `—` |
| `right_end` | `int | None` | `None` | `—` |
| `left_strand` | `str` | `'+'` | `—` |
| `right_strand` | `str` | `'-'` | `—` |
| `genome_seqid` | `str | None` | `None` | `—` |
| `coordinate_system` | `str` | `'template'` | `—` |
| `left_genomic_start` | `int | None` | `None` | `—` |
| `left_genomic_end` | `int | None` | `None` | `—` |
| `right_genomic_start` | `int | None` | `None` | `—` |
| `right_genomic_end` | `int | None` | `None` | `—` |
| `internal_genomic_start` | `int | None` | `None` | `—` |
| `internal_genomic_end` | `int | None` | `None` | `—` |
| `product_sequence` | `str` | `''` | `—` |
| `template_sequence` | `str` | `''` | `—` |
| `template_id` | `str | None` | `None` | `—` |
| `template_name` | `str | None` | `None` | `—` |
| `template_start` | `int | None` | `None` | `—` |
| `template_end` | `int | None` | `None` | `—` |
| `rank` | `int | None` | `None` | `—` |
| `quality_score` | `float` | `0.0` | `—` |
| `primer3_score` | `float` | `0.0` | `—` |
| `validation_score` | `float` | `0.0` | `—` |
| `validation_status` | `str` | `'not_screened'` | `—` |
| `computational_score` | `float` | `0.0` | `—` |
| `verification_score` | `float | None` | `None` | `—` |
| `recommendation_score` | `float | None` | `None` | `—` |
| `recommendation_tier` | `str` | `'pending'` | `—` |
| `recommendation_eligible` | `bool` | `False` | `—` |
| `recommendation_rank` | `int | None` | `None` | `—` |
| `exclusion_reasons` | `list[str]` | `factory(list)` | `—` |
| `validation` | `dict[str, Any]` | `factory(dict)` | `—` |
| `candidate_rank` | `int | None` | `None` | `—` |
| `left_mismatch_count` | `int` | `0` | `—` |
| `right_mismatch_count` | `int` | `0` | `—` |
| `internal_mismatch_count` | `int` | `0` | `—` |
| `mismatch_count` | `int` | `0` | `—` |
| `left_mismatch_rate` | `float` | `0.0` | `—` |
| `right_mismatch_rate` | `float` | `0.0` | `—` |
| `internal_mismatch_rate` | `float` | `0.0` | `—` |
| `mismatch_rate` | `float` | `0.0` | `—` |
| `left_thermo` | `ThermoResult | None` | `None` | `—` |
| `right_thermo` | `ThermoResult | None` | `None` | `—` |
| `pair_thermo` | `PairThermoResult | None` | `None` | `—` |
| `compl_any` | `float` | `0` | `—` |
| `compl_end` | `float` | `0` | `—` |
| `terminal_gc_score` | `int` | `0` | `—` |
| `boundary_passes` | `bool | None` | `None` | `—` |
| `bowtie` | `dict[str, Any] | None` | `None` | `—` |
| `specificity` | `dict[str, Any] | None` | `None` | `—` |

#### `DesignMetrics` — 来源 `primer3/web/schemas/design.py:287`

Metrics about the design run.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence_length` | `int` | `—` | `—` |
| `gc_content` | `float` | `—` | `—` |
| `invalid_characters` | `int` | `0` | `—` |
| `n_count` | `int` | `0` | `—` |
| `engine` | `str` | `'bindings'` | `—` |

#### `PrimerDesignResponse` — 来源 `primer3/web/schemas/design.py:296`

Response from POST /api/v1/design.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `str` | `'ok'` | `—` |
| `pair_count` | `int` | `—` | `—` |
| `pairs` | `list[PrimerPair]` | `—` | `—` |
| `requested_pair_count` | `int` | `0` | `—` |
| `candidate_count` | `int` | `0` | `—` |
| `candidate_multiplier` | `int` | `100` | `—` |
| `screening_candidate_count` | `int` | `0` | `—` |
| `screening_filtered_count` | `int` | `0` | `—` |
| `screening_prefilter` | `dict[str, Any] | None` | `None` | `—` |
| `screening_candidates` | `list[PrimerPair]` | `factory(list)` | `—` |
| `ranking_method` | `str | None` | `None` | `—` |
| `raw` | `dict[str, Any] | None` | `None` | `—` |
| `template_sequence` | `str | None` | `None` | `—` |
| `metrics` | `DesignMetrics` | `—` | `—` |
| `preset_id` | `str | None` | `None` | `—` |
| `optimization` | `dict[str, Any] | None` | `None` | `—` |
| `job_id` | `str | None` | `None` | `—` |
| `task_mode` | `str | None` | `None` | `—` |
| `primer_type` | `str | None` | `None` | `—` |
| `genome_id` | `str | None` | `None` | `—` |
| `genome_name` | `str | None` | `None` | `—` |
| `specificity_job_id` | `str | None` | `None` | `—` |
| `specificity_job_ids` | `list[dict[str, Any]] | None` | `None` | `—` |
| `specificity_status` | `str | None` | `None` | `—` |
| `specificity_engine` | `str | None` | `None` | `—` |
| `specificity_message` | `str | None` | `None` | `—` |
| `specificity_error` | `str | None` | `None` | `—` |
| `specificity_index_status` | `dict[str, str] | None` | `None` | `—` |
| `bowtie_status` | `str | None` | `None` | `—` |
| `bowtie_scope` | `str | None` | `None` | `—` |
| `bowtie_summary` | `dict[str, Any] | None` | `None` | `—` |
| `bowtie_message` | `str | None` | `None` | `—` |
| `bowtie_error` | `str | None` | `None` | `—` |
| `blast_status` | `str | None` | `None` | `—` |
| `blast_scope` | `str | None` | `None` | `—` |
| `blast_message` | `str | None` | `None` | `—` |
| `blast_summary` | `dict[str, Any] | None` | `None` | `—` |
| `blast_error` | `str | None` | `None` | `—` |
| `sequence_id` | `str | None` | `None` | `—` |
| `sequence_name` | `str | None` | `None` | `—` |
| `genome_seqid` | `str | None` | `None` | `—` |
| `coordinate_offset` | `int` | `0` | `—` |
| `coordinate_position` | `int | None` | `None` | `—` |
| `coordinate_start` | `int | None` | `None` | `—` |
| `coordinate_end` | `int | None` | `None` | `—` |
| `boundary_protection` | `dict[str, Any] | None` | `None` | `—` |
| `engine` | `dict[str, Any] | None` | `None` | `—` |
| `message` | `str | None` | `None` | `—` |

#### `NoPrimersResponse` — 来源 `primer3/web/schemas/design.py:348`

Response when no primers are found.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `str` | `'no_primers'` | `—` |
| `message` | `str` | `—` | `—` |
| `suggestions` | `list[str]` | `factory(list)` | `—` |

### `primer3/web/schemas/genome.py`

#### `UploadInitRequest` — 来源 `primer3/web/schemas/genome.py:11`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `filename` | `str` | `—` | `—` |
| `file_size` | `int` | `—` | `ge=0` |
| `file_hash` | `str | None` | `None` | `—` |
| `content_type` | `str | None` | `None` | `—` |
| `file_type` | `str` | `'fasta'` | `—` |

#### `ChunkUploadRequest` — 来源 `primer3/web/schemas/genome.py:19`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `upload_id` | `str` | `—` | `—` |
| `chunk_index` | `int` | `—` | `ge=0` |
| `total_chunks` | `int` | `—` | `ge=1` |

#### `UploadCompleteRequest` — 来源 `primer3/web/schemas/genome.py:25`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `upload_id` | `str` | `—` | `—` |

#### `UploadInfo` — 来源 `primer3/web/schemas/genome.py:29`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `upload_id` | `str` | `—` | `—` |
| `filename` | `str` | `—` | `—` |
| `file_size` | `int` | `—` | `—` |
| `file_type` | `str` | `—` | `—` |
| `status` | `str` | `—` | `—` |
| `uploaded_chunks` | `int` | `0` | `—` |
| `total_chunks` | `int` | `0` | `—` |
| `sha256` | `str | None` | `None` | `—` |

#### `FeatureTypeCount` — 来源 `primer3/web/schemas/genome.py:40`

One annotation type as written in the source file, never normalized.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `type` | `str` | `—` | `—` |
| `count` | `int` | `—` | `—` |

#### `FeatureTypeCatalog` — 来源 `primer3/web/schemas/genome.py:47`

Whole-selection type counts for a genome/seqid/track.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `—` |
| `genome_name` | `str | None` | `None` | `—` |
| `track` | `str` | `—` | `—` |
| `seqid` | `str | None` | `None` | `—` |
| `annotation_revision` | `str | None` | `None` | `—` |
| `types` | `list[FeatureTypeCount]` | `—` | `—` |
| `total` | `int` | `0` | `—` |
| `available` | `bool` | `True` | `—` |
| `rebuild_required` | `bool` | `False` | `—` |
| `note` | `str` | `''` | `—` |

#### `GenomeInfo` — 来源 `primer3/web/schemas/genome.py:69`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `—` |
| `name` | `str` | `—` | `—` |
| `file_size` | `int` | `—` | `—` |
| `sequence_count` | `int` | `0` | `—` |
| `total_length` | `int` | `0` | `—` |
| `gc_percent` | `float` | `0.0` | `—` |
| `indexed` | `bool` | `False` | `—` |
| `has_gff` | `bool` | `False` | `—` |
| `has_bed` | `bool` | `False` | `—` |
| `has_repeat` | `bool` | `False` | `—` |
| `has_fai` | `bool` | `False` | `—` |
| `index_backend` | `str | None` | `None` | `—` |
| `index_format` | `str | None` | `None` | `—` |
| `index_tool` | `str | None` | `None` | `—` |
| `index_tool_version` | `str | None` | `None` | `—` |
| `fai_filename` | `str | None` | `None` | `—` |
| `fai_size` | `int | None` | `None` | `—` |
| `annotation_filename` | `str | None` | `None` | `—` |
| `annotation_filenames` | `dict[str, str]` | `factory(dict)` | `—` |
| `annotation_feature_counts` | `dict[str, int]` | `factory(dict)` | `—` |
| `annotation_formats` | `dict[str, str]` | `factory(dict)` | `—` |
| `annotation_format_inferred` | `dict[str, bool]` | `factory(dict)` | `—` |
| `annotation_warnings` | `dict[str, list[str]]` | `factory(dict)` | `—` |
| `features_count` | `int` | `0` | `—` |
| `specificity_indexes` | `dict[str, dict[str, Any]]` | `factory(dict)` | `—` |

#### `GenomeRenameRequest` — 来源 `primer3/web/schemas/genome.py:101`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `name` | `str` | `—` | `min_length=1, max_length=200` |

#### `GeneCdsRequest` — 来源 `primer3/web/schemas/genome.py:105`

精确匹配注释 ID；默认选最长 CDS，不猜测基因别名。

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `gene_id` | `str` | `—` | `min_length=1, max_length=256, pattern='^\\S+$'` |
| `transcript_id` | `str | None` | `None` | `min_length=1, max_length=256, pattern='^\\S+$'` |

#### `GeneCdsJobResponse` — 来源 `primer3/web/schemas/genome.py:113`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `—` |
| `job_id` | `str` | `—` | `—` |
| `status` | `str` | `—` | `—` |

#### `SequenceTemplateCreateRequest` — 来源 `primer3/web/schemas/genome.py:119`

Paste a template sequence and save it as a reusable genome/template.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `name` | `str` | `—` | `min_length=1, max_length=200` |
| `sequence` | `str` | `—` | `min_length=1, max_length=MAX_REQUEST_SEQUENCE_LENGTH` |

#### `FastaSequence` — 来源 `primer3/web/schemas/genome.py:130`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `seqid` | `str` | `—` | `—` |
| `description` | `str` | `''` | `—` |
| `length` | `int` | `—` | `—` |
| `offset` | `int` | `—` | `—` |

#### `CdsFeature` — 来源 `primer3/web/schemas/genome.py:137`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `feature_id` | `str` | `—` | `—` |
| `seqid` | `str` | `—` | `—` |
| `start` | `int` | `—` | `—` |
| `end` | `int` | `—` | `—` |
| `strand` | `str` | `—` | `—` |
| `frame` | `int` | `0` | `—` |
| `length_nt` | `int` | `0` | `—` |
| `length_aa` | `int` | `0` | `—` |
| `protein_seq` | `str | None` | `None` | `—` |
| `source` | `str` | `'orf'` | `—` |
| `attributes` | `dict[str, str]` | `factory(dict)` | `—` |

#### `PromoterDesignRequest` — 来源 `primer3/web/schemas/genome.py:151`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `—` |
| `feature_id` | `str | None` | `None` | `—` |
| `seqid` | `str | None` | `None` | `—` |
| `cds_start` | `int | None` | `None` | `—` |
| `cds_end` | `int | None` | `None` | `—` |
| `strand` | `str` | `'+'` | `—` |
| `upstream` | `int` | `2000` | `ge=0, le=50000` |
| `downstream` | `int` | `200` | `ge=0, le=5000` |
| `design_params` | `dict[str, Any]` | `factory(dict)` | `—` |

#### `PromoterRegionResult` — 来源 `primer3/web/schemas/genome.py:163`

``promoter_region`` block of a promoter-design result.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `seqid` | `str` | `—` | `—` |
| `start` | `int` | `—` | `—` |
| `end` | `int` | `—` | `—` |
| `strand` | `str` | `—` | `—` |
| `length` | `int` | `—` | `—` |
| `upstream` | `int | None` | `None` | `—` |
| `downstream` | `int | None` | `None` | `—` |
| `actual_upstream` | `int | None` | `None` | `—` |
| `actual_downstream` | `int | None` | `None` | `—` |
| `truncated` | `bool` | `False` | `—` |
| `sequence` | `str` | `''` | `—` |
| `gc_percent` | `float | None` | `None` | `—` |
| `coordinate_system` | `str | None` | `None` | `—` |
| `interval_semantics` | `str | None` | `None` | `—` |

#### `PromoterCdsResult` — 来源 `primer3/web/schemas/genome.py:187`

``cds`` block of a promoter-design result; chromosome 1-based inclusive.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `start` | `int | None` | `None` | `—` |
| `end` | `int | None` | `None` | `—` |
| `strand` | `str | None` | `None` | `—` |
| `feature_id` | `str | None` | `None` | `—` |
| `transcript_id` | `str | None` | `None` | `—` |
| `coordinate_system` | `str | None` | `None` | `—` |
| `interval_semantics` | `str | None` | `None` | `—` |

#### `PromoterDesignResult` — 来源 `primer3/web/schemas/genome.py:200`

Result payload of a ``promoter_design`` job (read via ``GET /jobs/{id}``).

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str | None` | `None` | `—` |
| `coordinate_system` | `str | None` | `None` | `—` |
| `coordinate_system_detail` | `dict[str, str]` | `factory(dict)` | `—` |
| `promoter_region` | `PromoterRegionResult | None` | `None` | `—` |
| `pair_count` | `int` | `0` | `—` |
| `pairs` | `list[dict[str, Any]]` | `factory(list)` | `—` |
| `cds` | `PromoterCdsResult | None` | `None` | `—` |
| `warnings` | `list[str]` | `factory(list)` | `—` |
| `raw` | `Any` | `None` | `—` |

#### `GenomeFeatureQuery` — 来源 `primer3/web/schemas/genome.py:221`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `—` |
| `feature_type` | `str | None` | `None` | `—` |
| `annotation_track` | `Literal['reference', 'repeat', 'te'] | None` | `None` | `—` |
| `seqid` | `str | None` | `None` | `—` |
| `search` | `str | None` | `None` | `—` |
| `min_length` | `int | None` | `None` | `—` |
| `max_length` | `int | None` | `None` | `—` |
| `page` | `int` | `1` | `—` |
| `page_size` | `int` | `50` | `—` |

#### `LocalSpecificityRequest` — 来源 `primer3/web/schemas/genome.py:233`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `primer_seq` | `str` | `—` | `—` |
| `template_seq` | `str` | `—` | `—` |
| `max_mismatches` | `int` | `0` | `ge=0, le=5` |

### `primer3/web/schemas/jobs.py`

#### `JobStatus` — 来源 `primer3/web/schemas/jobs.py:11`

#### `JobType` — 来源 `primer3/web/schemas/jobs.py:21`

#### `JobProgress` — 来源 `primer3/web/schemas/jobs.py:35`

Job progress information.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `percent` | `float` | `0` | `ge=0, le=100` |
| `message` | `str` | `''` | `—` |
| `stage` | `str` | `''` | `—` |
| `items_processed` | `int` | `0` | `—` |
| `items_total` | `int` | `0` | `—` |

#### `JobInfo` — 来源 `primer3/web/schemas/jobs.py:44`

Job metadata.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `job_id` | `str` | `—` | `—` |
| `job_type` | `JobType` | `—` | `—` |
| `status` | `JobStatus` | `JobStatus.PENDING` | `—` |
| `progress` | `JobProgress` | `factory(JobProgress)` | `—` |
| `created_at` | `datetime` | `—` | `—` |
| `started_at` | `datetime | None` | `None` | `—` |
| `completed_at` | `datetime | None` | `None` | `—` |
| `result` | `Any` | `None` | `—` |
| `error` | `str | None` | `None` | `—` |
| `error_code` | `str | None` | `None` | `—` |
| `metadata` | `dict[str, Any]` | `factory(dict)` | `—` |
| `resource_class` | `str` | `'cpu'` | `—` |
| `queue_position` | `int | None` | `None` | `—` |

#### `JobHistorySummary` — 来源 `primer3/web/schemas/jobs.py:64`

Bounded projection returned by the default history-list endpoint.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `job_id` | `str` | `—` | `—` |
| `job_type` | `str` | `—` | `—` |
| `label` | `str` | `—` | `—` |
| `status` | `JobStatus` | `—` | `—` |
| `progress` | `JobProgress` | `factory(JobProgress)` | `—` |
| `created_at` | `datetime` | `—` | `—` |
| `started_at` | `datetime | None` | `None` | `—` |
| `completed_at` | `datetime | None` | `None` | `—` |
| `summary` | `dict[str, Any]` | `factory(dict)` | `—` |
| `has_result` | `bool` | `False` | `—` |
| `has_error` | `bool` | `False` | `—` |
| `has_metadata` | `bool` | `False` | `—` |
| `result_storage` | `dict[str, Any] | None` | `None` | `—` |
| `resource_class` | `str` | `'cpu'` | `—` |
| `queue_position` | `int | None` | `None` | `—` |

#### `JobCreatedResponse` — 来源 `primer3/web/schemas/jobs.py:83`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `job_id` | `str` | `—` | `—` |
| `status` | `JobStatus` | `—` | `—` |

#### `CancelJobResponse` — 来源 `primer3/web/schemas/jobs.py:88`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `job_id` | `str` | `—` | `—` |
| `cancelled` | `bool` | `—` | `—` |

### `primer3/web/schemas/local_data.py`

#### `LocalDataCatalogRequest` — 来源 `primer3/web/schemas/local_data.py:9`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `directory` | `str | None` | `None` | `max_length=4096` |

#### `LocalDataEntry` — 来源 `primer3/web/schemas/local_data.py:13`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `name` | `str` | `—` | `—` |
| `relative_path` | `str` | `—` | `—` |
| `kind` | `str` | `—` | `—` |
| `size` | `int` | `—` | `—` |
| `modified_at` | `datetime` | `—` | `—` |

#### `LocalDataCatalogResponse` — 来源 `primer3/web/schemas/local_data.py:21`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `root` | `str` | `—` | `—` |
| `configured_root` | `str` | `—` | `—` |
| `files` | `list[LocalDataEntry]` | `—` | `—` |
| `counts` | `dict[str, int]` | `—` | `—` |
| `truncated` | `bool` | `False` | `—` |

### `primer3/web/schemas/methylation.py`

#### `MethylationRegion` — 来源 `primer3/web/schemas/methylation.py:16`

0-based, half-open region represented as start,length.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `start` | `int` | `—` | `ge=0` |
| `length` | `int` | `—` | `ge=1` |

#### `MethylationDesignRequest` — 来源 `primer3/web/schemas/methylation.py:23`

Input for the experimental MethPrimer-inspired workflow.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str` | `—` | `min_length=10, max_length=MAX_DESIGN_SEQUENCE_LENGTH` |
| `sequence_id` | `str | None` | `None` | `max_length=200` |
| `mode` | `Literal['bsp', 'msp']` | `'bsp'` | `—` |
| `target_region` | `MethylationRegion | None` | `None` | `—` |
| `auto_cpg_island` | `bool` | `True` | `—` |
| `cpg_window_size` | `int` | `200` | `ge=50, le=10000` |
| `cpg_window_shift` | `int` | `1` | `ge=1, le=10000` |
| `cpg_min_gc` | `float` | `50.0` | `ge=0, le=100` |
| `cpg_min_obs_exp` | `float` | `0.6` | `ge=0, le=10` |
| `max_islands` | `int` | `5` | `ge=1, le=50` |
| `num_return` | `int` | `3` | `ge=1, le=100` |
| `primer_size_min` | `int` | `18` | `ge=10, le=40` |
| `primer_size_opt` | `int` | `20` | `ge=10, le=40` |
| `primer_size_max` | `int` | `27` | `ge=10, le=50` |
| `primer_tm_min` | `float` | `56.0` | `ge=30, le=80` |
| `primer_tm_opt` | `float` | `60.0` | `ge=30, le=80` |
| `primer_tm_max` | `float` | `64.0` | `ge=30, le=80` |
| `primer_gc_min` | `float` | `30.0` | `ge=0, le=100` |
| `primer_gc_max` | `float` | `70.0` | `ge=0, le=100` |
| `product_size_range` | `tuple[int, int]` | `(80, 400)` | `—` |
| `msp_max_3prime_distance` | `int` | `3` | `ge=1, le=20` |
| `msp_max_product_tm_difference` | `float` | `5.0` | `ge=0, le=30` |
| `allow_relaxed_msp_matching` | `bool` | `False` | `—` |

#### `MethylationDesignResponse` — 来源 `primer3/web/schemas/methylation.py:67`

Result envelope with explicit experimental provenance.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `str` | `—` | `—` |
| `experimental` | `bool` | `True` | `—` |
| `source` | `str` | `METHPRIMER_CITATION` | `—` |
| `algorithm` | `str` | `'MethPrimer-inspired bisulfite conversion workflow'` | `—` |
| `mode` | `Literal['bsp', 'msp']` | `—` | `—` |
| `sequence_length` | `int` | `—` | `—` |
| `cpg_count` | `int` | `—` | `—` |
| `islands` | `list[dict[str, Any]]` | `factory(list)` | `—` |
| `selected_regions` | `list[dict[str, int]]` | `factory(list)` | `—` |
| `conversion` | `dict[str, Any]` | `factory(dict)` | `—` |
| `pairs` | `list[dict[str, Any]]` | `factory(list)` | `—` |
| `msp_pair_sets` | `list[dict[str, Any]]` | `factory(list)` | `—` |
| `warnings` | `list[str]` | `factory(list)` | `—` |
| `notes` | `list[str]` | `factory(list)` | `—` |
| `message` | `str | None` | `None` | `—` |

### `primer3/web/schemas/primer3_params.py`

#### `ParamMeta` — 来源 `primer3/web/schemas/primer3_params.py:9`

Metadata for a single Primer3 parameter.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `key` | `str` | `—` | `—` |
| `category` | `str` | `—` | `—` |
| `scope` | `str` | `—` | `—` |
| `value_type` | `str` | `—` | `—` |
| `default_value` | `Any` | `None` | `—` |
| `choices` | `list[str] | None` | `None` | `—` |
| `min` | `float | int | None` | `None` | `—` |
| `max` | `float | int | None` | `None` | `—` |
| `primer3_manual_section` | `str | None` | `None` | `—` |
| `description_zh` | `str` | `''` | `—` |
| `description_en` | `str` | `''` | `—` |
| `examples` | `list[Any]` | `factory(list)` | `—` |
| `advanced` | `bool` | `False` | `—` |
| `deprecated` | `bool` | `False` | `—` |
| `seq_args` | `bool` | `False` | `—` |

#### `ParamCategory` — 来源 `primer3/web/schemas/primer3_params.py:28`

Group of related parameters.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `id` | `str` | `—` | `—` |
| `name_zh` | `str` | `—` | `—` |
| `name_en` | `str` | `—` | `—` |
| `description_zh` | `str` | `''` | `—` |
| `description_en` | `str` | `''` | `—` |
| `params` | `list[ParamMeta]` | `—` | `—` |

### `primer3/web/schemas/specificity.py`

#### `_BoundedSpecificityPairsModel` — 来源 `primer3/web/schemas/specificity.py:76`

#### `BowtieSpecificityRequest` — 来源 `primer3/web/schemas/specificity.py:83`

Bowtie 1 mismatch scoring request.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `min_length=1, max_length=200` |
| `pairs` | `list[dict[str, Any]]` | `—` | `min_length=1, max_length=200` |
| `max_mismatches` | `int` | `3` | `ge=0, le=3` |
| `window_size` | `int` | `10000` | `ge=1000, le=10000` |
| `seqid` | `str | None` | `None` | `min_length=1, max_length=255` |
| `position` | `int | None` | `None` | `ge=1` |
| `site_limit` | `int` | `100` | `ge=1, le=100` |
| `max_amplicon_length` | `int` | `2000` | `ge=1, le=100000` |

#### `LegacyGenomeSpecificityRequest` — 来源 `primer3/web/schemas/specificity.py:96`

Bounded form-compatible payload for the legacy local-scan endpoint.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `min_length=1, max_length=200` |
| `pairs` | `list[dict[str, Any]]` | `—` | `min_length=1, max_length=200` |
| `max_mismatches` | `int` | `0` | `ge=0, le=5` |

#### `BlastSpecificityRequest` — 来源 `primer3/web/schemas/specificity.py:104`

Primer-BLAST-style genome specificity request.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `min_length=1, max_length=200` |
| `pairs` | `list[dict[str, Any]]` | `—` | `min_length=1, max_length=200` |
| `max_mismatches` | `int` | `2` | `ge=0, le=5` |
| `max_gaps` | `int` | `1` | `ge=0, le=1` |
| `word_size` | `int` | `7` | `ge=4, le=20` |
| `evalue` | `float` | `1000` | `gt=0, le=1000000` |
| `site_limit` | `int` | `100` | `ge=1, le=1000` |
| `max_amplicon_length` | `int` | `2000` | `ge=1, le=100000` |
| `min_amplicon_length` | `int` | `1` | `ge=1, le=100000` |
| `threads` | `int` | `1` | `ge=1, le=16` |
| `max_hsps` | `int` | `3` | `ge=1, le=10` |
| `query_coverage` | `float` | `100.0` | `ge=90.0, le=100.0` |
| `dust` | `Literal['no', 'yes']` | `'no'` | `—` |
| `strand` | `Literal['both', 'plus', 'minus']` | `'both'` | `—` |

### `primer3/web/schemas/synthesis.py`

#### `SynthesisConstraints` — 来源 `primer3/web/schemas/synthesis.py:40`

The whitelist. Anything not here is not expressible in the request.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `avoid_enzyme_sites` | `list[str]` | `factory(list)` | `max_length=MAX_AVOID_ENZYMES` |
| `max_homopolymer` | `int | None` | `None` | `ge=4, le=12` |
| `avoid_patterns` | `list[str]` | `factory(list)` | `max_length=16` |

#### `SynthesisRequest` — 来源 `primer3/web/schemas/synthesis.py:89`

Optimise a protein into DNA, or rewrite a CDS without changing it.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `input_kind` | `Literal['protein', 'cds']` | `—` | `—` |
| `sequence` | `str` | `—` | `min_length=1, max_length=MAX_SYNTHESIS_INPUT_LENGTH` |
| `genetic_code` | `str` | `'standard'` | `—` |
| `seed` | `int | None` | `None` | `ge=0, le=2 ** 31 - 1` |
| `constraints` | `SynthesisConstraints` | `factory(SynthesisConstraints)` | `—` |
| `include_stop_codon` | `bool` | `True` | `—` |

#### `ConstraintStatus` — 来源 `primer3/web/schemas/synthesis.py:147`

One constraint, measured before and after by an independent check.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `name` | `str` | `—` | `—` |
| `satisfied_before` | `bool` | `—` | `—` |
| `satisfied_after` | `bool` | `—` | `—` |
| `violations_before` | `int` | `—` | `—` |
| `violations_after` | `int` | `—` | `—` |
| `detail` | `str` | `''` | `—` |

#### `CodonUsageReport` — 来源 `primer3/web/schemas/synthesis.py:158`

Raw numbers about the sequence, with no interpretation attached.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `codon_table_id` | `str` | `—` | `—` |
| `codon_table_version` | `str` | `—` | `—` |
| `codon_table_sha256` | `str` | `—` | `—` |
| `mean_codon_usage_frequency` | `float` | `—` | `—` |
| `gc_percent` | `float` | `—` | `—` |
| `interpretation` | `str` | `—` | `—` |

#### `SynthesisDiffSite` — 来源 `primer3/web/schemas/synthesis.py:176`

One codon that differs between the baseline and the product.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `codon_index` | `int` | `—` | `—` |
| `dna_start` | `int` | `—` | `—` |
| `dna_end` | `int` | `—` | `—` |
| `baseline_codon` | `str` | `—` | `—` |
| `optimized_codon` | `str` | `—` | `—` |
| `amino_acid` | `str` | `—` | `—` |

#### `SynthesisReport` — 来源 `primer3/web/schemas/synthesis.py:187`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `status` | `Literal['completed']` | `'completed'` | `—` |
| `input_kind` | `Literal['protein', 'cds']` | `—` | `—` |
| `genetic_code` | `str` | `—` | `—` |
| `seed` | `int | None` | `—` | `—` |
| `baseline_dna` | `str` | `—` | `—` |
| `optimized_dna` | `str` | `—` | `—` |
| `baseline_protein` | `str` | `—` | `—` |
| `optimized_protein` | `str` | `—` | `—` |
| `protein_identity_ratio` | `float` | `—` | `—` |
| `protein_identical` | `bool` | `—` | `—` |
| `constraints` | `list[ConstraintStatus]` | `—` | `—` |
| `rejected_patterns` | `list[str]` | `—` | `—` |
| `objective` | `CodonUsageReport` | `—` | `—` |
| `objective_score_raw` | `float` | `—` | `—` |
| `objective_score_note` | `str` | `—` | `—` |
| `diff_sites` | `list[SynthesisDiffSite]` | `—` | `—` |
| `changed_codon_count` | `int` | `—` | `—` |
| `changed_nucleotide_count` | `int` | `—` | `—` |
| `elapsed_ms` | `float` | `—` | `—` |
| `engine` | `dict` | `—` | `—` |
| `warnings` | `list[str]` | `factory(list)` | `—` |

#### `SynthesisJobResponse` — 来源 `primer3/web/schemas/synthesis.py:213`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `job_id` | `str` | `—` | `—` |
| `status` | `str` | `—` | `—` |
| `input_kind` | `str` | `—` | `—` |
| `genetic_code` | `str` | `—` | `—` |
| `seed` | `int | None` | `—` | `—` |

#### `SynthesisTemplateRequest` — 来源 `primer3/web/schemas/synthesis.py:221`

Display name for the derived library entry.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `name` | `str` | `—` | `min_length=1, max_length=200` |

#### `SynthesisTemplateResponse` — 来源 `primer3/web/schemas/synthesis.py:230`

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `genome_id` | `str` | `—` | `—` |
| `name` | `str` | `—` | `—` |
| `parent_sha256` | `str` | `—` | `—` |
| `source_job_id` | `str` | `—` | `—` |
| `optimized_sha256` | `str` | `—` | `—` |

### `primer3/web/schemas/thermo.py`

#### `ThermoConditions` — 来源 `primer3/web/schemas/thermo.py:15`

Primer3-py ThermoAnalysis conditions with safe physical bounds.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `mv_conc` | `float` | `50.0` | `ge=0.0, le=1000.0` |
| `dv_conc` | `float` | `1.5` | `ge=0.0, le=100.0` |
| `dntp_conc` | `float` | `factory(lambda: 0.6 if os.getenv('PRIMER_LEGACY_DNTP') == '1' else 0.25)` | `ge=0.0, le=100.0` |
| `dna_conc` | `float` | `50.0` | `gt=0.0, le=1000000.0` |
| `dmso_conc` | `float` | `0.0` | `ge=0.0, le=20.0` |
| `dmso_fact` | `float` | `0.6` | `gt=0.0, le=2.0` |
| `formamide_conc` | `float` | `0.0` | `ge=0.0, le=10.0` |
| `annealing_temp_c` | `float` | `-10.0` | `ge=-100.0, le=100.0` |
| `temp_c` | `float` | `37.0` | `ge=-20.0, le=100.0` |
| `max_nn_length` | `int` | `60` | `ge=1, le=200` |
| `max_loop` | `int` | `30` | `ge=1, le=100` |
| `tm_method` | `TmMethod` | `'santalucia'` | `—` |
| `salt_corrections_method` | `SaltCorrectionMethod` | `'santalucia'` | `—` |

#### `ThermoRequest` — 来源 `primer3/web/schemas/thermo.py:39`

Single-sequence thermodynamics request.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str` | `—` | `min_length=4, max_length=MAX_REQUEST_SEQUENCE_LENGTH` |

#### `PairThermoRequest` — 来源 `primer3/web/schemas/thermo.py:45`

Pair thermodynamics request.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `left_sequence` | `str` | `—` | `min_length=4, max_length=MAX_REQUEST_SEQUENCE_LENGTH` |
| `right_sequence` | `str` | `—` | `min_length=4, max_length=MAX_REQUEST_SEQUENCE_LENGTH` |

#### `ThermoResponse` — 来源 `primer3/web/schemas/thermo.py:52`

JSON-ready thermodynamics response; fields are optional for unavailable engines.

| 字段 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `sequence` | `str | None` | `None` | `—` |
| `input_valid` | `bool` | `True` | `—` |
| `invalid_characters` | `list[str]` | `factory(list)` | `—` |
| `ambiguous_bases` | `list[str]` | `factory(list)` | `—` |
| `tm` | `float | None` | `None` | `—` |
| `hairpin_dg` | `float | None` | `None` | `—` |
| `hairpin_tm` | `float | None` | `None` | `—` |
| `homodimer_dg` | `float | None` | `None` | `—` |
| `homodimer_tm` | `float | None` | `None` | `—` |
| `hairpin_risk` | `str` | `'unknown'` | `—` |
| `homodimer_risk` | `str` | `'unknown'` | `—` |
| `warnings` | `list[str]` | `factory(list)` | `—` |
| `thermo_parameters` | `dict` | `factory(dict)` | `—` |
| `thresholds` | `dict` | `factory(dict)` | `—` |

## 配置项（Settings）

来源：`primer3/web/settings.py`。环境变量前缀与派生规则见 `primer3/web/settings.py`。

| 字段 | 类型 | 默认 | 来源 |
|---|---|---|---|
| `web_host` | `str` | `'127.0.0.1'` | `primer3/web/settings.py:195` |
| `web_port` | `int` | `8000` | `primer3/web/settings.py:196` |
| `log_level` | `str` | `'INFO'` | `primer3/web/settings.py:198` |
| `data_dir` | `Path` | `Path('./primer-data')` | `primer3/web/settings.py:211` |
| `local_data_root` | `Path | None` | `None` | `primer3/web/settings.py:217` |
| `cors_origins` | `Annotated[list[str], NoDecode]` | `factory(lambda: list(_DEFAULT_CORS_ORIGINS))` | `primer3/web/settings.py:227` |
| `max_upload_size` | `int` | `8 * 1024 * 1024 * 1024` | `primer3/web/settings.py:249` |
| `chunk_size` | `int` | `4 * 1024 * 1024` | `primer3/web/settings.py:250` |
| `max_parse_size` | `int` | `256 * 1024 * 1024` | `primer3/web/settings.py:254` |
| `max_expanded_size` | `int` | `8 * 1024 * 1024 * 1024` | `primer3/web/settings.py:260` |
| `max_compression_ratio` | `int` | `200` | `primer3/web/settings.py:261` |
| `max_workers` | `int` | `4` | `primer3/web/settings.py:266` |
| `job_queue_size` | `int` | `32` | `primer3/web/settings.py:267` |
| `job_io_workers` | `int` | `2` | `primer3/web/settings.py:270` |
| `job_external_workers` | `int` | `2` | `primer3/web/settings.py:271` |
| `job_progress_persist_interval` | `float` | `0.25` | `primer3/web/settings.py:274` |
| `cleanup_interval_seconds` | `float` | `3600.0` | `primer3/web/settings.py:278` |
| `bowtie_window_cache_limit` | `int` | `64` | `primer3/web/settings.py:280` |
| `index_cache_ttl_seconds` | `float` | `30.0` | `primer3/web/settings.py:285` |
| `feature_cache_max_mb` | `int` | `512` | `primer3/web/settings.py:292` |
| `gene_cds_max_in_memory_cds_rows` | `int` | `500000` | `primer3/web/settings.py:301` |
| `primer3_core_path` | `str | None` | `None` | `primer3/web/settings.py:366` |
| `bowtie_bin` | `str | None` | `None` | `primer3/web/settings.py:370` |
| `bowtie_build` | `str | None` | `None` | `primer3/web/settings.py:371` |
| `bowtie_build_timeout_seconds` | `int` | `4 * 60 * 60` | `primer3/web/settings.py:374` |
| `bowtie_build_threads` | `int` | `4` | `primer3/web/settings.py:377` |
| `synthesis_timeout_seconds` | `float` | `300.0` | `primer3/web/settings.py:384` |
| `fasta_indexer` | `str` | `'auto'` | `primer3/web/settings.py:387` |
| `samtools_bin` | `str | None` | `None` | `primer3/web/settings.py:388` |
| `seqkit_bin` | `str | None` | `None` | `primer3/web/settings.py:389` |
| `blastn_bin` | `str | None` | `None` | `primer3/web/settings.py:395` |
| `makeblastdb_bin` | `str | None` | `None` | `primer3/web/settings.py:399` |
| `use_bindings` | `bool` | `True` | `primer3/web/settings.py:400` |
| `open_browser` | `bool` | `True` | `primer3/web/settings.py:403` |
| `thermo_cache_size` | `int` | `10000` | `primer3/web/settings.py:408` |
| `upload_ttl_hours` | `int` | `72` | `primer3/web/settings.py:415` |
| `job_ttl_hours` | `int` | `168` | `primer3/web/settings.py:416` |
| `job_history_max_records` | `int` | `500` | `primer3/web/settings.py:417` |
| `job_history_inline_result_bytes` | `int` | `64 * 1024` | `primer3/web/settings.py:418` |

## 资料来源

- 全部条目来自上述源码文件的 AST 抽取（见生成脚本）。
- 端点汇总可与 `docs/api/openapi.md` 交叉核对。
