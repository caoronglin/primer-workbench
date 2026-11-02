from __future__ import annotations

import json
from io import BytesIO
from types import SimpleNamespace

from primer3.web.api.v1 import genome as genome_api
from primer3.web.errors import ValidationError
from primer3.web.services.genome_service import GenomeService


class _AnnotationService:
    def __init__(self) -> None:
        self.uploads: list[dict[str, object]] = []
        self.fai_validations: list[bytes] = []
        self.fai_uploads: list[dict[str, object]] = []
        self.feature_kwargs: dict[str, object] | None = None

    def get_genome_info(self, genome_id: str) -> dict[str, object]:
        return {"genome_id": genome_id, "indexed": True}

    def add_annotation_stream(
        self,
        genome_id: str,
        stream,
        filename: str,
        fmt: str = "auto",
        role: str = "reference",
    ) -> dict[str, object]:
        payload = stream.read()
        upload = {
            "genome_id": genome_id,
            "filename": filename,
            "format": fmt,
            "role": role,
            "payload": payload,
        }
        self.uploads.append(upload)
        return {"feature_count": 1, "format": fmt, "role": role}

    def validate_fai_stream(self, stream) -> int:
        payload = stream.read()
        self.fai_validations.append(payload)
        stream.seek(0)
        return 1

    def add_fai_stream(self, genome_id: str, stream, filename: str) -> dict[str, object]:
        payload = stream.read()
        upload = {"genome_id": genome_id, "filename": filename, "payload": payload}
        self.fai_uploads.append(upload)
        return {"filename": filename, "size": len(payload), "records": 1}

    def get_features(self, genome_id: str, **kwargs) -> dict[str, object]:
        self.feature_kwargs = {"genome_id": genome_id, **kwargs}
        return {"items": [], "total": 0, "page": 1, "page_size": 50, "has_more": False}


def _install_annotation_stubs(monkeypatch):
    service = _AnnotationService()
    validator = SimpleNamespace(validate_stream=lambda *_args: {"valid": True})
    monkeypatch.setattr(genome_api, "get_genome_service", lambda: service)
    monkeypatch.setattr(
        genome_api,
        "get_upload_repository",
        lambda: SimpleNamespace(storage=validator),
    )
    return service


def test_repeat_upload_endpoint_streams_into_independent_role(client, monkeypatch):
    service = _install_annotation_stubs(monkeypatch)

    response = client.post(
        "/api/v1/genomes/genome-1/repeat-annotations",
        files={"file": ("maize-te.bed", b"chr1\t149\t220\tTE1\n", "text/plain")},
        data={"annotation_type": "bed"},
    )

    assert response.status_code == 200
    assert response.json() == {"feature_count": 1, "format": "bed", "role": "repeat"}
    assert service.uploads == [{
        "genome_id": "genome-1",
        "filename": "maize-te.bed",
        "format": "bed",
        "role": "repeat",
        "payload": b"chr1\t149\t220\tTE1\n",
    }]


def test_supporting_files_keep_gene_and_repeat_uploads_separate(client, monkeypatch):
    service = _install_annotation_stubs(monkeypatch)

    response = client.post(
        "/api/v1/genomes/genome-1/supporting-files",
        files={
            "annotation": ("genes.gff3", b"##gff-version 3\n", "text/plain"),
            "repeat_annotation": ("te.gff3", b"##gff-version 3\n", "text/plain"),
        },
        data={"annotation_type": "gff3", "repeat_annotation_type": "gff3"},
    )

    assert response.status_code == 200
    assert [upload["role"] for upload in service.uploads] == ["reference", "repeat"]
    assert [upload["filename"] for upload in service.uploads] == ["genes.gff3", "te.gff3"]
    assert response.json()["annotation"]["role"] == "reference"
    assert response.json()["repeat_annotation"]["role"] == "repeat"


def test_annotation_endpoints_use_upload_limit_instead_of_parse_limit(client, monkeypatch, tmp_path):
    from primer3.web.services import genome_service

    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "genome_meta.json").write_text(
        '{"genome_id":"genome-1","name":"reference.fa","file_size":20,"indexed":true}',
        encoding="utf-8",
    )
    payload = b"chr1\t9\t20\tTE1\n" * 8
    monkeypatch.setattr(
        genome_service,
        "get_settings",
        lambda: SimpleNamespace(max_parse_size=8, max_upload_size=len(payload) + 1),
    )
    service = GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id: genome_dir,
    ))
    monkeypatch.setattr(genome_api, "get_genome_service", lambda: service)

    direct = client.post(
        "/api/v1/genomes/genome-1/annotations",
        files={"file": ("genes.bed", payload, "text/plain")},
        data={"annotation_type": "bed"},
    )
    supporting = client.post(
        "/api/v1/genomes/genome-1/supporting-files",
        files={"repeat_annotation": ("repeats.bed", payload, "text/plain")},
        data={"repeat_annotation_type": "bed"},
    )

    assert direct.status_code == 200
    assert direct.json()["feature_count"] == 8
    assert supporting.status_code == 200
    assert supporting.json()["repeat_annotation"]["feature_count"] == 8


