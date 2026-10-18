"""P3: virtual restriction digestion for the cloning check.

Two separable contracts are pinned here.

1. The topology maths is ours, not Biopython's: linear fragment lengths must
   sum to the template, a circle with zero cuts stays circular, a circle with
   one cut becomes a single full-length linear fragment, and n cuts on a circle
   give n fragments. These are pure functions and are always tested, whether or
   not the enzyme library is installed.

2. The enzyme library is Biopython, an *optional* extra. When it is missing the
   endpoint must say `available: false` and explain itself; it must never
   report an empty digestion as a clean result. When it is present the cuts are
   cross-checked against Biopython's own fragment boundaries, so a derived
   coordinate that Biopython's independent code path does not agree with is
   reported as unverified rather than confirmed.

Enzyme cut positions in this contract are 0-based half-open offsets into the
submitted sequence: `top_strand_cut` is the number of bases before the cut on
the top strand, and `bottom_strand_cut` is the same for the bottom strand.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from primer3.web.app import create_app
from primer3.web.schemas.cloning import DIGEST_COORDINATE_SYSTEM, DigestRequest
from primer3.web.services.cloning_service import (
    CloningService,
    DigestUnavailableError,
    plan_fragments,
    resolve_enzyme,
)


def _has_biopython() -> bool:
    try:
        import Bio.Restriction  # noqa: F401
    except ModuleNotFoundError:
        return False
    return True


requires_biopython = pytest.mark.skipif(
    not _has_biopython(), reason="engine=unavailable: Biopython is the optional `cloning` extra"
)


# --------------------------------------------------------------------------
# 1. Topology maths — ours, always tested
# --------------------------------------------------------------------------


def test_linear_no_cut_is_one_full_length_fragment():
    plan = plan_fragments([], topology="linear", length=100)
    assert plan["fragment_count"] == 1
    assert plan["fragments"] == [
        {"index": 0, "start": 0, "end": 100, "length": 100, "topology": "linear"},
    ]
    assert plan["lengths_sum"] == 100
    assert plan["state"] == "linear"


def test_linear_two_cuts_split_into_three_fragments_summing_to_length():
    plan = plan_fragments([5, 40], topology="linear", length=100)
    assert plan["fragment_count"] == 3
    assert [f["length"] for f in plan["fragments"]] == [5, 35, 60]
    assert plan["lengths_sum"] == 100


def test_linear_unsorted_and_duplicate_cuts_are_normalised():
    plan = plan_fragments([40, 5, 5], topology="linear", length=100)
    assert [f["start"] for f in plan["fragments"]] == [0, 5, 40]
    assert plan["lengths_sum"] == 100


def test_linear_cut_at_a_terminus_is_rejected():
    # 0 and L are molecule ends, not cut sites; accepting them would silently
    # invent a zero-length fragment.
    for bad in ([0], [100], [-1], [101]):
        with pytest.raises(ValueError):
            plan_fragments(bad, topology="linear", length=100)


def test_circular_zero_cuts_stay_one_circular_fragment():
    plan = plan_fragments([], topology="circular", length=100)
    assert plan["fragment_count"] == 1
    assert plan["fragments"] == [
        {"index": 0, "start": 0, "end": 100, "length": 100, "topology": "circular"},
    ]
    assert plan["state"] == "circular"


def test_circular_one_cut_linearises_to_a_single_full_length_fragment():
    plan = plan_fragments([30], topology="circular", length=100)
    assert plan["fragment_count"] == 1
    assert plan["fragments"] == [
        {"index": 0, "start": 30, "end": 130, "length": 100, "topology": "linear"},
    ]
    assert plan["state"] == "linearized"


def test_circular_three_cuts_give_three_fragments_that_wrap_the_origin():
    plan = plan_fragments([70, 20, 45], topology="circular", length=100)
    assert plan["fragment_count"] == 3
    assert [(f["start"], f["end"], f["length"]) for f in plan["fragments"]] == [
        (20, 45, 25),
        (45, 70, 25),
        (70, 120, 50),  # wraps the origin: 70..100 + 0..20
    ]
    assert plan["lengths_sum"] == 100


def test_circular_cut_position_zero_is_allowed_but_length_is_not():
    assert plan_fragments([0], topology="circular", length=100)["fragments"][0]["start"] == 0
    with pytest.raises(ValueError):
        plan_fragments([100], topology="circular", length=100)


def test_plan_rejects_unknown_topology():
    with pytest.raises(ValueError):
        plan_fragments([1], topology="plasmid", length=10)


# --------------------------------------------------------------------------
# 2. Enzyme resolution — an unknown name is never silently dropped
# --------------------------------------------------------------------------


@requires_biopython
def test_resolve_enzyme_is_case_insensitive():
    assert resolve_enzyme("ecori").name == "EcoRI"
    assert resolve_enzyme("  BamHI ").name == "BamHI"


@requires_biopython
def test_resolve_enzyme_rejects_unknown_names():
    with pytest.raises(DigestUnavailableError) as excinfo:
        resolve_enzyme("NotAnEnzyme")
    assert "NotAnEnzyme" in str(excinfo.value)


@requires_biopython
def test_type_enzymes_report_a_capability_instead_of_a_guess():
    for name in ("BsaI", "BsmBI"):
        assert resolve_enzyme(name).capability == "unverified_type_ijs"


@requires_biopython
def test_conventional_type_ii_enzymes_are_supported():
    for name in ("EcoRI", "BamHI", "HindIII", "SmaI", "KpnI", "XhoI"):
        assert resolve_enzyme(name).capability == "supported"


# --------------------------------------------------------------------------
# 3. Digest against a hand-computed oracle
# --------------------------------------------------------------------------

# G^AATTC  ->  top cut after the first G (offset 1 from the site start),
#              4 nt 5' overhang ("AATT"), so the bottom strand cuts 4 earlier.
ECORI_SITE = "GAATTC"
ECORI_TEMPLATE = "AAAAGAATTCAAAAGAATTCTTT"  # 23 nt, sites at 4 and 14
ECORI_TOP_CUTS = (5, 15)
ECORI_BOTTOM_CUTS = (1, 11)


def test_request_requires_exactly_one_sequence_source():
    with pytest.raises(ValueError):
        DigestRequest(sequence="", enzymes=["EcoRI"])
    with pytest.raises(ValueError):
        DigestRequest(sequence="ACGT", template_id="abc", enzymes=["EcoRI"])
    with pytest.raises(ValueError):
        DigestRequest(template_id="abc", enzymes=[])
    # Exactly one source is accepted.
    assert DigestRequest(sequence="ACGT", enzymes=["EcoRI"]).template_id is None
    assert DigestRequest(template_id="abc", enzymes=["EcoRI"]).sequence is None


@requires_biopython
def test_digest_reports_hand_computed_cuts_fragments_and_overhang():
    result = CloningService().digest(
        DigestRequest(sequence=ECORI_TEMPLATE, topology="linear", enzymes=["EcoRI"]).model_dump()
    )
    assert result["coordinate_system"] == DIGEST_COORDINATE_SYSTEM
    assert result["topology"] == "linear"
    assert result["sequence_length"] == len(ECORI_TEMPLATE)
    assert result["engine"]["available"] is True
    assert result["engine"]["name"] == "biopython-restriction"

    (enzyme,) = result["enzymes"]
    assert enzyme["name"] == "EcoRI"
    assert enzyme["site"] == ECORI_SITE
    assert enzyme["elucidate"] == "G^AATT_C"
    assert enzyme["overhang"] == -4
    assert enzyme["overhang_sequence"] == "AATT"
    assert enzyme["capability"] == "supported"
    assert [(c["top_strand_cut"], c["bottom_strand_cut"]) for c in enzyme["cuts"]] == list(
        zip(ECORI_TOP_CUTS, ECORI_BOTTOM_CUTS)
    )
    assert [c["recognition_start"] for c in enzyme["cuts"]] == [4, 14]
    assert [c["recognition_end"] for c in enzyme["cuts"]] == [10, 20]
    assert [f["length"] for f in enzyme["fragments"]] == [5, 10, 8]
    assert sum(f["length"] for f in enzyme["fragments"]) == len(ECORI_TEMPLATE)
    # Two cleavage events: this enzyme does not have a unique site here.
    assert enzyme["unique_site"] is False
    assert enzyme["cut_count"] == 2


@requires_biopython
def test_single_site_enzyme_reports_a_unique_site():
    single = "AAAAGAATTCTTT"  # 13 nt, one GAATTC at 4 -> cut after position 5
    result = CloningService().digest(
        DigestRequest(sequence=single, topology="linear", enzymes=["EcoRI"]).model_dump()
    )
    (enzyme,) = result["enzymes"]
    assert enzyme["cut_count"] == 1
    assert enzyme["unique_site"] is True
    assert [f["length"] for f in enzyme["fragments"]] == [5, 8]
    assert sum(f["length"] for f in enzyme["fragments"]) == len(single)


@requires_biopython
def test_blunt_and_three_prime_overhang_enzymes_report_their_own_strand_cuts():
    # SmaI CCC|GGG sits at offset 4 with no overhang; KpnI G_GTAC^C sits at
    # offset 16 and leaves a 4 nt 3' overhang, so its bottom-strand cut lands on
    # the far end of this 25 nt template.
    result = CloningService().digest(
        DigestRequest(sequence="AAAACCCGGGTTTAAAGGTACCTTT", topology="linear",
                      enzymes=["SmaI", "KpnI"]).model_dump()
    )
    by_name = {e["name"]: e for e in result["enzymes"]}
    sma = by_name["SmaI"]["cuts"][0]
    assert (sma["recognition_start"], sma["recognition_end"]) == (4, 10)
    assert (sma["top_strand_cut"], sma["bottom_strand_cut"]) == (7, 7)
    assert by_name["SmaI"]["overhang"] == 0
    assert by_name["SmaI"]["overhang_sequence"] == ""
    kpn = by_name["KpnI"]["cuts"][0]
    assert (kpn["recognition_start"], kpn["recognition_end"]) == (16, 22)
    assert (kpn["top_strand_cut"], kpn["bottom_strand_cut"]) == (21, 25)
    assert by_name["KpnI"]["overhang"] == 4
    assert by_name["KpnI"]["overhang_sequence"] == "GTAC"


@requires_biopython
def test_circular_digest_of_a_single_cut_is_a_full_length_linear_fragment():
    single = "AAAAGAATTCTTT"  # 13 nt circle with one EcoRI site
    result = CloningService().digest(
        DigestRequest(sequence=single, topology="circular", enzymes=["EcoRI"]).model_dump()
    )
    (enzyme,) = result["enzymes"]
    assert enzyme["cut_count"] == 1
    assert enzyme["fragments"] == [
        {"index": 0, "start": 5, "end": 18, "length": 13, "topology": "linear"},
    ]
    assert enzyme["fragment_plan"]["state"] == "linearized"


@requires_biopython
def test_circular_digest_of_two_cuts_keeps_both_fragments():
    result = CloningService().digest(
        DigestRequest(sequence=ECORI_TEMPLATE, topology="circular", enzymes=["EcoRI"]).model_dump()
    )
    (enzyme,) = result["enzymes"]
    assert enzyme["cut_count"] == 2
    assert [f["length"] for f in enzyme["fragments"]] == [10, 13]
    assert sum(f["length"] for f in enzyme["fragments"]) == len(ECORI_TEMPLATE)


@requires_biopython
def test_circular_digest_without_any_site_stays_a_single_circular_fragment():
    result = CloningService().digest(
        DigestRequest(sequence="AAAACCCCGGGGTTTT", topology="circular", enzymes=["EcoRI"]).model_dump()
    )
    (enzyme,) = result["enzymes"]
    assert enzyme["cut_count"] == 0
    assert enzyme["unique_site"] is False
    assert enzyme["fragments"] == [
        {"index": 0, "start": 0, "end": 16, "length": 16, "topology": "circular"},
    ]
    assert enzyme["fragment_plan"]["state"] == "circular"


@requires_biopython
def test_type_ijs_enzyme_is_reported_unverified_and_yields_no_confirmed_cuts():
    # BsaI cuts outside its recognition site, on both strands, one base apart in
    # the fixture below. Until that geometry has its own oracle the endpoint
    # must not present it as a confirmed result.
    result = CloningService().digest(
        DigestRequest(sequence="AAAAGGTCTCNNNNACGTAAA", topology="linear", enzymes=["BsaI"]).model_dump()
    )
    (enzyme,) = result["enzymes"]
    assert enzyme["capability"] == "unverified_type_ijs"
    assert enzyme["cuts"] == []
    assert enzyme["unique_site"] is False
    assert any("Type IIS" in m for m in enzyme["messages"])


@requires_biopython
def test_ambiguous_template_is_flagged_and_never_counts_as_unique():
    result = CloningService().digest(
        DigestRequest(sequence="NNNAGAATTCTTTN", topology="linear", enzymes=["EcoRI"]).model_dump()
    )
    (enzyme,) = result["enzymes"]
    assert result["ambiguous_bases"] == 4
    assert enzyme["cut_count"] == 1  # the site is still reported
    assert enzyme["unique_site"] is False  # but it is not a confirmed unique site
    assert any("non-ACGT" in message for message in enzyme["messages"])
    assert any("non-ACGT" in warning for warning in result["warnings"])


def test_missing_engine_reports_unavailable_instead_of_an_empty_success(monkeypatch):
    def _missing():
        raise DigestUnavailableError(
            "The virtual cloning check needs Biopython, which ships as the optional `cloning` "
            "extra. Original error: No module named 'Bio'"
        )

    service = CloningService()
    monkeypatch.setattr(service, "_enzyme_library", _missing)
    result = service.digest(
        DigestRequest(sequence="ACGTACGTACGT", topology="linear", enzymes=["EcoRI"]).model_dump()
    )
    assert result["status"] == "unavailable"
    assert result["engine"]["available"] is False
    assert result["enzymes"] == []
    assert "Bio" in result["engine"]["error"]


# --------------------------------------------------------------------------
# 4. HTTP contract
# --------------------------------------------------------------------------


def test_digest_request_needs_exactly_one_source():
    client = TestClient(create_app())
    assert client.post("/api/v1/cloning/digest", json={"enzymes": ["EcoRI"]}).status_code == 422
    assert client.post(
        "/api/v1/cloning/digest", json={"sequence": "ACGT", "template_id": "abc", "enzymes": ["EcoRI"]}
    ).status_code == 422
    assert client.post(
        "/api/v1/cloning/digest", json={"sequence": "ACGT", "enzymes": []}
    ).status_code == 422
    assert client.post("/api/v1/cloning/digest", json={"enzymes": ["EcoRI"]}).json()["error"][
        "code"
    ] == "validation_error"


@requires_biopython
def test_digest_endpoint_returns_a_result_inline():
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/cloning/digest",
        json={"sequence": ECORI_TEMPLATE, "topology": "linear", "enzymes": ["EcoRI"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["coordinate_system"] == DIGEST_COORDINATE_SYSTEM
    assert body["enzymes"][0]["name"] == "EcoRI"


def test_unknown_enzyme_is_a_422_not_a_silent_skip():
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/cloning/digest",
        json={"sequence": ECORI_TEMPLATE, "topology": "linear", "enzymes": ["NotAnEnzyme"]},
    )
    assert response.status_code == 422, response.text
    assert "NotAnEnzyme" in response.json()["error"]["message"]


@requires_biopython
def test_enzyme_catalog_lists_sites_and_flags_type_ijs():
    client = TestClient(create_app())
    response = client.get("/api/v1/cloning/enzymes")
    assert response.status_code == 200, response.text
    by_name = {e["name"]: e for e in response.json()["enzymes"]}
    assert by_name["EcoRI"]["site"] == "GAATTC"
    assert by_name["EcoRI"]["elucidate"] == "G^AATT_C"
    assert by_name["EcoRI"]["overhang"] == -4
    assert by_name["BsaI"]["capability"] == "unverified_type_ijs"
    assert by_name["EcoRI"]["capability"] == "supported"


@pytest.mark.parametrize("selected", ["first", "second"])
@requires_biopython
def test_saved_multirecord_template_digest_matches_pasted(tmp_path, monkeypatch, selected):
    """保存模板必须消费被跳过的序列，且结果与同一条粘贴序列一致。"""
    from types import SimpleNamespace

    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service

    path = tmp_path / "templates.fa"
    sequences = {"first": "AAAAACCCCC", "second": ECORI_TEMPLATE}
    path.write_text("".join(f">{name}\n{sequence}\n" for name, sequence in sequences.items()))
    monkeypatch.setattr(upload_repository, "get_upload_repository", lambda: SimpleNamespace(get_path=lambda _: path))
    monkeypatch.setattr(genome_service, "get_genome_service", lambda: SimpleNamespace(
        get_genome_info=lambda _: {"genome_id": "reference", "seqids": list(sequences)}))
    service = CloningService()
    actual = service.digest({"template_id": "reference", "seqid": selected, "enzymes": ["EcoRI"]})
    expected = service.digest({"sequence": sequences[selected], "enzymes": ["EcoRI"]})
    assert actual["enzymes"] == expected["enzymes"]
    assert actual["sequence_length"] == len(sequences[selected])
    assert actual["source"]["seqid"] == selected


def test_saved_digest_template_enforces_same_size_limit_as_pasted(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from primer3.web.repositories import upload_repository
    from primer3.web.schemas.cloning import MAX_DIGEST_SEQUENCE_LENGTH
    from primer3.web.services import genome_service

    path = tmp_path / "oversize.fa"
    with path.open("wb") as handle:
        handle.write(b">large\n")
        handle.write(b"A" * (MAX_DIGEST_SEQUENCE_LENGTH + 1))
    monkeypatch.setattr(upload_repository, "get_upload_repository", lambda: SimpleNamespace(get_path=lambda _: path))
    monkeypatch.setattr(genome_service, "get_genome_service", lambda: SimpleNamespace(
        get_genome_info=lambda _: {"seqids": ["large"]}))
    with pytest.raises(ValueError, match="2000000"):
        CloningService()._resolve_template(DigestRequest(template_id="reference", enzymes=["EcoRI"]))
