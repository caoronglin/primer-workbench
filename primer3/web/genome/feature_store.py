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


def _window_index_name(seqid: str) -> str:
    return hashlib.sha256(seqid.encode("utf-8")).hexdigest() + ".idx"


def _feature_bounds(feature: dict[str, Any]) -> tuple[int, int]:
    try:
        return int(feature.get("start", 0)), int(feature.get("end", 0))
    except (TypeError, ValueError):
        return 0, 0


def window_index_path(partition_dir: Path, seqid: str) -> Path:
    """Byte-offset index for one sequence partition (JSON array of entries)."""
    return partition_dir / "window_index" / _window_index_name(seqid)


def _read_chunks(handle, chunk_size: int = 1024 * 1024) -> Iterator[str]:
    while True:
        chunk = handle.read(chunk_size)
        if not chunk:
            return
        yield chunk


class _NotCompactFormatError(Exception):
    """Internal marker: the file is valid JSON but not the compact per-line writer layout."""


def _iter_compact_feature_lines(path: Path) -> Iterator[dict[str, Any]]:
    """Fast path for the compact ``{"features":[`` writer layout (one object per line)."""
    in_array = False
    # Each record is already stripped. Reuse a local decoder and skip loads'
    # dispatch and whitespace scans, but still reject trailing JSON/garbage.
    decode = json.JSONDecoder().raw_decode
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stripped = line.strip()
            if not in_array:
                index = stripped.find("[")
                if index < 0:
                    continue
                in_array = True
                stripped = stripped[index + 1 :].strip()
                if not stripped:
                    continue
            if not stripped:
                continue
            if stripped.startswith("]"):
                return
            if stripped.endswith(","):
                stripped = stripped[:-1].strip()
            if not stripped:
                continue
            if not (stripped.startswith("{") and stripped.endswith("}")):
                raise _NotCompactFormatError
            try:
                item, consumed = decode(stripped)
                if consumed != len(stripped):
                    raise _NotCompactFormatError
            except ValueError as exc:
                raise _NotCompactFormatError from exc
            if not isinstance(item, dict):
                raise ValueError(f"Feature entry must be an object: {path}")
            yield item


def _iter_feature_json_generic(path: Path) -> Iterator[dict[str, Any]]:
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


def iter_feature_json(path: Path) -> Iterator[dict[str, Any]]:
    """Stream feature objects from {"features": [...]} or a bare JSON list.

    Files written by this module hold one compact JSON object per line, so the
    fast path decodes them with the C JSON decoder line by line instead of the
    character-buffer scanner (which is ~10x slower for million-record GFF
    payloads). Arbitrary/pretty-printed JSON falls back to the generic scanner.
    """
    yielded = False
    try:
        for item in _iter_compact_feature_lines(path):
            yielded = True
            yield item
        return
    except _NotCompactFormatError:
        if yielded:
            raise ValueError(f"Invalid feature JSON: {path}")
    yield from _iter_feature_json_generic(path)


