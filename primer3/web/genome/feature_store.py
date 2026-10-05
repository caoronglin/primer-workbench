"""On-disk per-sequence partitions for large genome annotations.

Feature uploads are parsed once, then partitioned by sequence ID so coordinate
queries never need to deserialize a whole GFF/CDS payload. The legacy JSON
payload remains the compatibility source and can be migrated lazily.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import uuid
from collections import OrderedDict
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

PARTITION_VERSION = 1
MAX_OPEN_PARTITIONS = 256


def feature_type_of(feature: dict[str, Any]) -> str:
    """The annotation type as written, never normalized.

    The type catalog reports the original spelling so the UI can offer the real
    types present in this annotation instead of a guess.
    """
    for key in ("type", "feature_type", "source"):
        value = feature.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _partition_name(seqid: str) -> str:
    return hashlib.sha256(seqid.encode("utf-8")).hexdigest() + ".json"


def _read_chunks(handle, chunk_size: int = 1024 * 1024) -> Iterator[str]:
    while True:
        chunk = handle.read(chunk_size)
        if not chunk:
            return
        yield chunk


def iter_feature_json(path: Path) -> Iterator[dict[str, Any]]:
    """Stream feature objects from {"features": [...]} or a bare JSON list."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        buffer = ""
        chunks = iter(_read_chunks(handle))
        eof = False
        started = False

        while True:
            if not started:
                while "[" not in buffer:
                    try:
                        buffer += next(chunks)
                    except StopIteration:
                        return
                buffer = buffer[buffer.index("[") + 1 :]
                started = True

            buffer = buffer.lstrip()
            if not buffer:
                if eof:
                    return
                try:
                    buffer += next(chunks)
                except StopIteration:
                    eof = True
                continue
            if buffer[0] == "]":
                return
            if buffer[0] == ",":
                buffer = buffer[1:]
                continue

            while True:
                try:
                    item, consumed = decoder.raw_decode(buffer)
                    break
                except json.JSONDecodeError:
                    if eof:
                        raise ValueError(f"Invalid feature JSON: {path}")
                    try:
                        buffer += next(chunks)
                    except StopIteration:
                        eof = True
            if not isinstance(item, dict):
                raise ValueError(f"Feature entry must be an object: {path}")
            yield item
            buffer = buffer[consumed:]


