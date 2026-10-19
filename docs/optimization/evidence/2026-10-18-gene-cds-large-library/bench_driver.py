"""Spawn ``bench_large_cds.py`` as one independent process and read its sample.

Every sample is a fresh interpreter, so ``ru_maxrss`` is that extraction's own
peak rather than an average over a warm process — the same rule round 49 used on
the real B73 store.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BENCH = HERE / "bench_large_cds.py"
PYTHON = ROOT / ".venv" / "bin" / "python"


def run_sample(**options: object) -> dict:
    """Run one bench process; ``options`` are ``bench_large_cds.py`` flags."""
    argv = [str(PYTHON), str(BENCH)]
    for key, value in options.items():
        flag = "--" + key.replace("_", "-")
        if value is None or value is False:
            continue
        argv += [flag] if value is True else [flag, str(value)]
    completed = subprocess.run(argv, capture_output=True, text=True, cwd=str(ROOT))
    if completed.returncode != 0:
        return {
            "argv": argv[2:],
            "returncode": completed.returncode,
            "stderr": completed.stderr.strip()[-2000:],
            "error": "process_failed",
        }
    try:
        sample = json.loads(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"argv": argv[2:], "returncode": 0, "stdout": completed.stdout[-2000:],
                "error": "unparsable_sample"}
    sample["argv"] = argv[2:]
    return sample


def probe_genes() -> list[str]:
    fingerprint = json.loads(
        (ROOT / ".tool-tmp" / "large-cds" / "library_fingerprint.json").read_text(encoding="utf-8")
    )
    return sorted(fingerprint["probe_genes"]["probe_gene_summary"])


def genome_id() -> str:
    fingerprint = json.loads(
        (ROOT / ".tool-tmp" / "large-cds" / "library_fingerprint.json").read_text(encoding="utf-8")
    )
    return fingerprint["genome_id"]


if __name__ == "__main__":
    print(json.dumps(run_sample(mode="default", gene=probe_genes()[0], data_dir=None), ensure_ascii=False))
    sys.exit(0)
