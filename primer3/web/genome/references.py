"""Reader references and delete mutual exclusion for genome references.

A genome payload, its indexes and its annotations are read by background jobs
(indexing, BLAST/Bowtie scanning, annotation publication). Deleting a genome
while one of those is running used to remove the bytes first and clean the
metadata afterwards, so the job either crashed halfway or, worse, published an
annotation against a genome that no longer exists.

The contract here is deliberately narrow:

* a reader registers the reference for the duration of its work and always
  releases it, including on failure;
* a delete takes an exclusive window and refuses with 409 while readers hold the
  reference, reporting the job ids that block it so the UI can say what to wait
  for;
* the check and the deletion happen inside the same exclusive window, so a
  reader arriving mid-delete fails fast instead of reading bytes that are about
  to disappear.

This is a check-and-act guard, not a distributed lock. It is per-process and
in-memory by design: a crashed process takes its readers with it, and the counts
are never persisted, so a restart can never turn a stale count into a permanent
"still in use".
"""
import threading
from contextlib import contextmanager
from typing import Any

from primer3.web.errors import ResourceBusyError

# Job metadata keys that may name the genome a job is reading. The first key
# that carries a usable id wins; the rest keep the holder honest about which
# field the reader is bound to.
#
# ``file_hash`` is listed last on purpose: this store is content-addressed, so
# an uploaded FASTA lives at ``uploads/<hash[:2]>/<hash>`` and the API returns
# that same digest as ``genome_id``. The index jobs submitted for direct
# uploads, pasted sequences and direct chunked uploads therefore name their
# genome only through ``metadata["file_hash"]``; without this key those jobs
# hold no reference and a concurrent DELETE removes the bytes underneath them.
# Only this exact key is honoured -- arbitrary metadata values are not genome
# ids -- and an explicit ``genome_id`` (or alias) still takes precedence when
# both are present.
_GENOME_METADATA_KEYS = ("genome_id", "reference_genome_id", "genomeId", "file_hash")


class GenomeReferenceRegistry:
    """Per-genome reader references plus a delete mutex."""

    def __init__(self):
        self._lock = threading.RLock()
        # genome_id -> {reader_id: {"label": str, "job_id": str | None}}
        self._readers: dict[str, dict[str, dict[str, Any]]] = {}
        self._counter = 0
        self._deleting: set[str] = set()

    @staticmethod
    def genome_id_from_metadata(metadata: dict | None) -> str | None:
        """Return the genome id a job is reading, or None if it is not reading one."""
        if not isinstance(metadata, dict):
            return None
        for key in _GENOME_METADATA_KEYS:
            value = metadata.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def readers(self, genome_id: str) -> dict[str, dict[str, Any]]:
        """Snapshot of the readers holding one genome (empty when it is free)."""
        with self._lock:
            return {key: dict(value) for key, value in self._readers.get(genome_id, {}).items()}

    def job_ids(self, genome_id: str) -> list[str]:
        with self._lock:
            return sorted(
                entry["job_id"] for entry in self._readers.get(genome_id, {}).values() if entry.get("job_id")
            )

    @contextmanager
    def reference(self, genome_id: str, label: str, *, job_id: str | None = None):
        """Hold a reader reference for the duration of the block.

        Raises ResourceBusyError if a delete window is open, so a reader can
        never start reading bytes that a delete is already removing.
        """
        with self._lock:
            if genome_id in self._deleting:
                raise ResourceBusyError(genome_id, job_ids=[], operation=label)
            self._counter += 1
            reader_id = f"r{self._counter}"
            self._readers.setdefault(genome_id, {})[reader_id] = {"label": label, "job_id": job_id}
        try:
            yield reader_id
        finally:
            with self._lock:
                holders = self._readers.get(genome_id)
                if holders is not None:
                    holders.pop(reader_id, None)
                    if not holders:
                        self._readers.pop(genome_id, None)

    @contextmanager
    def begin_delete(self, genome_id: str):
        """Take the exclusive window, refusing active readers or another delete."""
        with self._lock:
            readers = self._readers.get(genome_id) or {}
            if readers or genome_id in self._deleting:
                raise ResourceBusyError(
                    genome_id,
                    job_ids=[entry["job_id"] for entry in readers.values() if entry.get("job_id")],
                    operation="delete",
                )
            self._deleting.add(genome_id)
        try:
            yield
        finally:
            with self._lock:
                self._deleting.discard(genome_id)


_registry: GenomeReferenceRegistry | None = None
_registry_lock = threading.Lock()


def get_genome_reference_registry() -> GenomeReferenceRegistry:
    """Process-wide registry shared by the executor and the genome service.

    The worker loop and the delete path must see the same counters, so this is
    a singleton rather than a per-service instance.
    """
    global _registry
    if _registry is None:
        with _registry_lock:
            if _registry is None:
                _registry = GenomeReferenceRegistry()
    return _registry