def test_supporting_files_stream_fai_without_reading_it_into_the_api(client, monkeypatch):
    service = _install_annotation_stubs(monkeypatch)
    payload = b"chr1\t100\t0\t80\t81\n" * 1024

    response = client.post(
        "/api/v1/genomes/genome-1/supporting-files",
        files={"fai": ("reference.fai", payload, "text/plain")},
    )

    assert response.status_code == 200
    assert service.fai_validations == [payload]
    assert service.fai_uploads == [{
        "genome_id": "genome-1", "filename": "reference.fai", "payload": payload,
    }]
    assert response.json()["fai"] == {"filename": "reference.fai", "size": len(payload), "records": 1}


def test_validate_fai_stream_is_incremental_and_restores_cursor():
    payload = b"chr1\t100\t0\t80\t81\n" * 4096
    stream = BytesIO(payload)
    stream.seek(7)

    assert GenomeService.validate_fai_stream(stream) == 4096
    assert stream.tell() == 7


def test_add_fai_stream_publishes_in_chunks_and_restores_stream_cursor(tmp_path, monkeypatch):
    class Repository:
        def resolve_genome_id(self, genome_id):
            return genome_id

        def get_genome_dir(self, _genome_id):
            return tmp_path

    class ChunkedStream(BytesIO):
        def read(self, size=-1):
            assert size > 0
            return super().read(size)

    service = GenomeService(upload_repo=Repository())
    monkeypatch.setattr(service, "get_genome_info", lambda _genome_id: {"genome_id": "genome-1"})
    published = []
    monkeypatch.setattr(service, "_publish_genome_metadata", lambda _genome_id, info: published.append(info))
    payload = b"chr1\t100\t0\t80\t81\n" * 4096
    stream = ChunkedStream(payload)
    stream.seek(11)

    result = service.add_fai_stream("genome-1", stream, "reference.fai")

    assert result == {"genome_id": "genome-1", "filename": "reference.fai", "size": len(payload), "records": 4096}
    assert stream.tell() == 11
    assert (tmp_path / "reference.fai").read_bytes() == payload
    assert published == [{
        "genome_id": "genome-1", "has_fai": True, "fai_filename": "reference.fai",
        "fai_size": len(payload), "fai_records": 4096,
    }]
    assert not list(tmp_path.glob(".reference.fai.*"))


def test_supporting_files_validate_all_siblings_before_publication(client, monkeypatch):
    service = _install_annotation_stubs(monkeypatch)

    def validate_stream(_stream, filename, *_args):
        if filename == "bad-te.gff3":
            raise ValidationError("Invalid repeat annotation")
        return {"valid": True}

    monkeypatch.setattr(
        genome_api,
        "get_upload_repository",
        lambda: SimpleNamespace(storage=SimpleNamespace(validate_stream=validate_stream)),
    )
    response = client.post(
        "/api/v1/genomes/genome-1/supporting-files",
        files={
            "annotation": ("genes.gff3", b"##gff-version 3\n", "text/plain"),
            "repeat_annotation": ("bad-te.gff3", b"not an annotation\n", "text/plain"),
        },
        data={"annotation_type": "gff3", "repeat_annotation_type": "gff3"},
    )

    assert response.status_code >= 400
    assert service.uploads == []


def test_feature_route_forwards_repeat_track_alias(client, monkeypatch):
    service = _install_annotation_stubs(monkeypatch)

    response = client.get(
        "/api/v1/genomes/genome-1/features",
        params={"seqid": "chr1", "start": 100, "end": 200, "track": "repeat"},
    )

    assert response.status_code == 200
    assert service.feature_kwargs is not None
    assert service.feature_kwargs["annotation_track"] == "repeat"
    assert service.feature_kwargs["region_start"] == 100
    assert service.feature_kwargs["region_end"] == 200


