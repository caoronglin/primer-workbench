"""Gene ID 提取 CDS 的坐标、转录本与失败边界。"""
from __future__ import annotations

import pytest

from primer3.web.errors import ValidationError
from primer3.web.genome.gene_cds import extract_gene_cds


def feature(kind, start, end, attrs, strand="+"):
    return {"type": kind, "start": start, "end": end, "seqid": "chr1", "strand": strand,
            "phase": "0", "attributes": attrs}


def extract(features, gene_id="g1", transcript_id=None, sequence="ATGCCCTTTAAAGGGTAA"):
    return extract_gene_cds(lambda: iter(features), lambda seqid, start, end: sequence[start:end],
                            {"chr1": len(sequence)}, gene_id, transcript_id)


def test_longest_splices_exons_without_introns_or_phase_trimming():
    rows = [feature("gene", 1, 18, {"ID": "g1"}),
            feature("mRNA", 1, 18, {"ID": "t2", "Parent": "g1"}),
            feature("mRNA", 1, 18, {"ID": "t1", "Parent": "g1"}),
            feature("CDS", 1, 3, {"Parent": "t1"}),
            feature("CDS", 10, 18, {"Parent": "t1"}),
            feature("CDS", 1, 3, {"Parent": "t2"})]
    rows[4]["phase"] = "2"
    result = extract(rows)
    assert result["sequence"] == "ATGAAAGGGTAA"
    assert result["transcript_id"] == "t1"
    assert result["transcript_count"] == 2
    assert result["segments"][1] == {"start": 10, "end": 18, "phase": 2}
    assert result["selection"] == "longest_cds"
    assert extract(rows, transcript_id="t2")["sequence"] == "ATG"


def test_negative_strand_and_iupac_are_reverse_complemented_in_transcript_order():
    rows = [feature("CDS", 1, 3, {"gene_id": "g1", "transcript_id": "t1"}, "-"),
            feature("CDS", 7, 9, {"gene_id": "g1", "transcript_id": "t1"}, "-")]
    result = extract(rows, sequence="ACGAAARYK")
    assert result["sequence"] == "MRYCGT"
    assert [s["start"] for s in result["segments"]] == [7, 1]


def test_ties_are_stable_and_shared_parent_segments_are_not_lost():
    rows = [feature("mRNA", 1, 18, {"ID": t, "Parent": "g1"}) for t in ["b", "a"]]
    rows += [feature("CDS", 1, 3, {"Parent": "b,a"})]
    assert extract(list(reversed(rows)))["transcript_id"] == "a"
    assert extract(rows)["transcript_count"] == 2


def test_direct_gene_parent_does_not_require_mrna():
    assert extract([feature("CDS", 1, 3, {"Parent": "g1"})])["sequence"] == "ATG"


def test_multi_parent_cds_rows_are_not_merged_into_a_gene_pseudo_transcript():
    # GFF3 permits a CDS row to name both its transcript and the gene. The gene
    # key must not become a bucket that merges segments from different
    # transcripts: doing so invents a longer, chimeric "transcript" that wins
    # the longest-CDS selection.
    rows = [feature("gene", 1, 18, {"ID": "g1"}),
            feature("mRNA", 1, 18, {"ID": "t1", "Parent": "g1"}),
            feature("mRNA", 1, 18, {"ID": "t2", "Parent": "g1"}),
            feature("CDS", 1, 3, {"Parent": "t1,g1"}),
            feature("CDS", 10, 12, {"Parent": "t2,g1"})]
    result = extract(rows)
    assert result["transcript_id"] in {"t1", "t2"}
    assert result["transcript_id"] != "g1"
    assert result["transcript_count"] == 2
    assert result["selection"] == "longest_cds"
    # Tie-break unchanged: equal length, so t1 wins. Either way the selected CDS
    # is exactly one declared transcript's segment, never 1-3 stitched to 10-12.
    assert result["transcript_id"] == "t1"
    assert result["sequence"] == "ATG"
    assert result["segments"] == [{"start": 1, "end": 3, "phase": 0}]
    selected_t2 = extract(rows, transcript_id="t2")
    assert selected_t2["transcript_id"] == "t2"
    assert selected_t2["sequence"] == "AAA"
    assert selected_t2["segments"] == [{"start": 10, "end": 12, "phase": 0}]


def test_gff_parent_uses_declared_id_even_when_transcript_id_is_also_present():
    rows = [feature("mRNA", 1, 18, {"ID": "rna-t1", "Parent": "g1", "transcript_id": "t1"}),
            feature("CDS", 1, 3, {"Parent": "rna-t1", "gene_id": "g1", "transcript_id": "t1"})]
    result = extract(rows)
    assert result["transcript_id"] == "rna-t1"
    assert result["transcript_count"] == 1
    assert result["sequence"] == "ATG"


