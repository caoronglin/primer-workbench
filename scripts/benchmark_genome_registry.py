"""Bounded reader/delete stress harness; no filesystem payloads are touched."""

import hashlib
import json
import platform
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from primer3.web.errors import ResourceBusyError
from primer3.web.genome.references import GenomeReferenceRegistry


class InjectedBodyError(Exception):
    """Exercise context-manager cleanup after an admitted operation fails."""


def run_sample(*, seed=7, workers=8, iterations=250, genomes=4):
    registry = GenomeReferenceRegistry()
    start = threading.Barrier(workers)
    monitor = threading.Lock()
    keys = [f"genome-{index}" for index in range(genomes)]
    readers = {key: 0 for key in keys}
    deletes = {key: 0 for key in keys}
    reader_ids = set()
    counters = {"read": 0, "delete": 0, "blocked_read": 0, "blocked_delete": 0, "injected_failures": 0}

    def exercise(worker):
        rng = random.Random(seed + worker)
        start.wait(timeout=5)
        for iteration in range(iterations):
            key = rng.choice(keys)
            operation = "delete" if rng.randrange(3) == 0 else "read"
            context = (
                registry.begin_delete(key)
                if operation == "delete"
                else registry.reference(key, "stress", job_id=f"{worker}-{iteration}")
            )
            try:
                with context as reader_id:
                    with monitor:
                        assert deletes[key] == 0, f"{operation} overlapped a deletion"
                        if operation == "delete":
                            assert readers[key] == 0, "deletion overlapped a reader"
                            deletes[key] += 1
                        else:
                            assert reader_id not in reader_ids, "reader identity reused"
                            reader_ids.add(reader_id)
                            readers[key] += 1
                        counters[operation] += 1
                    try:
                        # Deliberately yield while holding the logical window.
                        time.sleep(0)
                        if iteration % 11 == 0:
                            raise InjectedBodyError()
                    finally:
                        with monitor:
                            if operation == "delete":
                                deletes[key] -= 1
                            else:
                                readers[key] -= 1
            except ResourceBusyError:
                with monitor:
                    counters[f"blocked_{operation}"] += 1
            except InjectedBodyError:
                with monitor:
                    counters["injected_failures"] += 1

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(exercise, worker) for worker in range(workers)]
        for future in futures:
            future.result(timeout=30)
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert sum(counters[key] for key in ("read", "delete", "blocked_read", "blocked_delete")) == workers * iterations
    assert all(count == 0 for count in readers.values())
    assert all(count == 0 for count in deletes.values())
    assert counters["read"] > 0 and counters["delete"] > 0
    assert counters["injected_failures"] > 0
    for key in keys:
        assert registry.readers(key) == {}
        assert registry.job_ids(key) == []
        with registry.begin_delete(key):
            pass
        with registry.reference(key, "after-stress"):
            pass
    return {"elapsed_ms": elapsed_ms, **counters}


def main():
    config = {"seed": 7, "workers": 8, "iterations": 250, "genomes": 4, "samples": 25}
    results = [
        run_sample(
            seed=config["seed"] + sample,
            workers=config["workers"],
            iterations=config["iterations"],
            genomes=config["genomes"],
        )
        for sample in range(config["samples"])
    ]
    times = sorted(result["elapsed_ms"] for result in results)
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "config": config,
                "config_sha256": hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest(),
                "attempts": config["workers"] * config["iterations"] * config["samples"],
                "p50_ms": statistics.median(times),
                "p95_ms": times[23],
                "totals": {key: sum(result[key] for result in results) for key in results[0] if key != "elapsed_ms"},
                "invariants": "no read/delete or delete/delete overlap; unique reader IDs; no retained references",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
