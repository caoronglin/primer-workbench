"""Cold vs cached coordinate read on the real reference genomes (read-only)."""
import json, sys, time
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

svc = GenomeService(upload_repo=UploadRepository(UploadStorage(REPO / 'primer-data/uploads')))
rows = []
for meta_path in sorted((REPO / 'primer-data/uploads').glob('*/*/fasta_index.json')):
    genome_id = meta_path.parent.name
    index_doc = json.loads(meta_path.read_text())
    source = (index_doc.get('metadata') or {}).get('source') or {}
    first_entry = (index_doc.get('entries') or [{}])[0]
    seqid = first_entry.get('seqid')
    if not seqid:
        continue
    t0 = time.perf_counter(); first = svc.read_sequence_region(genome_id, seqid, 0, 200); cold = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter(); second = svc.read_sequence_region(genome_id, seqid, 1000, 1200); hot = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter(); third = svc.read_sequence_region(genome_id, seqid, 2000, 2200); hot2 = (time.perf_counter() - t0) * 1000
    rows.append({"genome_id": genome_id, "seqid": seqid, "index_sha256_fingerprint": bool(source.get('sha256')),
                 "cold_read_ms": round(cold, 1), "cached_read_ms": round(hot, 2), "cached_read2_ms": round(hot2, 2),
                 "reads_equal_length": len(first) == len(second) == len(third) == 200})
print(json.dumps(rows, indent=2))
