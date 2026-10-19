"""Build the synthetic 10k library used by the cold-cache substitute measurement.

Uses the repository's own deterministic builder so the library is byte-identical
to `tests/benchmark/test_p1_library_scale.py`. Nothing here is product code.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from benchmark.test_p1_library_scale import _build_library  # noqa: E402

ROOT = Path(os.environ.get("SLOWDISK_DIR", REPO / ".tool-tmp/slowdisk/data/uploads"))


def main() -> int:
    size = int(os.environ.get("SLOWDISK_SIZE", "10000"))
    ROOT.mkdir(parents=True, exist_ok=True)
    existing = len(list(ROOT.glob("*/*/genome_meta.json")))
    if existing < size:
        t0 = time.perf_counter()
        _build_library(ROOT, size)
        build_s = round(time.perf_counter() - t0, 1)
    else:
        build_s = 0.0
    genomes = len(list(ROOT.glob("*/*/genome_meta.json")))
    print(
        json.dumps(
            {
                "root": str(ROOT),
                "requested": size,
                "genome_dirs": genomes,
                "build_seconds": build_s,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