def _write_partitions(partition_dir: Path, features: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Write compact JSON arrays without grouping all features in memory."""
    parent = partition_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=partition_dir.name + ".", dir=parent))
    handles: OrderedDict[str, Any] = OrderedDict()
    manifest_seqids: dict[str, str] = {}
    counts: dict[str, int] = {}
    # P2-h: the type histogram is a by-product of this single pass, so the
    # catalog never has to read the records back. Memory is bounded by the
    # number of distinct types per sequence, which the annotation itself bounds.
    type_counts: dict[str, dict[str, int]] = {}
    total_types: dict[str, int] = {}
    total = 0
    try:
        for feature in features:
            seqid = str(feature.get("seqid", ""))
            if not seqid:
                continue
            if seqid not in manifest_seqids:
                filename = _partition_name(seqid)
                handle = (temp_dir / filename).open("w", encoding="utf-8")
                handle.write("[\n")
                manifest_seqids[seqid] = filename
                counts[seqid] = 0
            elif seqid not in handles:
                handle = (temp_dir / manifest_seqids[seqid]).open("a", encoding="utf-8")
            else:
                handle = handles.pop(seqid)
                handles[seqid] = handle
            if seqid not in handles:
                handles[seqid] = handle
            while len(handles) > MAX_OPEN_PARTITIONS:
                _, evicted = handles.popitem(last=False)
                evicted.close()
            handle = handles[seqid]
            if counts[seqid]:
                handle.write(",\n")
            json.dump(feature, handle, ensure_ascii=False, separators=(",", ":"))
            counts[seqid] += 1
            feature_type = feature_type_of(feature)
            if feature_type:
                per_seqid = type_counts.setdefault(seqid, {})
                per_seqid[feature_type] = per_seqid.get(feature_type, 0) + 1
                total_types[feature_type] = total_types.get(feature_type, 0) + 1
            total += 1
        for seqid, filename in manifest_seqids.items():
            handle = handles.pop(seqid, None)
            if handle is None:
                handle = (temp_dir / filename).open("a", encoding="utf-8")
            handle.write("\n]\n")
            handle.close()
        manifest = {
            "version": PARTITION_VERSION,
            "generation": uuid.uuid4().hex,
            "feature_count": total,
            "seqids": {seqid: {"file": filename, "count": counts[seqid]} for seqid, filename in manifest_seqids.items()},
            "type_counts": type_counts,
            "types": total_types,
        }
        with (temp_dir / "manifest.json").open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
        if partition_dir.exists():
            shutil.rmtree(partition_dir)
        temp_dir.rename(partition_dir)
        return manifest
    except Exception:
        for handle in handles.values():
            try:
                handle.close()
            except Exception:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def write_feature_partitions(partition_dir: Path, features: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Partition a feature iterable by sequence ID."""
    return _write_partitions(partition_dir, features)


def write_feature_store(
    partition_dir: Path,
    source_path: Path,
    features: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Atomically write legacy JSON and partitions while consuming features once."""
    source_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=source_path.parent,
        prefix=source_path.name + ".",
        suffix=".tmp",
        delete=False,
    ) as handle:
        temp_source = Path(handle.name)
        handle.write('{"features":[')
        first = True

        def persisted_features() -> Iterator[dict[str, Any]]:
            nonlocal first
            for feature in features:
                if not first:
                    handle.write(",")
                json.dump(feature, handle, ensure_ascii=False, separators=(",", ":"))
                first = False
                yield feature

        try:
            manifest = _write_partitions(partition_dir, persisted_features())
            handle.write("]}")
            handle.flush()
        except Exception:
            temp_source.unlink(missing_ok=True)
            raise
    temp_source.replace(source_path)
    return manifest


def build_feature_partitions_from_json(partition_dir: Path, source_path: Path) -> dict[str, Any]:
    """Lazily migrate a legacy monolithic feature JSON file."""
    return _write_partitions(partition_dir, iter_feature_json(source_path))


def load_feature_partition(partition_dir: Path, seqid: str) -> list[dict[str, Any]]:
    """Load only one sequence partition; missing IDs return an empty list."""
    manifest_path = partition_dir / "manifest.json"
    if not manifest_path.exists():
        return []
    with manifest_path.open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    entry = manifest.get("seqids", {}).get(seqid)
    if not entry:
        return []
    path = partition_dir / entry["file"]
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, list) else []


def iter_feature_partition(partition_dir: Path, seqid: str) -> Iterator[dict[str, Any]]:
    """Stream features from one sequence partition without loading the whole list."""
    manifest_path = partition_dir / "manifest.json"
    if not manifest_path.exists():
        return
    with manifest_path.open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    entry = manifest.get("seqids", {}).get(seqid)
    if not entry:
        return
    path = partition_dir / entry["file"]
    if not path.exists():
        return
    yield from iter_feature_json(path)


def partition_manifest_exists(partition_dir: Path) -> bool:
    return (partition_dir / "manifest.json").exists()


def partition_store_generation(partition_dir: Path) -> str | None:
    """Return the immutable store generation used to invalidate process-local caches."""
    manifest_path = partition_dir / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        with manifest_path.open(encoding="utf-8") as handle:
            generation = json.load(handle).get("generation")
        if generation:
            return str(generation)
        stat = manifest_path.stat()
    except (OSError, ValueError, TypeError):
        return None
    return f"legacy:{stat.st_mtime_ns}:{stat.st_size}"


def load_partition_manifest(partition_dir: Path) -> dict[str, Any]:
    """Read one partition manifest without touching any annotation record."""
    manifest_path = partition_dir / "manifest.json"
    if not manifest_path.exists():
        return {}
    try:
        with manifest_path.open(encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError):
        return {}
    return manifest if isinstance(manifest, dict) else {}


def partition_feature_count(partition_dir: Path) -> int | None:
    """Read a partition manifest count without loading annotation records."""
    manifest_path = partition_dir / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        with manifest_path.open(encoding="utf-8") as handle:
            feature_count = json.load(handle).get("feature_count")
        count = int(feature_count)
    except (OSError, ValueError, TypeError):
        return None
    return count if count >= 0 else None
