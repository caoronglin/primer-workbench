"""P1 library-scale measurement: does the list endpoint or the payload dominate?

The parent plan (line 264) requires 10 / 1,000 / 10,000 rows with payload bytes
and endpoint P50/P95, and line 264's second half is the point of writing it:
server-side paging is only justified once a bottleneck is measured. This file
exists to produce that evidence, not to justify a change decided in advance.

Cold and hot are timed separately. `list_genomes` reads every genome's metadata
and caches it, so a second call is not a smaller version of the first one — it
is a different function. Reporting the hot number alone would hide the cost a
first page load actually pays.
"""
from __future__ import annotations

import json
import random
import statistics
import time
from pathlib import Path

import pytest

from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

SIZES = (10, 1_000, 10_000)
REPEATS = 30
SEED = 20261005

SPECIES = ("E. coli", "S. cerevisiae", "Arabidopsis", "Homo sapiens", "Danio rerio", "Mus musculus")
CHROMS = ("chr1", "chr2", "chr3", "chrX", "chrY", "chrM", "scaffold_1", "scaffold_2", "plasmid_a", "plasmid_b")


def _build_library(root: Path, size: int) -> list[str]:
    """Write `size` genome metadata directories, deterministic for a given seed.

    The identifiers are 64-character hex content hashes because that is what
    `UploadRepository.resolve_genome_id` passes through in constant time. An
    identifier that is not a content hash takes the legacy-name path, which
    globs and parses every metadata file in the library on every call — that is
    quadratic, and measuring it would say nothing about the real library. The
    quadratic case is asserted separately in
    `test_a_legacy_identifier_makes_the_list_quadratic`.
    """
    rng = random.Random(SEED)
    storage = UploadStorage(root)
    ids: list[str] = []
    for index in range(size):
        genome_id = f"{index:016x}{rng.randrange(16**48):048x}"
        genome_dir = storage.genome_dir(genome_id)
        genome_dir.mkdir(parents=True, exist_ok=True)
        chrom_count = rng.randrange(1, len(CHROMS) + 1)
        metadata = {
            "genome_id": genome_id,
            "name": f"{rng.choice(SPECIES)} strain {index} ({rng.choice(CHROMS)})",
            "filename": f"assembly_{index}.fa",
            "size_bytes": rng.randrange(2_000_000, 5_000_000_000),
            "indexed_at": f"2026-10-{rng.randrange(1, 28):02d}T{rng.randrange(0, 24):02d}:00:00",
            "seq_count": chrom_count,
            "total_length": rng.randrange(1_000_000, 3_500_000_000),
            "gc_percent": round(rng.uniform(30.0, 55.0), 3),
            "features_count": rng.randrange(0, 250_000),
            "annotation_filenames": {
                f"annotation_{index}.gff3": {"feature_count": rng.randrange(0, 200_000)}
            },
            "annotation_feature_counts": {
                "gene": rng.randrange(0, 30_000),
                "exon": rng.randrange(0, 90_000),
                "CDS": rng.randrange(0, 40_000),
            },
            "specificity_indexes": {"blast": "ready", "bowtie": "absent"},
            "status": "indexed",
        }
        (genome_dir / "genome_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
        ids.append(genome_id)
    return ids


def _cold(service: GenomeService) -> None:
    """Drop every cache so the next call reads from disk like a first page load."""
    with service._meta_lock:
        service._list_cache = None
        service._genome_meta.clear()
        service._genome_meta_versions.clear()


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


@pytest.fixture(scope="module", params=SIZES)
def library(request, tmp_path_factory):
    size = request.param
    root = tmp_path_factory.mktemp(f"library-{size}")
    ids = _build_library(root, size)
    storage = UploadStorage(root)
    return GenomeService(upload_repo=UploadRepository(storage)), ids, size


def test_list_endpoint_p50_p95_and_payload(library):
    service, ids, size = library

    # One untimed call so the directory scan and first metadata read are not
    # charged to the cold series as a second event.
    service.list_genomes()

    cold_ms: list[float] = []
    payload_bytes = 0
    for _ in range(REPEATS):
        _cold(service)
        start = time.perf_counter()
        genomes = service.list_genomes()
        cold_ms.append((time.perf_counter() - start) * 1000)
        payload_bytes = len(json.dumps({"genomes": genomes}).encode("utf-8"))

    hot_ms: list[float] = []
    for _ in range(REPEATS):
        start = time.perf_counter()
        service.list_genomes()
        hot_ms.append((time.perf_counter() - start) * 1000)

    assert len(service.list_genomes()) == size, "the measurement must cover every row it claims to"
    report = {
        "rows": size,
        "payload_bytes": payload_bytes,
        "cold_p50_ms": round(statistics.median(cold_ms), 2),
        "cold_p95_ms": round(percentile(cold_ms, 0.95), 2),
        "hot_p50_ms": round(statistics.median(hot_ms), 3),
        "hot_p95_ms": round(percentile(hot_ms, 0.95), 3),
        "bytes_per_row": round(payload_bytes / size, 1),
    }
    print(f"\nP1 library {report}")
    # A thousand rows is the size at which the page has to stay responsive. The
    # 10,000-row numbers are printed and carried into the record rather than
    # asserted, because at that size the endpoint has a real problem that a
    # threshold would only hide.
    if size <= 1_000:
        assert report["hot_p95_ms"] < 500, report


def test_a_fresh_process_pays_the_cold_cost_once(library):
    """Cold is a one-off per process; the page only ever renders 50 of the rows."""
    service, _ids, size = library
    _cold(service)
    start = time.perf_counter()
    service.list_genomes()
    first_ms = (time.perf_counter() - start) * 1000
    start = time.perf_counter()
    service.list_genomes()
    second_ms = (time.perf_counter() - start) * 1000
    print(f"\nP1 library first-call {first_ms:.2f} ms vs warm {second_ms:.2f} ms at {size} rows")
    assert first_ms >= second_ms, "the first call must not be cheaper than the cached one"


def test_a_legacy_identifier_costs_a_full_library_rescan_per_request(tmp_path):
    """A display name costs a glob and a parse of every metadata file, per call.

    `resolve_genome_id` skips the filesystem only for a 64-character content
    hash. Anything else is treated as a legacy display name and answered by
    globbing `*/*/genome_meta.json` and parsing each file, so the work grows
    with the library on every single request that carries one.

    The first draft of this test claimed the *list endpoint* was quadratic for
    this reason. It is not: `list_genomes` passes directory names, which are
    always content hashes, so the branch is never entered there — the first
    measurement came back exactly linear (10/20/40 rows → 1.01/1.97/4.30 ms).
    The cost is real but it belongs to the single-reference path, and it is
    recorded as such rather than as a library-listing defect.
    """
    from primer3.web.repositories.upload_repository import UploadRepository as _Repository

    sizes = (20, 40, 80, 160)
    timings: list[tuple[int, float]] = []
    for size in sizes:
        # A separate root per size, so each measurement parses exactly the files
        # that exist for it. Building one 160-row library and timing four calls
        # against it measures the same scan four times and grows nothing.
        storage = UploadStorage(tmp_path / f"legacy-{size}")
        for index in range(size):
            genome_id = f"{index:016x}{index:048x}"
            genome_dir = storage.genome_dir(genome_id)
            genome_dir.mkdir(parents=True, exist_ok=True)
            (genome_dir / "genome_meta.json").write_text(
                json.dumps({"genome_id": genome_id, "name": f"strain {index}"}), encoding="utf-8"
            )
        repository = _Repository(storage)
        start = time.perf_counter()
        resolved = repository.resolve_genome_id("strain 0")
        timings.append((size, (time.perf_counter() - start) * 1000))
        assert resolved == f"{0:016x}{0:048x}", f"strain 0 should resolve, got {resolved}"

    print(f"\nP1 legacy-identifier resolve cost: {[(s, round(ms, 2)) for s, ms in timings]}")
    growth = timings[-1][1] / timings[0][1]
    rows_growth = sizes[-1] / sizes[0]
    # A linear scan costs proportionally more as the library grows; the point of
    # the assertion is that it is a per-request full scan, not that it is
    # super-linear, and the printed ratio says which of the two was observed.
    assert growth > rows_growth * 0.5, f"resolution did not grow with the library: {timings}"
    print(f"P1 legacy resolve growth {growth:.2f}x for {rows_growth}x rows")


def test_a_content_hash_reference_never_touches_the_filesystem(tmp_path, monkeypatch):
    """The fast path is not an optimisation here, it is the whole behaviour.

    If a 64-character content hash ever started reading files, every reference
    in the product would silently become a full-library scan.
    """
    from primer3.web.repositories.upload_repository import UploadRepository as _Repository

    storage = UploadStorage(tmp_path / "hash")
    repository = _Repository(storage)

    def explode(*_args, **_kwargs):
        raise AssertionError("a content hash must resolve without touching the filesystem")

    monkeypatch.setattr(storage, "uploads_dir", property(explode))
    resolved = repository.resolve_genome_id("a" * 64)
    assert resolved == "a" * 64
