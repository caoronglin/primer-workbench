"""BGZF (blocked gzip) parsing, block indexing, and in-place random access.

BGZF is an ordinary gzip stream split into independent members of at most
65536 bytes each.  Every member carries a ``BC`` extra subfield whose 16-bit
``BSIZE`` field holds ``member_size - 1``; that makes the members independently
locatable, so a base range can be read by decompressing only the blocks that
cover it.  This module deliberately never materialises the whole stream:

* ``build_block_index`` walks member headers and reads each member's ``ISIZE``
  trailer (26 bytes per block); it does not decompress.  The resulting index is
  stored in two ``array('q')`` offset arrays (16 bytes per block).
* ``BgzfReader`` keeps at most one decompressed block (<= 64 KiB) plus the
  line/read buffer actually requested, so peak memory is a small constant
  number of blocks rather than the expanded file size.

``ISIZE`` is **not** covered by a member's CRC32, so a block table built from
trailers alone cannot be trusted: an in-place edit of one trailer (bit rot,
``cp -p``, ``rsync -t``) shifts the cumulative uncompressed offsets of every
later member while the per-block CRC still validates for those members.  Every
read path therefore builds its table with ``verify=True``: each member is
decompressed once (O(1) memory, sequentially) so gzip's own CRC32/``ISIZE``
checks and an explicit length comparison reject a lying trailer before any
random access can rely on the accumulated offsets.

The standard 28-byte EOF marker block is treated as a normal (empty) block and
is therefore tolerated but not required: files whose marker was stripped still
index and read correctly, while a header that merely *looks* like BGZF but
violates the layout raises :class:`BgzfFormatError` so callers can fall back to
whole-stream expansion.
"""
from __future__ import annotations

import gzip
import hashlib
import tempfile
import threading
import zlib
from array import array
from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..errors import FileTooLargeError, ValidationError
from ..settings import get_settings

__all__ = [
    "BGZF_EOF",
    "MIN_RATIO_SAMPLE_BYTES",
    "BgzfBlockIndex",
    "BgzfFormatError",
    "BgzfIntegrityError",
    "BgzfReader",
    "build_block_index",
    "clear_index_cache",
    "enforce_expansion_budget",
    "is_bgzf",
    "is_bgzf_bytes",
    "plain_fasta_for_tools",
    "verified_payload_sha256",
]

# Standard BGZF end-of-file marker: a 28-byte empty member (BSIZE=27).
BGZF_EOF = bytes.fromhex("1f8b08040000000000ff0600424302001b0003000000000000000000")

# Smallest structurally valid member: 12-byte header + 6-byte BC extra +
# 2-byte empty deflate payload + 8-byte trailer.
_MIN_BLOCK_BYTES = 28
_MAX_BLOCK_BYTES = 65536
_MAX_UNCOMPRESSED_BLOCK = 65536
_BC_EXTRA_LEN = 6

# A random-access answer must never buffer a whole "line" of a pathological
# single-line file.  Real FASTA sequence lines are 50-100 bytes; the cap is
# generous enough for any tool-produced file while keeping peak memory bounded
# (matching uploads._MAX_ANNOTATION_LINE_BYTES).
MAX_LINE_BYTES = 1024 * 1024

# Ratio guard sample floor: expanded/compressed ratios are meaningless below
# this many compressed bytes.  Fixed per-file overhead (28 bytes per BGZF
# block, a ~20-byte deflate header, CRC/ISIZE trailer) plus the fact that a
# highly repetitive *small* FASTA can exceed 100x means a small sample would
# reject legitimate files.  1 MiB compressed is the point where a >max ratio
# implies a genuinely pathological expansion (>= 200 MiB at the default
# max_compression_ratio of 200) while ordinary FASTA compresses ~3-5x.  The
# absolute ``max_expanded_size`` cap still bounds small inputs exactly, so the
# floor only disables the weaker signal, never the hard ceiling.
MIN_RATIO_SAMPLE_BYTES = 1024 * 1024

# Streaming copy chunk for :func:`plain_fasta_for_tools`: one bounded buffer
# per read, so writing the expanded FASTA never holds more than a block plus
# this chunk in memory.
_PLAIN_FASTA_CHUNK = 1024 * 1024

