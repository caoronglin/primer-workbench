"""P1-H2 regression: read paths must never materialize a genome directory.

Reported defect: ``GET /api/v1/genomes/<unknown>`` answered 404 and still left an
empty ``uploads/<xx>/<id>/`` behind, because every read resolved its path through
``UploadStorage.get_genome_dir``, which ran ``mkdir(parents=True, exist_ok=True)``
unconditionally.  The litter is not only 4 KB of empty directories: it also
destroys the meaning of "does this genome exist on disk?".

The invariant is deliberately split in two halves, both guarded here:

* **read** paths (metadata / coordinate region / feature & annotation pages)
  resolve paths with ``genome_dir()`` and create nothing;
* **write** paths (upload + index, annotation publish) keep creating the
  directories they need.

Everything runs against a throwaway ``PRIMER_DATA_DIR``; the repository service
never touches the checkout's ``primer-data/``.  The read tests each get a fresh
empty volume (that emptiness *is* the assertion); the write tests share one
module-scoped volume so the bundled BLAST toolchain is extracted only once.
"""
from __future__ import annotations

import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

#: 64-char sha256 ids (the shape production uses), the exact id from the defect
#: report, and one short-but-legal id.
UNKNOWN_IDS = ("b" * 64, "c" * 64, "b" * 16, "0123456789abcdef")

TINY_FASTA = ">chr1 tiny synthetic contig\nACGTACGTACGTACGTACGTACGTACGTACGTACGT\n"
TINY_GFF3 = (
    "##gff-version 3\n"
    "chr1\ttest\tgene\t1\t28\t.\t+\t.\tID=gene1\n"
    "chr1\ttest\tCDS\t1\t24\t.\t+\t0\tID=cds1;Parent=gene1\n"
)

#: Hard upper bound for the asynchronous upload+index job. The fixture genome is
#: ~40 bp, so this only fires if the job scheduler is wedged.
INDEX_JOB_DEADLINE_SECONDS = 120.0
TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "cancelled", "interrupted"})


# ---------------------------------------------------------------------------
# fixtures / helpers
# ---------------------------------------------------------------------------


def _use_tmp_data_dir(tmp_path: Path, monkeypatch) -> Path:
    """Point settings *and* the module singletons at a throwaway data volume."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("PRIMER_DATA_DIR", str(data_dir))
    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service as genome_service_module

    monkeypatch.setattr(upload_repository, "_repo", None)
    monkeypatch.setattr(genome_service_module, "_service", None)
    return data_dir


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Real TestClient bound to a temp data dir (shadows the session fixture)."""
    _use_tmp_data_dir(tmp_path, monkeypatch)
    from primer3.web.app import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture(scope="module")
def write_client(tmp_path_factory):
    """Shared temp data dir + app for the write-path tests.

    The write chain indexes a genome, which resolves the bundled BLAST+ toolchain
    into ``data_dir/tools`` (~280 MB).  One shared throwaway volume keeps that
    extraction to a single pass; each test still uploads its own sequence and
    therefore writes its own genome directory.
    """
    data_dir = tmp_path_factory.mktemp("h2-write") / "data"
    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service as genome_service_module

    patcher = pytest.MonkeyPatch()
    patcher.setenv("PRIMER_DATA_DIR", str(data_dir))
    patcher.setattr(upload_repository, "_repo", None)
    patcher.setattr(genome_service_module, "_service", None)
    from primer3.web.app import create_app

    try:
        with TestClient(create_app()) as c:
            yield c
    finally:
        patcher.undo()
        # Never leak a singleton bound to the deleted temp volume.
        upload_repository._repo = None
        genome_service_module._service = None


def _uploads_dir() -> Path:
    from primer3.web.repositories.upload_repository import get_upload_repository

    return get_upload_repository().storage.uploads_dir


def _tree(root: Path) -> set[str]:
    """Every directory and file currently under ``root`` (relative paths)."""
    if not root.exists():
        return set()
    return {str(path.relative_to(root)) for path in root.rglob("*")}


def _genome_dir(genome_id: str) -> Path:
    return _uploads_dir() / genome_id[:2] / genome_id


