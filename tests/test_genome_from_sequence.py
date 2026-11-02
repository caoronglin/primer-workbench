"""Tests for POST /api/v1/genomes/from-sequence (save a pasted template).

Covers the frozen W2-BE1 contract: {genome_id, index_job:{job_id,status}} plus
input hardening (empty / non-IUPAC / oversized / newline-in-name).
"""
import re

from primer3.web.services.genome_service import get_genome_service

HEX64 = re.compile(r"^[0-9a-f]{64}$")
SEQ = "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGATCGTAGCTAGCATCGATCGATCG"


def _post(client, name="Template test", sequence=SEQ):
    return client.post("/api/v1/genomes/from-sequence", json={"name": name, "sequence": sequence})


class TestFromSequence:
    def test_returns_frozen_contract(self, client):
        r = _post(client)
        assert r.status_code == 200, r.text
        body = r.json()
        assert HEX64.fullmatch(body["genome_id"])
        assert body["index_job"]["job_id"]
        assert body["index_job"]["status"]

    def test_display_name_persisted_after_indexing(self, client):
        name = "Plasmid pX-1"
        r = _post(client, name=name)
        assert r.status_code == 200, r.text
        genome_id = r.json()["genome_id"]
        # Drive the async index job deterministically instead of polling.
        get_genome_service().index_uploaded_genome(genome_id)
        info = client.get(f"/api/v1/genomes/{genome_id}")
        assert info.status_code == 200, info.text
        assert info.json()["name"] == name
        assert client.get("/api/v1/genomes").status_code == 200

    def test_dedupes_identical_sequence(self, client):
        a = _post(client, name="dup-a")
        b = _post(client, name="dup-b")
        assert a.status_code == 200 and b.status_code == 200
        assert a.json()["genome_id"] == b.json()["genome_id"]

    def test_rejects_empty_sequence(self, client):
        assert _post(client, sequence="").status_code == 422

    def test_rejects_whitespace_only_sequence(self, client):
        r = _post(client, sequence="   \n   ")
        assert 400 <= r.status_code < 500, r.status_code

    def test_rejects_non_iupac_characters(self, client):
        r = _post(client, sequence="ATCGXXATCG")
        assert 400 <= r.status_code < 500, r.status_code

    def test_rejects_newline_in_name(self, client):
        r = _post(client, name="bad\nname")
        assert 400 <= r.status_code < 500, r.status_code

    def test_rejects_over_length_sequence(self, client):
        from primer3.web.schemas.common import MAX_REQUEST_SEQUENCE_LENGTH

        assert _post(client, sequence="A" * (MAX_REQUEST_SEQUENCE_LENGTH + 1)).status_code == 422
