"""Target 6 — primer design latency for a fixed 2,000 bp synthetic template.

Service-level latency at defaults (n>=20), plus an engine-only baseline taken
from the *exact* arguments one real design call hands to
`primer3.web.primer3_adapter.get_runner().design_primers`, captured with a
wrapper on the runner (product code untouched).  That isolates engine time from
the Python wrapper without guessing at argument shapes.

Run:  .venv/bin/python .tool-tmp/perf-profile/t6_design_run.py
"""
from __future__ import annotations

import cProfile
import hashlib
import io
import json
import os
import pstats
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t6" / "data")

from primer3.web.primer3_adapter import get_runner  # noqa: E402
from primer3.web.services.design_service import DesignService  # noqa: E402

TEMPLATE_BP = 2000
REPEATS = 25
PROFILE_RUNS = 5


def make_template(seed: int = C.SEED, length: int = TEMPLATE_BP) -> str:
    return "".join(random.Random(seed).choices("ACGT", k=length))


def main() -> None:
    sequence = make_template()
    service = DesignService()
    request = {"sequence": sequence, "sequence_id": "perf-template", "sequence_name": "Perf 2kb"}

    service.design(dict(request))  # untimed warm-up (presets, thermo caches)

    runner = get_runner()
    captured: dict = {}
    original_design = runner.design_primers

    def capturing(seq_args, global_args):
        captured.setdefault("seq_args", dict(seq_args))
        captured.setdefault("global_args", dict(global_args))
        t0 = time.perf_counter()
        try:
            return original_design(seq_args, global_args)
        finally:
            captured.setdefault("engine_wall_s", []).append(time.perf_counter() - t0)

    runner.design_primers = capturing
    samples_ms: list[float] = []
    payload_bytes, result_keys = 0, 0
    try:
        for _ in range(REPEATS):
            t0 = time.perf_counter()
            result = service.design(dict(request))
            samples_ms.append((time.perf_counter() - t0) * 1000)
        payload_bytes = len(json.dumps(result, default=str).encode("utf-8"))
        result_keys = len(result)
    finally:
        runner.design_primers = original_design

    per_call_engine_ms = [s * 1000 for s in captured.get("engine_wall_s", [])]

    engine_only_ms = []
    if captured:
        seq_args, global_args = captured["seq_args"], captured["global_args"]
        for _ in range(REPEATS):
            t0 = time.perf_counter()
            original_design(dict(seq_args), dict(global_args))
            engine_only_ms.append((time.perf_counter() - t0) * 1000)

    profiler = cProfile.Profile()
    profiler.enable()
    for _ in range(PROFILE_RUNS):
        service.design(dict(request))
    profiler.disable()
    stream = io.StringIO()
    pstats.Stats(profiler, stream=stream).sort_stats("cumulative").print_stats(20)
    profile_text = stream.getvalue()

    C.save("t6_design", {
        "target": "6_primer_design_request", "synthetic": True,
        "engine_bound": True,
        "scientific_criteria_changed": False,
        "template": {"generator": "random.Random(20261018).choices('ACGT')", "length_bp": TEMPLATE_BP,
                     "sha256_prefix": hashlib.sha256(sequence.encode()).hexdigest()[:16]},
        "defaults": "DesignService defaults (preset qpcr), no user overrides",
        "layer_note": "service layer only; the POST /design route adds schema validation + JSON response "
                      "serialization on top and was NOT measured (see not-measured list)",
        "service_layer": {"latency_ms": C.summarize(samples_ms), "payload_bytes": payload_bytes,
                         "response_keys": result_keys, "repeats": REPEATS},
        "engine_calls_per_design": round(len(per_call_engine_ms) / max(len(samples_ms), 1), 2),
        "engine_inside_design_call_ms": C.summarize(per_call_engine_ms) if per_call_engine_ms else None,
        "engine_only_replay_ms": C.summarize(engine_only_ms) if engine_only_ms else None,
        "wrapper_share_pct_p50": round(
            100 * (C.pct(samples_ms, 0.5) - C.pct(per_call_engine_ms, 0.5)) / C.pct(samples_ms, 0.5), 1
        ) if per_call_engine_ms else None,
        "profile_top_cumulative": profile_text[:6000],
    })
    print("\n".join(profile_text.splitlines()[:30]))


if __name__ == "__main__":
    main()
