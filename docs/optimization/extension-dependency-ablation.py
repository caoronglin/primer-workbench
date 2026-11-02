"""Isolated design experiments; not imported by the Workbench application."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import random
import socket
import statistics
import time
import tracemalloc


def deny_network(*args, **kwargs):
    raise AssertionError("Network access during offline ablation")


socket.create_connection = deny_network
socket.socket.connect = deny_network
socket.socket.connect_ex = deny_network

started = time.perf_counter()
import numpy as np  # noqa: E402
from Bio.Restriction import AllEnzymes, ApoI, EcoRI, RestrictionBatch  # noqa: E402
from Bio.Seq import Seq  # noqa: E402
from dnachisel import (  # noqa: E402
    AvoidPattern,
    CodonOptimize,
    DnaOptimizationProblem,
    EnforceTranslation,
    HomopolymerPattern,
)

IMPORT_MS = (time.perf_counter() - started) * 1000


def summary(times):
    return {"n": len(times), "p50_ms": statistics.median(times),
            "p95_ms": max(times), "p95_method": "nearest-rank"}


def cut_oracle(sequence, circular=False):
    length = len(sequence)
    extended = sequence + sequence[:5] if circular else sequence
    return sorted((i + 1) % length if circular else i + 1
                  for i in range(length) if extended[i:i + 6] == "GAATTC")


def longest_run(sequence):
    longest = current = 0
    previous = None
    for base in sequence:
        current = current + 1 if base == previous else 1
        longest = max(longest, current)
        previous = base
    return longest


def restriction_experiment():
    checks = []
    for sequence, circular in [("GAATTC", False), ("GAATTCAAAAGAATTC", False),
                               ("TTCAAAAAAGAA", True), ("ACGT" * 4, True)]:
        actual = sorted((p - 1) % len(sequence) if circular else p - 1
                        for p in EcoRI.search(Seq(sequence), linear=not circular))
        expected = cut_oracle(sequence, circular)
        assert actual == expected, (sequence, actual, expected)
        checks.append({"sequence": sequence, "circular": circular, "cuts_0based": actual})
    unknown = next(enzyme for enzyme in sorted(AllEnzymes, key=str) if enzyme.fst5 is None)
    checks.append({"unknown_cut_enzyme": str(unknown), "state": "unavailable"})
    rng = random.Random(20261002)
    sequence = "".join(rng.choice("ACGT") for _ in range(5000))
    results = {}
    for name, enzymes in [("selected_3", RestrictionBatch(["EcoRI", "BamHI", "HindIII"])),
                          ("all_enzymes", AllEnzymes)]:
        durations = []
        tracemalloc.start()
        for _ in range(5):
            # A fresh batch prevents reuse of equality-based search-result caches.
            batch = RestrictionBatch(enzymes)
            started = time.perf_counter()
            batch.search(Seq(sequence), linear=False)
            durations.append((time.perf_counter() - started) * 1000)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        results[name] = {**summary(durations), "enzyme_count": len(enzymes),
                         "python_tracemalloc_peak_bytes": peak}
    return {"oracle_checks": checks, "sequence_bp": len(sequence),
            "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(), "variants": results}


def circular_experiment():
    rng = random.Random(20261002)
    sequence = "".join(rng.choice("ACGT") for _ in range(41))
    length = len(sequence)
    checks = missing_rotation_failures = unsplit_failures = 0
    for a, b in [(2, 10), (36, 5), (0, 1), (40, 0)]:
        kept = length - ((b - a) % length)
        backbone = (sequence[b:] + sequence[:b])[:kept]
        for start in range(kept):
            for end in range(start + 1, kept + 1):
                size = end - start
                original_start = (b + start) % length
                segments = ([(original_start, original_start + size)]
                            if original_start + size <= length else
                            [(original_start, length), (0, original_start + size - length)])
                restored = "".join(sequence[s:e] for s, e in segments)
                assert restored == backbone[start:end]
                assert sum(e - s for s, e in segments) == size
                checks += 1
                missing_rotation_failures += sequence[start:end] != backbone[start:end]
                unsplit_failures += sequence[original_start:original_start + size] != backbone[start:end]
    assert missing_rotation_failures > 0 and unsplit_failures > 0
    return {"scope": "pure deletion rotation/segment mapping; no outward Primer3 design",
            "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(),
            "cases": [[2, 10], [36, 5], [0, 1], [40, 0]],
            "interval_checks": checks, "correct_mapping_failures": 0,
            "without_rotation_failures": missing_rotation_failures,
            "without_split_failures": unsplit_failures}


def optimization_experiment():
    dna = "ATG" + "GAATTC" * 20 + "AAAAAA" * 20 + "GGCCCC" * 20
    protein = str(Seq(dna).translate())
    variants = {}
    for name, enzyme, homopolymer in [("codon_only", False, False),
                                      ("codon_and_enzyme", True, False),
                                      ("codon_enzyme_homopolymer", True, True)]:
        durations, records = [], []
        for seed in range(5):
            np.random.seed(seed)
            constraints = [EnforceTranslation()]
            if enzyme:
                constraints.append(AvoidPattern("ApoI_site"))
            if homopolymer:
                constraints.extend(AvoidPattern(HomopolymerPattern(base, 6)) for base in "ACGT")
            problem = DnaOptimizationProblem(dna, constraints=constraints,
                                            objectives=[CodonOptimize(species="e_coli")], logger=None)
            started = time.perf_counter()
            problem.resolve_constraints()
            problem.optimize()
            durations.append((time.perf_counter() - started) * 1000)
            sequence = problem.sequence
            assert str(Seq(sequence).translate()) == protein
            assert problem.all_constraints_pass()
            count = len(ApoI.search(Seq(sequence)))
            assert count == (0 if enzyme else 20)
            assert longest_run(sequence) == (5 if homopolymer else 120)
            if homopolymer:
                assert longest_run(sequence) < 6
            records.append({"seed": seed, "translation_preserved": True, "constraints_pass": True,
                            "apoi_cut_count": count, "ecori_cut_count": len(EcoRI.search(Seq(sequence))), "longest_homopolymer": longest_run(sequence),
                            "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest()})
        variants[name] = {**summary(durations), "outcomes": records}
    return {"input_bp": len(dna), "input_sha256": hashlib.sha256(dna.encode()).hexdigest(),
            "input_ecori_cut_count": len(EcoRI.search(Seq(dna))),
            "input_longest_homopolymer": longest_run(dna), "variants": variants}


if __name__ == "__main__":
    print(json.dumps({"platform": platform.platform(), "python": platform.python_version(),
                      "versions": {p: importlib.metadata.version(p) for p in
                                   ["biopython", "dnachisel", "numpy", "python-codon-tables"]},
                      "network": "socket connect blocked throughout import and experiments",
                      "combined_import_ms_single_observation": IMPORT_MS,
                      "circular_mapping": circular_experiment(),
                      "restriction": restriction_experiment(),
                      "optimization": optimization_experiment()}, indent=2))