def test_feature_route_rejects_invalid_legacy_pagination_and_track(client):
    assert client.get("/api/v1/genomes/genome-1/features", params={"offset": -1}).status_code == 422
    assert client.get("/api/v1/genomes/genome-1/features", params={"limit": 501}).status_code == 422
    assert client.get("/api/v1/genomes/genome-1/features", params={"track": "unknown"}).status_code == 422


def test_features_endpoint_filters_unscoped_repeat_track_to_the_requested_window(client, monkeypatch, tmp_path):
    """`start`/`end` without `seqid` must still narrow a repeat/TE page.

    `test_feature_route_forwards_repeat_track_alias` only checks that the route
    forwards the arguments, so it cannot see what the service then does with
    them. This one runs the real service behind the real endpoint.
    """
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "repeat_features.json").write_text(json.dumps({"features": [
        {"feature_id": "inside", "seqid": "chr1", "type": "repeat_region", "start": 150, "end": 220},
        {"feature_id": "touches-left-edge", "seqid": "chr1", "type": "repeat_region", "start": 20, "end": 100},
        {"feature_id": "touches-right-edge", "seqid": "chr1", "type": "repeat_region", "start": 300, "end": 380},
        {"feature_id": "before-window", "seqid": "chr1", "type": "repeat_region", "start": 10, "end": 99},
        {"feature_id": "far-other-chromosome", "seqid": "chr9", "type": "repeat_region", "start": 9901, "end": 9950},
    ]}), encoding="utf-8")
    monkeypatch.setattr(genome_api, "get_genome_service", lambda: GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id: genome_dir,
    )))

    repeat_response = client.get(
        "/api/v1/genomes/genome-1/features",
        params={"start": 100, "end": 300, "track": "repeat"},
    )
    te_response = client.get(
        "/api/v1/genomes/genome-1/features",
        params={"start": 100, "end": 300, "track": "te"},
    )
    second_page = client.get(
        "/api/v1/genomes/genome-1/features",
        params={"start": 100, "end": 300, "track": "repeat", "page": 2, "page_size": 2},
    )
    first_of_two = client.get(
        "/api/v1/genomes/genome-1/features",
        params={"start": 100, "end": 300, "track": "repeat", "page": 1, "page_size": 2},
    )

    assert repeat_response.status_code == 200
    body = repeat_response.json()
    assert [item["feature_id"] for item in body["items"]] == [
        "inside", "touches-left-edge", "touches-right-edge",
    ]
    assert body["total"] == 3
    # The route's default page_size is 50, so three matches fit on one page.
    assert body["page"] == 1
    assert body["page_size"] == 50
    assert body["total_pages"] == 1
    assert body["has_more"] is False
    assert all(item["annotation_track"] == "repeat" for item in body["items"])
    # The TE alias reaches the same unscoped page.
    assert [item["feature_id"] for item in te_response.json()["items"]] == [
        "inside", "touches-left-edge", "touches-right-edge",
    ]
    assert first_of_two.json()["has_more"] is True
    assert first_of_two.json()["total_pages"] == 2
    assert second_page.status_code == 200
    assert [item["feature_id"] for item in second_page.json()["items"]] == ["touches-right-edge"]
    assert second_page.json()["total"] == 3
    assert second_page.json()["has_more"] is False


def test_openapi_documents_repeat_upload_and_track(client):
    schema = client.get("/openapi.json").json()
    repeat_operation = schema["paths"]["/api/v1/genomes/{genome_id}/repeat-annotations"]["post"]
    support_operation = schema["paths"]["/api/v1/genomes/{genome_id}/supporting-files"]["post"]
    feature_operation = schema["paths"]["/api/v1/genomes/{genome_id}/features"]["get"]

    repeat_ref = repeat_operation["requestBody"]["content"]["multipart/form-data"]["schema"]["$ref"]
    support_ref = support_operation["requestBody"]["content"]["multipart/form-data"]["schema"]["$ref"]
    repeat_body = schema["components"]["schemas"][repeat_ref.rsplit("/", 1)[-1]]
    support_body = schema["components"]["schemas"][support_ref.rsplit("/", 1)[-1]]

    assert "replace the current TE/repeat overlay" in repeat_operation["description"]
    assert {"file", "annotation_type"} <= set(repeat_body["properties"])
    assert {"annotation", "repeat_annotation", "fai", "repeat_annotation_type"} <= set(support_body["properties"])
    assert any(parameter["name"] == "track" and parameter["in"] == "query" for parameter in feature_operation["parameters"])
