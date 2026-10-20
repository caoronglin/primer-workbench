"""End-to-end HTTP check of the optimized CDS extraction path.

Runs against the live workbench (the user's preview server). Submits the
real job endpoint, polls the job, and compares the returned payload with the
payload hash measured by the in-process benchmark. Read-only against the
annotation store.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

BASE = "http://127.0.0.1:8000/api/v1"
GENOME = "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
GENE = "Zm00001eb000010"

# The job endpoints are scoped to the browser owner cookie, so the whole run
# has to keep one cookie jar; a fresh owner cannot read the submitted job.
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def request(path: str, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{BASE}{path}", data=data, headers={"Content-Type": "application/json"},
        method="POST" if data else "GET",
    )
    with OPENER.open(req, timeout=60) as response:
        return json.loads(response.read().decode())


def main() -> int:
    submitted = time.perf_counter()
    job = request(f"/genomes/{GENOME}/cds/extract", {"gene_id": GENE})
    deadline = time.monotonic() + 180
    result = None
    while time.monotonic() < deadline:
        status = request(f"/jobs/{job['job_id']}")
        if status.get("status") in {"completed", "failed", "cancelled"}:
            result = status
            break
        time.sleep(0.2)
    if result is None:
        raise SystemExit("job did not finish within the deadline")
    elapsed = time.perf_counter() - submitted
    payload = result.get("result") or {}
    print(json.dumps({
        "http_submit_to_terminal_s": round(elapsed, 3),
        "status": result.get("status"),
        "transcript_id": payload.get("transcript_id"),
        "length": payload.get("length"),
        "segments": len(payload.get("segments") or []),
        "selection": payload.get("selection"),
        "strand": payload.get("strand"),
        "seqid": payload.get("seqid"),
        "error": result.get("error"),
    }, ensure_ascii=False, indent=2))
    if result.get("status") != "completed":
        return 1
    expected = json.load(open(sys.argv[1], encoding="utf-8"))
    reference = expected["samples"][0]["result"]
    assert payload.get("transcript_id") == reference["transcript"], "transcript mismatch"
    assert payload.get("length") == reference["length"], "length mismatch"
    assert len(payload.get("segments") or []) == reference["segments"], "segment count mismatch"
    print("payload matches the benchmark reference:",
          reference["transcript"], reference["length"], "bp", reference["segments"], "segments")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