def _wait_for_job(client: TestClient, job_id: str) -> dict:
    """Poll the job endpoint until a terminal status, within a bounded deadline."""
    deadline = time.monotonic() + INDEX_JOB_DEADLINE_SECONDS
    payload: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/jobs/{job_id}")
        assert response.status_code == 200, response.text
        payload = response.json()
        if payload.get("status") in TERMINAL_JOB_STATUSES:
            return payload
        time.sleep(0.05)
    raise AssertionError(f"genome index job {job_id} did not finish within {INDEX_JOB_DEADLINE_SECONDS}s: {payload}")


# ---------------------------------------------------------------------------
# storage / repository interface
# ---------------------------------------------------------------------------


class TestStorageAccessors:
    def test_genome_dir_is_a_pure_path(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        from primer3.web.storage.uploads import UploadStorage

        storage = UploadStorage(tmp_path / "uploads")
        genome_id = "b" * 64
        path = storage.genome_dir(genome_id)
        assert path == storage.uploads_dir / genome_id[:2] / genome_id
        assert not path.exists(), "genome_dir() must not create the directory"
        assert not path.parent.exists(), "genome_dir() must not create the shard dir"

    def test_get_genome_dir_creates_by_default_and_honors_create_false(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        from primer3.web.storage.uploads import UploadStorage

        storage = UploadStorage(tmp_path / "uploads")
        made = storage.get_genome_dir("b" * 64)
        assert made.is_dir()
        untouched = storage.get_genome_dir("c" * 64, create=False)
        assert untouched == storage.uploads_dir / "cc" / ("c" * 64)
        assert not untouched.exists()

    def test_genome_dir_rejects_non_hex_ids(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        from primer3.web.errors import NotFoundError
        from primer3.web.storage.uploads import UploadStorage

        storage = UploadStorage(tmp_path / "uploads")
        with pytest.raises(NotFoundError):
            storage.genome_dir("../../etc/passwd")
        assert _tree(storage.uploads_dir) == set()

    def test_repository_wrapper_matches_storage_semantics(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        from primer3.web.repositories.upload_repository import UploadRepository
        from primer3.web.storage.uploads import UploadStorage

        repo = UploadRepository(UploadStorage(tmp_path / "uploads"))
        pure = repo.genome_dir("b" * 64)
        assert not pure.exists()
        assert repo.get_genome_dir("b" * 64, create=False) == pure
        assert not pure.exists()
        assert repo.get_genome_dir("b" * 64).is_dir()


# ---------------------------------------------------------------------------
# the reported defect: read endpoints must not litter
# ---------------------------------------------------------------------------


class TestReadPathsCreateNothing:
    @pytest.mark.parametrize(
        "route",
        [
            "/api/v1/genomes/{id}",
            "/api/v1/genomes/{id}/region?seqid=chr1&position=1",
        ],
        ids=["genome_metadata", "coordinate_region"],
    )
    def test_unknown_genome_reports_client_error_without_litter(self, client, route):
        uploads = _uploads_dir()
        before = _tree(uploads)
        for genome_id in UNKNOWN_IDS:
            response = client.get(route.format(id=genome_id))
            assert 400 <= response.status_code < 500, (genome_id, response.status_code, response.text)
        assert _tree(uploads) == before, "a read endpoint created storage entries"
        for genome_id in UNKNOWN_IDS:
            assert not _genome_dir(genome_id).exists(), f"{genome_id} was materialized by a read"

    @pytest.mark.parametrize(
        "route",
        [
            "/api/v1/genomes/{id}/features?track=repeat",
            "/api/v1/genomes/{id}/features?type=gff&seqid=chr1",
            "/api/v1/genomes/{id}/features?limit=5",
        ],
        ids=["repeat_annotation_page", "gff_features_page", "default_features_page"],
    )
    def test_feature_read_never_litters(self, client, route):
        """The feature page may answer 200-with-empty-items or 4xx; either is fine.

        What is *not* fine is answering while creating the genome directory that
        made the empty answer look like an existing, empty genome.
        """
        uploads = _uploads_dir()
        before = _tree(uploads)
        for genome_id in UNKNOWN_IDS:
            response = client.get(route.format(id=genome_id))
            assert response.status_code < 500, (genome_id, response.status_code, response.text)
            if response.status_code == 200:
                assert response.json().get("items") == []
                assert response.json().get("total") == 0
        assert _tree(uploads) == before, "a feature read created storage entries"
        for genome_id in UNKNOWN_IDS:
            assert not _genome_dir(genome_id).exists(), f"{genome_id} was materialized by a feature read"

    def test_get_genome_info_raises_not_found_without_creating(self, tmp_path, monkeypatch):
        _use_tmp_data_dir(tmp_path, monkeypatch)
        from primer3.web.errors import NotFoundError
        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        uploads = _uploads_dir()
        before = _tree(uploads)
        with pytest.raises(NotFoundError):
            service.get_genome_info("b" * 64)
        assert _tree(uploads) == before

    def test_load_index_and_feature_reads_create_nothing(self, tmp_path, monkeypatch):
        _use_tmp_data_dir(tmp_path, monkeypatch)
        from primer3.web.errors import NotFoundError, ValidationError
        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        uploads = _uploads_dir()
        before = _tree(uploads)
        with pytest.raises(NotFoundError):
            service._load_index("b" * 64)
        with pytest.raises((NotFoundError, ValidationError)):
            service.read_sequence_region("b" * 64, "chr1", 0, 10)
        assert service._load_feature_file("b" * 64, "gff", "chr1") in ([], None)
        assert list(service._iter_unscoped_repeat_features("b" * 64)) == []
        assert _tree(uploads) == before


# ---------------------------------------------------------------------------
# write paths must keep creating what they need
# ---------------------------------------------------------------------------


class TestWritePathsStillCreate:
    def test_upload_and_index_creates_directory_and_index(self, write_client):
        response = write_client.post(
            "/api/v1/genomes",
            files={"file": ("tiny.fa", TINY_FASTA.encode(), "text/plain")},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        genome_id = body["genome_id"]
        job_id = body["index_job"]["job_id"]

        assert _genome_dir(genome_id).is_dir(), "upload must create the genome directory"

        job = _wait_for_job(write_client, job_id)
        assert job["status"] == "completed", job

        genome_dir = _genome_dir(genome_id)
        assert (genome_dir / "fasta_index.json").is_file()
        assert (genome_dir / "genome_meta.json").is_file()

        info = write_client.get(f"/api/v1/genomes/{genome_id}")
        assert info.status_code == 200, info.text
        assert info.json()["indexed"] is True
        assert info.json()["sequence_count"] == 1

    def test_annotation_write_creates_feature_store(self, write_client):
        """Second real write chain: publish a reference annotation end to end."""
        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        stored = service.save_direct_stream(
            BytesIO(TINY_FASTA.encode()), "tiny.fa", "text/plain", "fasta"
        )
        genome_id = stored["file_hash"]
        info = service.index_uploaded_genome(genome_id)
        assert info["indexed"] is True

        result = service.add_annotation_stream(
            genome_id, BytesIO(TINY_GFF3.encode()), "tiny.gff3", fmt="gff3", role="reference",
        )
        assert result["feature_count"] == 2, result

        genome_dir = _genome_dir(genome_id)
        assert (genome_dir / "tiny.gff3").is_file()
        assert (genome_dir / "gff_features.json").is_file()
        assert (genome_dir / "gff_features_by_seqid").is_dir()

        reloaded = service.get_genome_info(genome_id)
        assert reloaded["has_gff"] is True
        assert reloaded["features_count"] == 2

    def test_annotation_read_matches_written_features(self, write_client):
        """A read of a *real* genome still returns the published features."""
        response = write_client.post(
            "/api/v1/genomes",
            files={"file": ("tiny.fa", TINY_FASTA.encode(), "text/plain")},
        )
        assert response.status_code == 200, response.text
        genome_id = response.json()["genome_id"]
        job_id = response.json()["index_job"]["job_id"]
        assert _wait_for_job(write_client, job_id)["status"] == "completed"

        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        service.add_annotation_stream(
            genome_id, BytesIO(TINY_GFF3.encode()), "tiny.gff3", fmt="gff3", role="reference",
        )

        page = write_client.get(f"/api/v1/genomes/{genome_id}/features?type=gff&seqid=chr1")
        assert page.status_code == 200, page.text
        assert page.json()["total"] == 2, page.text

        region = write_client.get(f"/api/v1/genomes/{genome_id}/region?seqid=chr1&position=1&upstream=0&downstream=5")
        assert region.status_code == 200, region.text
        # position 1, upstream 0, downstream 5 -> 0-based half-open [0, 6)
        assert region.json()["sequence"] == TINY_FASTA.splitlines()[1][:6]