@pytest.mark.parametrize("rows", [
    [], [feature("exon", 1, 3, {"gene_id": "g1"})],
    [feature("CDS", 0, 3, {"Parent": "g1"})],
    [feature("CDS", 1, 99, {"Parent": "g1"})],
    [feature("CDS", 1, 3, {"Parent": "g1"}, ".")],
    [feature("CDS", 1, 6, {"Parent": "g1"}), feature("CDS", 4, 9, {"Parent": "g1"})],
    [feature("gene", 1, 3, {"ID": "g1"}), feature("gene", 7, 9, {"ID": "g1"})],
])
def test_invalid_or_missing_annotations_never_fall_back_to_genomic_sequence(rows):
    with pytest.raises(ValidationError):
        extract(rows)


def test_unknown_transcript_and_substring_gene_id_are_rejected():
    rows = [feature("CDS", 1, 3, {"gene_id": "g10", "transcript_id": "t1"})]
    with pytest.raises(ValidationError):
        extract(rows)
    with pytest.raises(ValidationError):
        extract(rows, gene_id="g10", transcript_id="missing")


def test_streamed_annotation_and_indexed_fasta_service(tmp_path):
    import json
    from types import SimpleNamespace

    from primer3.web.genome.fasta_stream import index_fasta
    from primer3.web.services.genome_service import GenomeService

    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nATGCCCTTTAAAGGGTAA\n", encoding="ascii")
    index = index_fasta(fasta)
    service = GenomeService(upload_repo=SimpleNamespace(genome_dir=lambda _: tmp_path))
    service._load_index = lambda _: (index, fasta)
    (tmp_path / "gff_features.json").write_text(json.dumps({"features": [
        feature("CDS", 1, 3, {"gene_id": "g1", "transcript_id": "t1"}),
        feature("CDS", 10, 18, {"gene_id": "g1", "transcript_id": "t1"}),
    ]}), encoding="utf-8")
    result = service.extract_gene_cds("test", "g1")
    assert result["sequence"] == "ATGAAAGGGTAA"
    assert result["genome_id"] == "test"
    assert result["fasta"].startswith(">t1 gene=g1")
    assert result["coordinate_system"] == "chromosome"


def test_cancellation_is_checked_before_annotation_scan():
    def cancelled():
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        extract_gene_cds(lambda: iter([feature("CDS", 1, 3, {"Parent": "g1"})]),
                         lambda *_: "ATG", {"chr1": 3}, "g1", checkpoint=cancelled)


def test_gene_cds_schema_rejects_empty_and_extra_fields():
    from pydantic import ValidationError as SchemaError

    from primer3.web.schemas.genome import GeneCdsRequest

    assert GeneCdsRequest(gene_id=" g1 ").gene_id == "g1"
    for payload in [{"gene_id": " "}, {"gene_id": "g 1"}, {"gene_id": "g1", "longest": False}]:
        with pytest.raises(SchemaError):
            GeneCdsRequest(**payload)


def test_http_route_submits_canonical_genome_and_transcript(monkeypatch):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from primer3.web.api.v1 import genome as api

    captured = {}
    service = SimpleNamespace(get_genome_info=lambda _: {"indexed": True, "genome_id": "canonical"},
                              extract_gene_cds=lambda **_: None)

    def submit(kind, fn, **kwargs):
        captured.update({"kind": kind, **kwargs})
        return SimpleNamespace(job_id="job-1", status="queued")

    monkeypatch.setattr(api, "get_genome_service", lambda: service)
    monkeypatch.setattr(api, "get_executor", lambda: SimpleNamespace(submit=submit))
    app = FastAPI()
    app.include_router(api.router, prefix="/api/v1")
    with TestClient(app) as client:
        response = client.post("/api/v1/genomes/alias/cds/extract", json={"gene_id": "g1", "transcript_id": "t1"})
        assert response.status_code == 202
        assert response.json()["job_id"] == "job-1"
        assert captured["genome_id"] == "canonical"
        assert captured["transcript_id"] == "t1"
        assert captured["metadata"]["genome_id"] == "canonical"
        assert client.post("/api/v1/genomes/alias/cds/extract", json={"gene_id": ""}).status_code == 422


def test_gene_attribute_id_resolves_declared_parent_id_regardless_of_row_order():
    rows = [feature("CDS", 1, 3, {"Parent": "t1"}),
            feature("mRNA", 1, 18, {"ID": "t1", "Parent": "gene:g1"}),
            feature("gene", 1, 18, {"ID": "gene:g1", "gene_id": "g1"})]
    assert extract(rows)["sequence"] == "ATG"


def test_duplicate_transcript_loci_and_cds_outside_transcript_are_rejected():
    transcript = feature("mRNA", 1, 3, {"ID": "t1", "Parent": "g1"})
    for rows in [[transcript, feature("mRNA", 7, 9, {"ID": "t1", "Parent": "g1"})],
                 [transcript, feature("CDS", 7, 9, {"Parent": "t1"})]]:
        with pytest.raises(ValidationError):
            extract(rows)