# Bounded cache of parsed block indexes.  The key includes size, mtime_ns,
# ctime_ns and the inode: a replaced file is re-scanned, and an *in-place* edit
# (which always advances ctime, even when a caller restores mtime, as bit rot /
# ``cp -p`` / ``rsync -t`` do) can never be served from a table verified against
# the previous bytes.  Four entries is enough for the genome(s) a single request
# touches while keeping the resident index memory tiny (a human-genome-scale
# index is ~1 MB at 16 bytes per block).
_INDEX_CACHE_MAX = 4
_INDEX_CACHE: OrderedDict[tuple[str, int, int, int, int], BgzfBlockIndex] = OrderedDict()
_INDEX_CACHE_LOCK = threading.Lock()


class BgzfFormatError(ValueError):
    """Raised when a stream that looked like BGZF does not parse as BGZF.

    Callers treat this as "not BGZF" and fall back to whole-stream gzip
    expansion; it never means the payload is unusable.
    """


class BgzfIntegrityError(BgzfFormatError):
    """Raised when a BGZF block table cannot be verified against the bytes.

    The layout parses, but at least one member's decompressed length disagrees
    with its ``ISIZE`` trailer (or the member fails gzip's CRC32/``ISIZE``
    check).  Such a payload must never be random-accessed, because the
    accumulated ``ISIZE`` offsets it would produce are shifted.  Being a
    subclass of :class:`BgzfFormatError` keeps existing "not BGZF" fallbacks
    working while letting callers report integrity specifically.
    """


class BgzfBlockIndex:
    """Compact block map for one BGZF file.

    Offsets are stored in two ``array('q')`` arrays rather than one object per
    block.  ``compressed_size``/``uncompressed_size`` are the whole-file totals
    used by the decompression-bomb guards.

    ``verified`` records whether every member was decompressed and checked
    against its ``ISIZE`` trailer (see :func:`build_block_index`), and
    ``payload_sha256`` is the digest of the compressed payload computed during
    that same pass -- the content-addressed digest uploads already use.
    """

    __slots__ = (
        "_compressed_offsets",
        "_uncompressed_offsets",
        "_payload_sha256",
        "_verified",
        "compressed_size",
        "uncompressed_size",
    )

    def __init__(
        self,
        compressed_offsets: array,
        uncompressed_offsets: array,
        compressed_size: int,
        uncompressed_size: int,
        *,
        verified: bool = False,
        payload_sha256: str | None = None,
    ) -> None:
        self._compressed_offsets = compressed_offsets
        self._uncompressed_offsets = uncompressed_offsets
        self._verified = bool(verified)
        self._payload_sha256 = payload_sha256
        self.compressed_size = compressed_size
        self.uncompressed_size = uncompressed_size

    @property
    def block_count(self) -> int:
        return len(self._compressed_offsets)

    @property
    def verified(self) -> bool:
        """Whether every member was checked against its ``ISIZE`` trailer."""
        return self._verified

    @property
    def payload_sha256(self) -> str | None:
        """SHA-256 of the compressed payload, once a verified scan computed it."""
        return self._payload_sha256

    def mark_verified(self, payload_sha256: str) -> None:
        self._verified = True
        self._payload_sha256 = payload_sha256

    def compressed_offset(self, index: int) -> int:
        return self._compressed_offsets[index]

    def uncompressed_offset(self, index: int) -> int:
        return self._uncompressed_offsets[index]

    def compressed_size_at(self, index: int) -> int:
        if index + 1 < len(self._compressed_offsets):
            return self._compressed_offsets[index + 1] - self._compressed_offsets[index]
        return self.compressed_size - self._compressed_offsets[index]

    def uncompressed_size_at(self, index: int) -> int:
        if index + 1 < len(self._uncompressed_offsets):
            return self._uncompressed_offsets[index + 1] - self._uncompressed_offsets[index]
        return self.uncompressed_size - self._uncompressed_offsets[index]

    def block_for_uncompressed_offset(self, offset: int) -> int | None:
        """Return the block index covering ``offset``, or ``None`` past EOF."""
        if offset < 0 or offset >= self.uncompressed_size:
            return None
        position = bisect_right(self._uncompressed_offsets, offset) - 1
        if position < 0:
            position = 0
        return position

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"BgzfBlockIndex(blocks={self.block_count}, "
            f"compressed={self.compressed_size}, uncompressed={self.uncompressed_size}, "
            f"verified={self._verified})"
        )


