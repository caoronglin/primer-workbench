"""Read-only real-data verification of the FASTA index build and library list."""
import json, resource, subprocess, sys, time
from pathlib import Path

REPO = Path('/mnt/data02/T25ronglin/code/primer')
payloads = sorted({p for p in (REPO / 'primer-data/uploads').glob('*/*/*') if p.suffix.lower() in {'.fa', '.fasta', '.fna'}})
results = []
for path in payloads:
    code = f'''
import json, resource, time
from pathlib import Path
from primer3.web.genome.fasta_stream import index_fasta, read_sequence
path = Path({str(path)!r})
t0 = time.perf_counter(); idx = index_fasta(path); wall = (time.perf_counter() - t0) * 1000
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
entries = [{{"seqid": e.seqid, "length": e.length, "offset": e.offset, "line_width": e.line_width, "line_bytes": e.line_bytes}} for e in list(idx.entries.values())[:3]]
last = list(idx.entries.values())[-1]
last_read = read_sequence(path, last, max(0, last.length - 40), last.length)
first = list(idx.entries.values())[0]
head_read = read_sequence(path, first, 0, 19)
print(json.dumps({{"wall_ms": wall, "rss_kib": rss, "count": idx.sequence_count, "total": idx.total_length, "entries": entries, "head19": head_read, "tail40": last_read, "last": {{"seqid": last.seqid, "length": last.length, "offset": last.offset, "line_width": last.line_width, "line_bytes": last.line_bytes}}}}))
'''
    proc = subprocess.run([str(REPO / '.venv/bin/python'), '-c', code], capture_output=True, text=True, cwd=str(REPO))
    if proc.returncode != 0:
        results.append({"path": str(path.relative_to(REPO)), "error": proc.stderr[-400:]})
        continue
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    stat = path.stat()
    data.update({"path": str(path.relative_to(REPO)), "size_bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns,
                 "wall_ms_per_gib": data["wall_ms"] / (stat.st_size / (1024 ** 3)) if stat.st_size else None})
    # Independent check: the first index entry's 19 bases must equal the raw bytes right after its header line.
    with path.open('rb') as handle:
        handle.seek(data["entries"][0]["offset"])
        raw = handle.read(19).decode('ascii', 'replace').upper()
    data["head19_matches_raw_file"] = raw == data["head19"]
    results.append(data)

# Library list on the real library.
sys.path.insert(0, str(REPO))
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage
svc = GenomeService(UploadRepository(UploadStorage(REPO / 'primer-data/uploads')))
cold_t0 = time.perf_counter(); cold = svc.list_genomes(); cold_ms = (time.perf_counter() - cold_t0) * 1000
hot_times = []
for _ in range(5):
    t0 = time.perf_counter(); svc.list_genomes(); hot_times.append((time.perf_counter() - t0) * 1000)
page_t0 = time.perf_counter(); rows, total = svc.list_genomes_page(limit=50); page_ms = (time.perf_counter() - page_t0) * 1000
print(json.dumps({"real_index": results,
                  "library": {"rows": len(cold), "names": [g["name"] for g in cold], "cold_ms": cold_ms,
                              "hot_p50_ms": sorted(hot_times)[2], "page50_ms": page_ms, "page_total": total}}, indent=2))
