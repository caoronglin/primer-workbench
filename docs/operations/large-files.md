# Large File Handling

Primer3 Web is designed to handle genome-scale FASTA files (up to 500MB) without loading them entirely into memory.

## Upload Strategies

### Parser-sized files (< 64MiB)
- Direct `multipart/form-data` upload via `POST /api/v1/uploads`
- Parser inputs are read in bounded chunks (default `PRIMER_MAX_PARSE_SIZE=67108864` bytes)
- The parser limit is independent of storage upload size but cannot exceed `PRIMER_MAX_UPLOAD_SIZE`
- Immediately saved to content-addressed storage
- Indexing job started automatically

### Large Files (64MiB - 500MB)
- **Chunked upload protocol**:
  1. `POST /api/v1/uploads` with `filename` and `file_size` (Form data) → returns `upload_id`
  2. `POST /api/v1/uploads/{id}/chunks?chunk_index=N` with raw binary body for each chunk (1-10MB chunks recommended)
  3. `POST /api/v1/uploads/{id}/complete` to concatenate, verify hash, start indexing

### Size Limits
- Default maximum: 500MB (`PRIMER_MAX_UPLOAD_SIZE`)
- Returns 413 with clear error message if exceeded
- Configurable per-deployment

## Storage Layout

```
primer-data/
├── uploads/
│   └── {hash[:2]}/{hash}/
│       ├── {original_filename}    # The uploaded file
│       ├── meta.json              # Upload metadata
│       ├── index.json             # FASTA index (if indexed)
│       └── annotations/           # GFF/BED annotations (if uploaded)
│           ├── {filename}.json    # Parsed annotation features
│           └── intervals.pkl      # Interval index for overlap queries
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
- Reads through the file in 1MB chunks (no full file in memory)
- Records each sequence's seqid, description, byte offset, length, line width
- Produces a JSON index file enabling random access
- Reports progress via job SSE events (percent, sequences found, bp indexed)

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

- File chunks: 1MB processing buffer
- Sequence reading: requested region only (bounded)
- ORF scanning: one sequence at a time
- No global dict holding all genomic sequences

## Cleanup

- Incomplete chunk uploads: TTL 72 hours
- Completed jobs with results: TTL 168 hours (7 days)
- Automatic cleanup on server startup
- No automatic deletion of indexed genomes (user-managed)