def enforce_expansion_budget(
    expanded_size: int,
    compressed_size: int | None,
    *,
    max_expanded_size: int | None = None,
    max_compression_ratio: int | None = None,
    min_ratio_sample_bytes: int | None = None,
) -> None:
    """Reject an expansion that exceeds the configured decompression budget.

    Two independent limits apply.  ``max_expanded_size`` is the hard ceiling on
    the number of decompressed bytes and raises :class:`FileTooLargeError`.
    ``max_compression_ratio`` rejects an implausible expanded/compressed ratio,
    but only once at least ``min_ratio_sample_bytes`` compressed bytes are
    available (see :data:`MIN_RATIO_SAMPLE_BYTES` for why).
    """
    if max_expanded_size is not None and expanded_size > max_expanded_size:
        raise FileTooLargeError(expanded_size, max_expanded_size)
    if max_compression_ratio is None or max_compression_ratio <= 0 or not compressed_size:
        return
    floor = MIN_RATIO_SAMPLE_BYTES if min_ratio_sample_bytes is None else min_ratio_sample_bytes
    if compressed_size < floor:
        return
    ratio = expanded_size / compressed_size
    if ratio > max_compression_ratio:
        raise ValidationError(
            f"Compressed biological upload expands {ratio:.1f}x "
            f"({expanded_size} bytes from {compressed_size} compressed bytes), above the "
            f"{max_compression_ratio}x decompression-ratio limit; refusing a possible "
            "decompression bomb.",
            details={
                "expanded_size": expanded_size,
                "compressed_size": compressed_size,
                "max_compression_ratio": max_compression_ratio,
            },
        )


def _find_bc_block_size(extra: bytes) -> int | None:
    """Return the ``BSIZE`` value of the ``BC`` subfield in a gzip FEXTRA."""
    position = 0
    while position + 4 <= len(extra):
        si1, si2 = extra[position], extra[position + 1]
        sub_len = int.from_bytes(extra[position + 2:position + 4], "little")
        payload = extra[position + 4:position + 4 + sub_len]
        if len(payload) != sub_len:
            return None
        if si1 == 0x42 and si2 == 0x43:  # 'B' 'C'
            if sub_len != 2:
                return None
            return int.from_bytes(payload, "little")
        position += 4 + sub_len
    return None


def is_bgzf_bytes(head: bytes) -> bool:
    """Return whether a file header proves the stream is a BGZF member.

    Checks the gzip magic, the ``FEXTRA`` flag, and the presence of the ``BC``
    subfield with a 2-byte payload.  A single-member gzip -- even one produced
    by ``gzip`` and merely named ``.bgz`` -- fails this test.
    """
    if len(head) < 18:
        return False
    if head[0] != 0x1F or head[1] != 0x8B or head[2] != 0x08:
        return False
    if not (head[3] & 0x04):  # FLG.FEXTRA
        return False
    extra_len = int.from_bytes(head[10:12], "little")
    if extra_len < _BC_EXTRA_LEN:
        return False
    extra = head[12:12 + extra_len]
    return _find_bc_block_size(extra) is not None