def _write_partitions(partition_dir: Path, features: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Write compact JSON arrays without grouping all features in memory."""
    parent = partition_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=partition_dir.name + ".", dir=parent))
    index_dir = temp_dir / "window_index"
    handles: OrderedDict[str, Any] = OrderedDict()
    index_handles: OrderedDict[str, Any] = OrderedDict()
    manifest_seqids: dict[str, str] = {}
    counts: dict[str, int] = {}
    index_counts: dict[str, int] = {}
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
                handle = (temp_dir / filename).open("wb")
                handle.write(b"[\n")
                index_dir.mkdir(parents=True, exist_ok=True)
                index_handle = (index_dir / _window_index_name(seqid)).open("wb")
                index_handle.write(b"[\n")
                manifest_seqids[seqid] = filename
                counts[seqid] = 0
                index_counts[seqid] = 0
                handles[seqid] = handle
                index_handles[seqid] = index_handle
            else:
                handle = handles.pop(seqid, None)
                if handle is None:
                    handle = (temp_dir / manifest_seqids[seqid]).open("ab")
                handles[seqid] = handle
                index_handle = index_handles.pop(seqid, None)
                if index_handle is None:
                    index_handle = (index_dir / _window_index_name(seqid)).open("ab")
                index_handles[seqid] = index_handle
            while len(handles) > MAX_OPEN_PARTITIONS:
                _, evicted = handles.popitem(last=False)
                evicted.close()
            while len(index_handles) > MAX_OPEN_PARTITIONS:
                _, evicted_index = index_handles.popitem(last=False)
                evicted_index.close()
            handle = handles[seqid]
            index_handle = index_handles[seqid]
            if counts[seqid]:
                handle.write(b",\n")
            payload = json.dumps(feature, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            feature_offset = handle.tell()
            handle.write(payload)
            feature_length = len(payload)
            start, end = _feature_bounds(feature)
            if index_counts[seqid]:
                index_handle.write(b",")
            index_handle.write(
                json.dumps([start, end, feature_offset, feature_length]).encode("utf-8")
            )
            index_counts[seqid] += 1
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
                handle = (temp_dir / filename).open("ab")
            handle.write(b"\n]\n")
            handle.close()
            index_handle = index_handles.pop(seqid, None)
            if index_handle is None:
                index_handle = (index_dir / _window_index_name(seqid)).open("ab")
            index_handle.write(b"\n]\n")
            index_handle.close()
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
        for handle in index_handles.values():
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


def load_window_index(partition_dir: Path, seqid: str) -> list[list[int]] | None:
    """Load a sequence's byte-offset index, or None when it has not been built."""
    path = window_index_path(partition_dir, seqid)
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8") as handle:
            entries = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(entries, list):
        return None
    return [entry for entry in entries if isinstance(entry, list) and len(entry) == 4]


def build_window_index_from_partition(partition_dir: Path, seqid: str) -> list[list[int]] | None:
    """Build the byte-offset index by scanning an existing legacy partition file once.

    The partition writer emits one compact JSON object per line, so an index entry
    can be recovered without a second parse of the whole feature payload per
    query. The index is published atomically inside ``window_index/``; a missing
    or malformed partition manifests as ``None`` so callers can fall back to the
    full-partition path.
    """
    manifest = load_partition_manifest(partition_dir)
    entry = (manifest.get("seqids") or {}).get(seqid)
    if not isinstance(entry, dict):
        return None
    source_path = partition_dir / str(entry.get("file") or "")
    if not source_path.is_file():
        return None
    entries: list[list[int]] = []
    try:
        offset = 0
        with source_path.open("rb") as handle:
            for line in handle:
                line_start = offset
                offset += len(line)
                stripped = line.strip()
                if not stripped or stripped in (b"[", b"]"):
                    continue
                if stripped.endswith(b","):
                    stripped = stripped[:-1].rstrip()
                if not stripped:
                    continue
                lead = len(line) - len(line.lstrip())
                feature = json.loads(stripped)
                if not isinstance(feature, dict):
                    continue
                start, end = _feature_bounds(feature)
                entries.append([start, end, line_start + lead, len(stripped)])
    except (OSError, ValueError):
        return None
    target = window_index_path(partition_dir, seqid)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, prefix=target.name + ".", suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(entries, handle, ensure_ascii=False, separators=(",", ":"))
        temporary.replace(target)
    except OSError:
        return None
    return entries


def read_window_features(
    partition_dir: Path,
    seqid: str,
    entries: list[list[int]],
    start: int,
    end: int,
) -> list[dict[str, Any]]:
    """Read only the features whose recorded span overlaps ``[start, end]``.

    Entries carry the exact byte range of the compact JSON object inside the
    partition file, so a window query touches a handful of bytes instead of
    deserializing the whole sequence partition.
    """
    manifest = load_partition_manifest(partition_dir)
    entry = (manifest.get("seqids") or {}).get(seqid)
    if not isinstance(entry, dict):
        return []
    source_path = partition_dir / str(entry.get("file") or "")
    if not source_path.is_file():
        return []
    features: list[dict[str, Any]] = []
    with source_path.open("rb") as handle:
        for feature_start, feature_end, offset, length in entries:
            # Same inclusive overlap the full-partition predicate applies.
            if feature_end < start or feature_start > end:
                continue
            handle.seek(offset)
            payload = handle.read(length)
            feature = json.loads(payload)
            if isinstance(feature, dict):
                features.append(feature)
    return features


def type_histogram_path(partition_dir: Path, seqid: str | None = None) -> Path:
    """Sidecar catalog for legacy stores published before the type histogram existed."""
    if seqid is None:
        return partition_dir / "type_histogram.json"
    return partition_dir / "type_histogram" / (_partition_name(seqid).replace(".json", ".hist.json"))


def load_type_histogram(partition_dir: Path, seqid: str | None = None) -> dict[str, Any] | None:
    """Load a complete histogram, or the one-sequence partial used by window-scoped catalogs."""
    candidates = [type_histogram_path(partition_dir, seqid)]
    if seqid is not None:
        candidates.append(type_histogram_path(partition_dir))
    for path in candidates:
        if not path.exists():
            continue
        try:
            with path.open(encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("type_counts"), dict):
            continue
        if seqid is None and data.get("complete") is not True:
            continue
        if seqid is not None and seqid not in data["type_counts"] and data.get("complete") is not True:
            continue
        return data
    return None


def _count_partition_types(partition_dir: Path, seqid: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for feature in load_feature_partition(partition_dir, seqid):
        feature_type = feature_type_of(feature)
        if feature_type:
            counts[feature_type] = counts.get(feature_type, 0) + 1
    return counts


def build_type_histogram(partition_dir: Path, seqid: str | None = None) -> dict[str, Any] | None:
    """Count types for a legacy store by loading its partitions once.

    A sequence-scoped request builds only that partition and records a partial
    sidecar; a whole-track request builds every partition and marks the sidecar
    complete so partial counts can never be presented as a whole-track catalog.
    """
    manifest = load_partition_manifest(partition_dir)
    if not manifest or not isinstance(manifest.get("seqids"), dict):
        return None
    if seqid is not None:
        targets = [seqid] if seqid in manifest["seqids"] else []
    else:
        targets = list(manifest["seqids"])
    type_counts: dict[str, dict[str, int]] = {}
    types: dict[str, int] = {}
    try:
        for target in targets:
            # Reuse a partial sidecar when a sequence-scoped call already counted
            # this partition; a whole-track build then only scans the sequences
            # the user has not visited yet.
            partial = load_type_histogram(partition_dir, target) if seqid is None else None
            if partial is not None and isinstance(partial.get("type_counts", {}).get(target), dict):
                per_seqid = partial["type_counts"][target]
            else:
                per_seqid = _count_partition_types(partition_dir, target)
            type_counts[target] = per_seqid
            for feature_type, value in per_seqid.items():
                types[feature_type] = types.get(feature_type, 0) + value
    except (OSError, ValueError):
        return None
    histogram = {
        "version": 1,
        "generation": manifest.get("generation"),
        "complete": seqid is None,
        "types": types,
        "type_counts": type_counts,
    }
    target_path = type_histogram_path(partition_dir, seqid)
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target_path.parent, prefix=target_path.name + ".", suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(histogram, handle, ensure_ascii=False)
        temporary.replace(target_path)
    except OSError:
        return None
    return histogram


def iter_feature_store(partition_dir: Path, source_path: Path) -> Iterator[dict[str, Any]]:
    """Stream a whole genome's features through its per-sequence partitions when present.

    The legacy monolithic JSON file keeps every feature on one line, which forces
    the generic character scanner to move a multi-megabyte buffer per record. The
    partition files are line-oriented, so streaming them is ~10x faster and keeps
    memory bounded. Falls back to the monolithic payload when no manifest exists.
    """
    seqids = load_partition_manifest(partition_dir).get("seqids")
    if isinstance(seqids, dict) and seqids:
        for seqid in seqids:
            yield from iter_feature_partition(partition_dir, seqid)
        return
    yield from iter_feature_json(source_path)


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
