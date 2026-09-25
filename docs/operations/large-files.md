# Large File Handling

Primer3 Web streams genome-scale FASTA files without loading a whole genome into memory. The default upload ceiling is 4 GiB.

## Upload Strategies

### Browser uploads up to 8 MiB
- Direct `multipart/form-data` upload via `POST /api/v1/genomes`
- Genome files are validated and stored as streams. `PRIMER_MAX_PARSE_SIZE` limits in-memory sequence/batch parsers, not this endpoint.
- Immediately saved to content-addressed storage
- Indexing job started automatically

### Browser uploads above 8 MiB
- **Chunked upload protocol**:
  1. `POST /api/v1/uploads` with `filename` and `file_size` (Form data) → returns `upload_id` and the configured `chunk_size`
  2. `POST /api/v1/uploads/{id}/chunks?chunk_index=N` with a raw binary body no larger than `chunk_size` (default 4 MiB)
  3. `POST /api/v1/uploads/{id}/complete` to concatenate, verify hash, start indexing
  4. `DELETE /api/v1/uploads/{id}` removes staged chunks after cancellation or transfer failure; it does not remove a completed genome

### Size Limits
- Default maximum: 4 GiB (`PRIMER_MAX_UPLOAD_SIZE`)
- Returns 413 with clear error message if exceeded
- Configurable per-deployment

## Storage Layout

```
primer-data/
├── uploads/
│   └── {hash[:2]}/{hash}/
│       ├── {original_filename}    # The uploaded file
│       ├── meta.json              # Upload metadata
│       ├── fasta_index.json       # FASTA index (if indexed)
│       ├── fasta_index.fai        # FASTA sidecar when available
│       ├── genome_meta.json       # Sequence statistics and index status
│       └── blastdb/              # Reusable BLAST database when available
├── jobs/
│   └── {job_id}.json              # Job state/result
└── tmp/
    └── {upload_id}/               # In-progress chunk uploads
        ├── meta.json
        ├── chunk_000000
        ├── chunk_000001
        └── ...
```

## FASTA Indexing

After upload, a streaming indexer processes the FASTA file:
- Reads the FASTA in bounded chunks (no full file in memory)
- Records each sequence's seqid, description, byte offset, length, line width
- Produces a JSON index file enabling random access
- Prepares the BLAST database used for real primer specificity scoring; a separate Bowtie check builds its own index on demand
- Reports progress through persisted jobs and browser polling

## Streaming Sequence Access

`read_sequence(file_path, entry, start, end)` uses the FASTA index:
- Seeks directly to byte position for a region
- Accounts for line wrapping (line_width/line_bytes)
- Returns only the requested region, not the full sequence
- Memory usage is proportional to requested region size, not genome size

## CDS/ORF Scanning

For large genomes, CDS scanning is a job:
- Iterates over indexed sequences
- Reads each sequence in chunks (not all at once)
- Finds ORFs using start/stop codon detection
- Reports progress per sequence
- Supports both strands and minimum length filter
- Cancelable at any time (checks CancellationToken between sequences)

## Memory Limits

- File chunks: 4 MiB by default, configurable with `PRIMER_CHUNK_SIZE`
- Sequence reading: requested region only (bounded)
- ORF scanning: one sequence at a time
- No global dict holding all genomic sequences

## Cleanup

- Cancelled or failed browser chunk uploads: staged chunks are removed immediately when the cleanup request reaches the server
- Abandoned chunk uploads: TTL 72 hours, checked on startup and by the periodic cleanup task
- Completed jobs with results: TTL 168 hours (7 days)
- Automatic cleanup on server startup and periodically while running
- No automatic deletion of indexed genomes (user-managed)