def is_bgzf(path: str | Path) -> bool:
    """Return whether ``path`` starts with a parseable BGZF member."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(18)
    except OSError:
        return False
    return is_bgzf_bytes(head)


def _cache_key(path: Path) -> tuple[str, int, int, int, int]:
    stat = path.stat()
    # ctime_ns and st_ino make the key invalidate on an *in-place* write (any
    # write advances ctime, which userspace cannot forge) as well as on a file
    # replacement; size+mtime alone could be preserved with `cp -p`/`utime`.
    return (str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)


def clear_index_cache() -> None:
    """Drop the bounded block-index cache (used by tests and after deletes)."""
    with _INDEX_CACHE_LOCK:
        _INDEX_CACHE.clear()


def _scan_block_index(path: Path) -> BgzfBlockIndex:
    """Walk BGZF member headers and trailers without decompressing anything.

    The returned table is *unverified*: it records what the trailers claim.
    Random access must not rely on it until :func:`_verify_block_members` has
    confirmed every member against the bytes.
    """
    compressed_offsets = array("q")
    uncompressed_offsets = array("q")
    uncompressed_total = 0
    compressed_total = path.stat().st_size
    offset = 0
    with open(path, "rb") as handle:
        while offset < compressed_total:
            remaining = compressed_total - offset
            if remaining < 12:
                # A trailing fragment shorter than a gzip header cannot be a
                # block.  bgzip never emits one; treat it as the tolerated
                # missing/short EOF marker instead of failing the whole file.
                break
            handle.seek(offset)
            header = handle.read(12)
            if (
                len(header) != 12
                or header[0] != 0x1F
                or header[1] != 0x8B
                or header[2] != 0x08
                or not (header[3] & 0x04)
            ):
                raise BgzfFormatError(
                    f"Invalid BGZF member header at compressed offset {offset}."
                )
            extra_len = int.from_bytes(header[10:12], "little")
            if extra_len < _BC_EXTRA_LEN:
                raise BgzfFormatError(f"Missing gzip FEXTRA at compressed offset {offset}.")
            if 12 + extra_len + 8 > remaining:
                raise BgzfFormatError(f"Truncated BGZF member header at compressed offset {offset}.")
            extra = handle.read(extra_len)
            block_size = _find_bc_block_size(extra)
            if block_size is None:
                raise BgzfFormatError(f"Missing BGZF BC subfield at compressed offset {offset}.")
            member_size = block_size + 1
            if member_size < _MIN_BLOCK_BYTES or member_size > _MAX_BLOCK_BYTES:
                raise BgzfFormatError(
                    f"Invalid BGZF BSIZE {block_size} at compressed offset {offset}."
                )
            if offset + member_size > compressed_total:
                raise BgzfFormatError(f"BGZF member at {offset} overruns the file.")
            # ISIZE is the uncompressed length modulo 2**32; BGZF members are
            # <= 65536 bytes so the low 32 bits are exact, but nothing in the
            # member CRC protects this field -- it is only *claimed* here and
            # is confirmed by _verify_block_members before the table is trusted.
            handle.seek(offset + member_size - 4)
            isize_bytes = handle.read(4)
            if len(isize_bytes) != 4:
                raise BgzfFormatError(f"Missing BGZF ISIZE trailer at compressed offset {offset}.")
            isize = int.from_bytes(isize_bytes, "little")
            if isize > _MAX_UNCOMPRESSED_BLOCK:
                raise BgzfFormatError(
                    f"BGZF member at {offset} claims {isize} uncompressed bytes "
                    f"(limit {_MAX_UNCOMPRESSED_BLOCK})."
                )
            if compressed_offsets and offset <= compressed_offsets[-1]:
                raise BgzfFormatError(f"BGZF member at {offset} does not advance.")
            compressed_offsets.append(offset)
            uncompressed_offsets.append(uncompressed_total)
            uncompressed_total += isize
            offset += member_size
    if not compressed_offsets:
        raise BgzfFormatError("No BGZF members were found.")
    return BgzfBlockIndex(
        compressed_offsets, uncompressed_offsets, compressed_total, uncompressed_total
    )


def _verify_block_members(path: Path, index: BgzfBlockIndex) -> str:
    """Decompress every member once, validating it against the block table.

    Returns the SHA-256 of the compressed payload.  Memory stays O(1) (one
    member at a time) while the whole stream is verified sequentially, so the
    cumulative uncompressed offsets in ``index`` are proven before random
    access relies on them.

    This is the only defense against a lying ``ISIZE``: the field is outside
    the CRC32's coverage, and it is exactly what shifts the offsets of every
    later member.  gzip itself additionally rejects a member whose payload does
    not match its trailer CRC32/``ISIZE``; the explicit length comparison below
    reports the block-table disagreement in terms the caller can act on.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in range(index.block_count):
            offset = index.compressed_offset(block)
            size = index.compressed_size_at(block)
            handle.seek(offset)
            raw = handle.read(size)
            if len(raw) != size:
                raise BgzfIntegrityError(
                    f"Truncated BGZF block at compressed offset {offset}: got {len(raw)} "
                    f"of {size} bytes."
                )
            digest.update(raw)
            expected = index.uncompressed_size_at(block)
            try:
                data = gzip.decompress(raw)
            except (OSError, EOFError, zlib.error) as exc:
                raise BgzfIntegrityError(
                    f"BGZF block at compressed offset {offset} failed integrity "
                    f"verification (CRC32/ISIZE): {exc}"
                ) from exc
            if len(data) != expected:
                raise BgzfIntegrityError(
                    f"BGZF block at compressed offset {offset} decompressed to "
                    f"{len(data)} bytes, but the block table records {expected}."
                )
    return digest.hexdigest()


