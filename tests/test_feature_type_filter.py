"""P2-i backend half: the `type` parameter must actually filter annotations.

The context map's type filter reuses the existing `?type=` parameter, so the
service has to honour it for ordinary GFF types (gene, mRNA, exon, UTR, custom
types). Before this, only the legacy ``orf`` / ``bed`` / ``gff`` / ``cds``
selectors narrowed anything: every other value loaded all kinds and returned
them unfiltered, so a UI that said "showing gene only" would have been lying.
"""

from __future__ import annotations

import time

GFF = (
    "##gff-version 3\n"
    "chr1\ttest\tgene\t101\t400\t.\t+\t.\tID=g1\n"
    "chr1\ttest\tmRNA\t101\t400\t.\t+\t.\tID=g1-T1;Parent=g1\n"
    "chr1\ttest\texon\t101\t180\t.\t+\t.\tID=g1-E1;Parent=g1-T1\n"
    "chr1\ttest\tCDS\t104\t177\t.\t+\t0\tID=g1-C1;Parent=g1-T1\n"
    "chr1\ttest\tfive_prime_UTR\t101\t140\t.\t+\t.\tID=g1-U5;Parent=g1-T1\n"
    "chr1\ttest\tcustom_wobble\t300\t320\t.\t+\t.\tID=cw1\n"
    "chr2\ttest\tgene\t50\t300\t.\t-\t.\tID=g2\n"
    "chr2\ttest\tCDS\t53\t297\t.\t-\t0\tID=g2-C1;Parent=g2\n"
)
FASTA = ">chr1\n" + "ACGT" * 250 + "\n>chr2\n" + "ACGT" * 250 + "\n"


def _wait_indexed(client, genome_id: str) -> None:
    for _ in range(600):
        if client.get(f"/api/v1/genomes/{genome_id}").json().get("indexed"):
            return
        time.sleep(0.1)
    raise AssertionError("genome index did not finish")


def _annotated_genome(client) -> str:
    upload = client.post(
        "/api/v1/genomes",
        files={"file": ("ref.fa", FASTA.encode("utf-8"), "application/octet-stream")},
    )
    assert upload.status_code == 200, upload.text
    genome_id = upload.json()["genome_id"]
    _wait_indexed(client, genome_id)
    attach = client.post(
        f"/api/v1/genomes/{genome_id}/supporting-files",
        files={"annotation": ("genes.gff3", GFF.encode("utf-8"), "text/plain")},
        data={"annotation_type": "gff3"},
    )
    assert attach.status_code == 200, attach.text
    return genome_id


def _types_of(client, genome_id: str, feature_type: str) -> list[str]:
    response = client.get(
        f"/api/v1/genomes/{genome_id}/features",
        params={"type": feature_type, "track": "reference", "page_size": 500},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return [item["type"] for item in body["items"]]


def test_type_gene_returns_only_gene_records(client):
    genome_id = _annotated_genome(client)
    items = _types_of(client, genome_id, "gene")
    assert items, "gene filter returned nothing"
    assert set(items) == {"gene"}


def test_type_exon_and_custom_types_are_matched_verbatim(client):
    genome_id = _annotated_genome(client)
    assert set(_types_of(client, genome_id, "exon")) == {"exon"}
    assert set(_types_of(client, genome_id, "custom_wobble")) == {"custom_wobble"}
    # GFF type spellings differ in case; the filter must not depend on them.
    assert set(_types_of(client, genome_id, "five_prime_UTR")) == {"five_prime_UTR"}
    assert set(_types_of(client, genome_id, "FIVE_PRIME_UTR")) == {"five_prime_UTR"}


def test_type_filter_narrows_the_reported_total(client):
    genome_id = _annotated_genome(client)

    def body(params: dict) -> dict:
        response = client.get(f"/api/v1/genomes/{genome_id}/features", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    everything = body({"track": "reference", "page_size": 500})
    genes = body({"track": "reference", "type": "gene", "page_size": 500})
    assert genes["total"] == len(genes["items"])
    assert genes["total"] == 2  # one gene per sequence
    assert genes["total"] < everything["total"]
    # total_pages must follow the filtered set, not the unfiltered one.
    assert genes["total_pages"] == 1


def test_type_filter_keeps_the_ancestor_closure(client):
    genome_id = _annotated_genome(client)
    response = client.get(
        f"/api/v1/genomes/{genome_id}/features",
        params={"type": "exon", "track": "reference", "include_ancestors": "true", "page_size": 500},
    )
    body = response.json()
    kinds = {item["type"] for item in body["items"]}
    # The exon is the filter; its parents arrive through the ancestor closure.
    assert "exon" in kinds
    assert {"mRNA", "gene"} <= kinds
    assert body["annotation_context"]["ancestors_included"] >= 1


def test_legacy_format_selectors_still_work(client):
    genome_id = _annotated_genome(client)
    # `cds` keeps its documented meaning: CDS records and derived ORF records.
    kinds = set(_types_of(client, genome_id, "cds"))
    assert kinds == {"CDS"}
    # No type at all means "everything".
    everything = client.get(
        f"/api/v1/genomes/{genome_id}/features", params={"track": "reference", "page_size": 500}
    ).json()
    assert everything["total"] > 2


def test_catalog_and_filter_agree_on_the_counts(client):
    genome_id = _annotated_genome(client)
    catalog = client.get(f"/api/v1/genomes/{genome_id}/feature-types").json()
    assert catalog["available"] is True
    for row in catalog["types"]:
        filtered = client.get(
            f"/api/v1/genomes/{genome_id}/features",
            params={"track": "reference", "type": row["type"], "page_size": 500},
        ).json()
        assert filtered["total"] == row["count"], (
            f"catalog says {row['type']}={row['count']} but the query returned {filtered['total']}"
        )
