"""Run isolated Primer3 region ablations without adding production dependencies."""
from __future__ import annotations

import hashlib
import json
import platform
import random
import statistics
import time

from primer3.core import design_primers, primer3_core_version


def main():
    rng = random.Random(20261002)
    sequence = "".join(rng.choice("ACGT") for _ in range(800))
    targets = [[220, 20], [400, 20]]
    global_args = {
        "PRIMER_TASK": "generic", "PRIMER_NUM_RETURN": 5,
        "PRIMER_PRODUCT_SIZE_RANGE": [[80, 400]],
    }
    cases = {
        "baseline_first_target": {
            "SEQUENCE_TARGET": targets[:1], "SEQUENCE_EXCLUDED_REGION": [[0, 300]],
        },
        "all_targets": {
            "SEQUENCE_TARGET": targets, "SEQUENCE_EXCLUDED_REGION": [[0, 300]],
        },
        "second_target_only_oracle": {
            "SEQUENCE_TARGET": targets[1:], "SEQUENCE_EXCLUDED_REGION": [[0, 300]],
        },
    }
    results = {}
    for name, constraints in cases.items():
        times, coverage, products = [], [], []
        for _ in range(7):
            started = time.perf_counter()
            result = design_primers({"SEQUENCE_TEMPLATE": sequence, **constraints}, global_args)
            times.append((time.perf_counter() - started) * 1000)
            count = result.get("PRIMER_PAIR_NUM_RETURNED", 0)
            spans = []
            for i in range(count):
                start = result[f"PRIMER_LEFT_{i}"][0]
                end = result[f"PRIMER_RIGHT_{i}"][0] + 1
                spans.append([start, end])
            coverage.append(sum(any(start <= s and s + length <= end for s, length in targets)
                                for start, end in spans))
            products.append(spans)
        results[name] = {
            "runs": len(times), "p50_ms": statistics.median(times),
            "p95_ms": sorted(times)[-1], "p95_method": "nearest-rank",
            "pairs_covering_any_target": coverage,
            "first_run_amplicon_intervals_0based_halfopen": products[0],
        }
    assert results["baseline_first_target"]["pairs_covering_any_target"] == [0] * 7
    assert results["all_targets"]["pairs_covering_any_target"] == [5] * 7
    assert (results["all_targets"]["first_run_amplicon_intervals_0based_halfopen"]
            == results["second_target_only_oracle"]["first_run_amplicon_intervals_0based_halfopen"])
    print(json.dumps({
        "machine": platform.platform(), "python": platform.python_version(),
        "primer3": primer3_core_version(), "engine": "bundled core isolated subprocess",
        "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(),
        "seed": 20261002, "sequence_bp": len(sequence), "targets": targets,
        "results": results,
    }, indent=2))


if __name__ == "__main__":
    main()