def build_block_index(
    path: str | Path,
    *,
    verify: bool = False,
    max_expanded_size: int | None = None,
    max_compression_ratio: int | None = None,
    min_ratio_sample_bytes: int | None = None,
) -> BgzfBlockIndex:
    """Return the block index for a BGZF file, enforcing the expansion budget.

    The heavy scan runs once per (path, size, mtime, ctime, inode) and is cached
    in-process; the compressed-bomb guards are re-applied to every call,
    including cache hits, so changing the configured limits takes effect
    immediately.

    With ``verify=True`` the table is additionally proven against the bytes
    (:func:`_verify_block_members`), which is what makes its cumulative
    ``ISIZE`` offsets trustworthy; a lying trailer raises
    :class:`BgzfIntegrityError` instead of silently shifting later reads.
    Verification always runs *after* the expansion budget has been enforced on
    the cheap trailer totals, so an over-budget payload is still rejected
    before anything is decompressed.  Read paths must use ``verify=True``;
    the default stays ``False`` for framing-only callers such as the upload
    bomb guard.
    """
    resolved = Path(path)
    key = _cache_key(resolved)
    with _INDEX_CACHE_LOCK:
        cached = _INDEX_CACHE.get(key)
        if cached is not None:
            _INDEX_CACHE.move_to_end(key)
    if cached is not None and (cached.verified or not verify):
        enforce_expansion_budget(
            cached.uncompressed_size,
            cached.compressed_size,
            max_expanded_size=max_expanded_size,
            max_compression_ratio=max_compression_ratio,
            min_ratio_sample_bytes=min_ratio_sample_bytes,
        )
        return cached
    scanned = _scan_block_index(resolved)
    # Guard while scanning would be ideal, but the header walk is cheap and
    # bounded by the compressed size; the totals are checked immediately and
    # always before the (potentially expensive) verification pass below.
    enforce_expansion_budget(
        scanned.uncompressed_size,
        scanned.compressed_size,
        max_expanded_size=max_expanded_size,
        max_compression_ratio=max_compression_ratio,
        min_ratio_sample_bytes=min_ratio_sample_bytes,
    )
    if verify:
        scanned.mark_verified(_verify_block_members(resolved, scanned))
    with _INDEX_CACHE_LOCK:
        _INDEX_CACHE[key] = scanned
        _INDEX_CACHE.move_to_end(key)
        while len(_INDEX_CACHE) > _INDEX_CACHE_MAX:
            _INDEX_CACHE.popitem(last=False)
    return scanned


def verified_payload_sha256(path: str | Path) -> str:
    """Return the SHA-256 of a BGZF payload after verifying its block table.

    The digest is of the *stored* (compressed) bytes, i.e. the same value the
    content-addressed upload store derives (``uploads._sha256_file`` == the
    genome id).  The verified scan is cached, so repeated calls are O(1).
    """
    return build_block_index(path, verify=True).payload_sha256 or ""


