#!/usr/bin/env python3
"""Task A correctness check: does a 4-worker chunk upload finalize for real?

``upload_rtt_bench.py`` measures the transport (chunks -> DELETE).  This script
closes the correctness question that the bench leaves open: chunks uploaded by
4 concurrent workers over the delay proxy really do finalize into an indexed
genome.  It builds a tiny synthetic FASTA, splits it into many small chunks that
are handed to 4 workers (so chunks arrive out of chunk_index order), calls
``POST /api/v1/uploads/{upload_id}/complete``, polls the background job, records
the result and deletes the genome again.

    docs/optimization/evidence/2026-10-18-remote-rtt-gzip/upload_finalize_check.py \
        --base http://127.0.0.1:8827 --chunk-bytes 4096 --chunks 12
"""

from __future__ import annotations

import argparse
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

CLIENT_KWARGS = {"trust_env": False}  # see upload_rtt_bench.py note on httpx 0.28.1 + py3.14

BASES = "ACGT"
CONTIGS = 4


def synthetic_fasta(contigs: int, length: int, seed: int) -> bytes:
    rng = random.Random(seed)
    parts = []
    for index in range(contigs):
        seq = "".join(rng.choice(BASES) for _ in range(length))
        parts.append(f">synthetic_{index}\n{seq}\n")
    return "".join(parts).encode("ascii")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8827")
    parser.add_argument("--chunk-bytes", type=int, default=4096)
    parser.add_argument("--chunks", type=int, default=12)
    parser.add_argument("--contigs", type=int, default=CONTIGS)
    parser.add_argument("--contig-length", type=int, default=3072)
    parser.add_argument("--seed", type=int, default=20261018)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--reverse-order", action="store_true",
                        help="workers take the highest chunk_index first, so arrival order is provably out of order")
    parser.add_argument("--out", default="task-a-finalize-check.json")
    args = parser.parse_args()

    payload = synthetic_fasta(args.contigs, args.contig_length, args.seed)
    chunks = [payload[i * args.chunk_bytes:(i + 1) * args.chunk_bytes] for i in range(args.chunks)]
    chunks = [c for c in chunks if c]
    total = sum(len(c) for c in chunks)

    result = {
        "schema": "primer3-remote-rtt-upload-finalize/1",
        "date": "2026-10-18",
        "base": args.base,
        "payload_bytes": total,
        "chunks": len(chunks),
        "chunk_bytes": args.chunk_bytes,
        "workers": args.workers,
        "contigs": args.contigs,
        "contig_length": args.contig_length,
        "seed": args.seed,
        "reverse_order": args.reverse_order,
    }

    with httpx.Client(base_url=args.base, timeout=300.0, **CLIENT_KWARGS) as client:
        t0 = time.perf_counter()
        resp = client.post("/api/v1/uploads", data={"filename": "rtt_finalize_check.fasta", "file_size": str(total)})
        resp.raise_for_status()
        init = resp.json()
        result["init_s"] = round(time.perf_counter() - t0, 4)
        upload_id = init["upload_id"]
        result["upload_id"] = upload_id

        queue = list(range(len(chunks)))
        arrival: list[tuple[int, int]] = []
        lock = threading.Lock()

        def worker() -> None:
            local = httpx.Client(base_url=args.base, timeout=300.0, **CLIENT_KWARGS)
            try:
                while True:
                    with lock:
                        if not queue:
                            return
                        index = queue.pop() if args.reverse_order else queue.pop(0)
                    r = local.post(
                        f"/api/v1/uploads/{upload_id}/chunks",
                        params={"chunk_index": index},
                        content=chunks[index],
                        headers={"Content-Type": "application/octet-stream"},
                    )
                    with lock:
                        arrival.append((index, r.status_code))
            finally:
                local.close()

        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for future in [pool.submit(worker) for _ in range(args.workers)]:
                future.result()
        result["chunk_phase_s"] = round(time.perf_counter() - t0, 4)
        result["chunk_status_counts"] = {}
        for _, status in arrival:
            key = str(status)
            result["chunk_status_counts"][key] = result["chunk_status_counts"].get(key, 0) + 1
        result["arrival_order"] = [index for index, _ in arrival]
        result["arrival_out_of_order"] = result["arrival_order"] != sorted(result["arrival_order"])

        t0 = time.perf_counter()
        complete = client.post(f"/api/v1/uploads/{upload_id}/complete")
        result["complete_status"] = complete.status_code
        result["complete_s"] = round(time.perf_counter() - t0, 4)
        body = complete.json()
        result["complete_body"] = body
        job_id = body.get("job_id")

        final_status, final_body = None, None
        if job_id:
            deadline = time.time() + 240
            while time.time() < deadline:
                poll = client.get(f"/api/v1/jobs/{job_id}")
                poll.raise_for_status()
                final_body = poll.json()
                final_status = final_body.get("status")
                if final_status in {"completed", "failed", "cancelled", "interrupted"}:
                    break
                time.sleep(0.5)
        result["job_id"] = job_id
        result["job_status"] = final_status
        result["job_result"] = (final_body or {}).get("result")
        result["job_error"] = (final_body or {}).get("error")

        genome_id = None
        if isinstance((final_body or {}).get("result"), dict):
            genome_id = final_body["result"].get("genome_id")
        result["genome_id"] = genome_id

        deleted = None
        if genome_id:
            t0 = time.perf_counter()
            drop = client.delete(f"/api/v1/genomes/{genome_id}")
            deleted = {"status": drop.status_code, "s": round(time.perf_counter() - t0, 4), "body": drop.text[:300]}
        result["genome_delete"] = deleted

        listing = client.get("/api/v1/genomes", params={"limit": 500})
        result["genomes_after_cleanup"] = listing.json().get("total") if listing.status_code == 200 else None

    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(json.dumps(result, indent=2, ensure_ascii=False)[:4000])
    return 0 if result["job_status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