class BgzfReader:
    """Seekable binary reader over the uncompressed BGZF stream.

    Implements the small file-like surface the FASTA indexer/reader needs
    (``read``/``readline``/``seek``/``tell``).  Only the block covering the
    current position is decompressed and held; ``blocks_decompressed`` counts
    those loads so tests can assert that random access stays local.

    Unless the caller passes an explicit ``index``, the block table is verified
    against the bytes (``verify=True``) before any seek uses its cumulative
    offsets, so a lying ``ISIZE`` trailer cannot silently shift a read.  An
    explicitly supplied index is treated as a caller assertion and is *not*
    re-verified; production paths never pass one.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        index: BgzfBlockIndex | None = None,
        verify: bool = True,
        max_expanded_size: int | None = None,
        max_compression_ratio: int | None = None,
        min_ratio_sample_bytes: int | None = None,
        max_line_bytes: int = MAX_LINE_BYTES,
    ) -> None:
        self.path = Path(path)
        self._handle = open(self.path, "rb")
        try:
            self._index = index or build_block_index(
                self.path,
                verify=verify,
                max_expanded_size=max_expanded_size,
                max_compression_ratio=max_compression_ratio,
                min_ratio_sample_bytes=min_ratio_sample_bytes,
            )
        except BaseException:
            self._handle.close()
            raise
        # A provided index may have been cached before the caller's limits
        # applied, so always re-check the whole-file totals.
        enforce_expansion_budget(
            self._index.uncompressed_size,
            self._index.compressed_size,
            max_expanded_size=max_expanded_size,
            max_compression_ratio=max_compression_ratio,
            min_ratio_sample_bytes=min_ratio_sample_bytes,
        )
        self._position = 0
        self._buffer = b""
        self._buffer_start = 0
        self._buffer_end = 0
        self._loaded_blocks = 0
        self._max_line_bytes = max(0, int(max_line_bytes))
        self._closed = False

    # -- introspection -----------------------------------------------------

    @property
    def index(self) -> BgzfBlockIndex:
        return self._index

    @property
    def uncompressed_size(self) -> int:
        return self._index.uncompressed_size

    @property
    def compressed_size(self) -> int:
        return self._index.compressed_size

    @property
    def blocks_decompressed(self) -> int:
        return self._loaded_blocks

    @property
    def closed(self) -> bool:
        return self._closed

    # -- file-like protocol ------------------------------------------------

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._position

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            target = offset
        elif whence == 1:
            target = self._position + offset
        elif whence == 2:
            target = self._index.uncompressed_size + offset
        else:
            raise ValueError(f"Unsupported whence: {whence}")
        if target < 0:
            raise ValueError("Negative seek position")
        self._position = target
        return target

    def read(self, size: int = -1) -> bytes:
        """Read up to ``size`` bytes; ``-1`` reads to the end of the stream."""
        if size is None or size < 0:
            size = self._index.uncompressed_size - self._position
        out = bytearray()
        while size > 0:
            self._ensure_buffer()
            if self._position >= self._buffer_end:
                break
            offset_in_buffer = self._position - self._buffer_start
            take = min(size, self._buffer_end - self._position)
            out += self._buffer[offset_in_buffer:offset_in_buffer + take]
            self._position += take
            size -= take
        return bytes(out)

    def readline(self, size: int = -1) -> bytes:
        limit = None if size is None or size < 0 else size
        start = self._position
        out = bytearray()
        while True:
            self._ensure_buffer()
            if self._position >= self._buffer_end:
                break
            offset_in_buffer = self._position - self._buffer_start
            newline = self._buffer.find(b"\n", offset_in_buffer)
            if newline < 0:
                taken = self._buffer[offset_in_buffer:self._buffer_end - self._buffer_start]
                self._position = self._buffer_end
                out += taken
            else:
                taken = self._buffer[offset_in_buffer:newline + 1]
                self._position += len(taken)
                out += taken
                break
            if limit is not None and len(out) >= limit:
                break
            if self._max_line_bytes and len(out) > self._max_line_bytes:
                raise BgzfFormatError(
                    f"BGZF stream contains a line longer than {self._max_line_bytes} bytes "
                    f"at uncompressed offset {start}."
                )
        if limit is not None and len(out) > limit:
            del out[limit:]
            self._position = start + len(out)
        return bytes(out)

    def __iter__(self):
        while True:
            line = self.readline()
            if not line:
                return
            yield line

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._handle.close()
            self._buffer = b""
            self._buffer_start = self._buffer_end = 0

    def __enter__(self) -> BgzfReader:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def __del__(self):  # pragma: no cover - defensive
        try:
            self.close()
        except Exception:
            pass

    # -- block access ------------------------------------------------------

    def _ensure_buffer(self) -> None:
        if self._buffer_start <= self._position < self._buffer_end:
            return
        block = self._index.block_for_uncompressed_offset(self._position)
        if block is None:
            self._buffer = b""
            self._buffer_start = self._buffer_end = self._position
            return
        data = self._decompress_block(block)
        self._buffer = data
        self._buffer_start = self._index.uncompressed_offset(block)
        self._buffer_end = self._buffer_start + len(data)

    def _decompress_block(self, block: int) -> bytes:
        """Decompress one block and re-check it against the block table.

        The length comparison is the read-path self-check: a caller-supplied
        ``index`` (the library never supplies one itself) or any table built
        before a change could disagree with the bytes, and returning those
        bytes would silently shift every later read.  gzip additionally
        validates the member's CRC32 and trailer ``ISIZE`` before ``data`` is
        ever returned.
        """
        offset = self._index.compressed_offset(block)
        size = self._index.compressed_size_at(block)
        self._handle.seek(offset)
        raw = self._handle.read(size)
        if len(raw) != size:
            raise BgzfFormatError(f"Truncated BGZF block at compressed offset {offset}.")
        try:
            data = gzip.decompress(raw)
        except (OSError, EOFError, zlib.error) as exc:
            raise BgzfFormatError(
                f"Corrupt BGZF block at compressed offset {offset}: {exc}"
            ) from exc
        expected = self._index.uncompressed_size_at(block)
        if len(data) != expected:
            raise BgzfFormatError(
                f"BGZF block at compressed offset {offset} decompressed to {len(data)} "
                f"bytes, expected {expected}."
            )
        self._loaded_blocks += 1
        return data

    def read_range(self, start: int, end: int) -> bytes:
        """Read the uncompressed byte range ``[start, end)``."""
        if end < start:
            raise ValueError("end must not be smaller than start")
        self.seek(start)
        return self.read(end - start)


@contextmanager
def plain_fasta_for_tools(
    path: str | Path,
    *,
    work_dir: str | Path | None = None,
) -> Iterator[Path]:
    """Yield a plain-FASTA path that external aligners can read.

    ``makeblastdb`` and ``bowtie-build`` read FASTA as text, so a BGZF genome
    -- stored compressed in place so that FASTA random access never expands the
    whole file -- has to be presented to them as an ordinary file:

    * A non-BGZF input is yielded unchanged.  Nothing is copied, decompressed,
      or stat'ed beyond the magic probe, and ``get_settings()`` is never
      consulted, so the common plain-FASTA path keeps its original cost.
    * A BGZF input is stream-decompressed through :class:`BgzfReader`, which
      holds at most one 64 KiB block plus the copy buffer instead of the
      expanded size.

    The reader re-applies the configured ``max_expanded_size`` /
    ``max_compression_ratio`` budget, so an over-budget stream raises the same
    :class:`FileTooLargeError` / :class:`ValidationError` as every other BGZF
    entry point.  The temporary file lives on the data volume
    (``get_settings().tmp_dir`` unless ``work_dir`` overrides it, never the
    system ``/tmp``) and is removed on success and failure alike.
    """
    source = Path(path)
    if not is_bgzf(source):
        yield source
        return
    settings = get_settings()
    directory = Path(work_dir) if work_dir is not None else settings.tmp_dir
    directory.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with BgzfReader(
            source,
            max_expanded_size=settings.max_expanded_size,
            max_compression_ratio=settings.max_compression_ratio,
        ) as reader:
            # delete=False so the path outlives the handle; the finally below
            # removes it on every path, including a mid-copy failure.
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix="primer-bgzf-plain-",
                suffix=".fa",
                dir=str(directory),
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                while True:
                    chunk = reader.read(_PLAIN_FASTA_CHUNK)
                    if not chunk:
                        break
                    handle.write(chunk)
        yield temp_path
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass
