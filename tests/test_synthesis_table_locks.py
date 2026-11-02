"""Frozen offline acceptance, distinct from production table admission."""

import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from primer3.web.services import synthesis_service as service

FIXTURE = Path(__file__).parent / "fixtures" / "synthesis_tables.json"


def test_default_table_drift_is_rejected_instead_of_merely_reported(monkeypatch):
    table, _, _ = service.codon_table_snapshot()
    drifted = copy.deepcopy(table)
    drifted["L"]["CTA"] += 0.01
    monkeypatch.setattr(
        service,
        "_load_engine",
        lambda: {
            "CodonOptimize": lambda **kwargs: SimpleNamespace(codon_usage_table=drifted),
        },
    )
    with pytest.raises(service.SynthesisEngineUnavailableError, match="digest|locked"):
        service.codon_table_snapshot()


def test_drift_is_blocked_at_http_submission_before_enqueue(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from primer3.web import create_app
    from primer3.web.api.v1 import synthesis

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    table, _, _ = service.codon_table_snapshot()
    table["L"]["CTA"] += 0.01
    monkeypatch.setattr(
        service,
        "_load_engine",
        lambda: {
            "CodonOptimize": lambda **kwargs: SimpleNamespace(codon_usage_table=table),
        },
    )
    monkeypatch.setattr(synthesis, "get_executor", lambda: pytest.fail("drift admitted to executor"))
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/synthesis/optimize", json={"input_kind": "protein", "sequence": "MKT", "seed": 7}
        )
        assert response.status_code == 422, response.text
        assert "digest" in response.json()["error"]["message"]
        assert "job_id" not in response.json()


@pytest.mark.parametrize("code", ["2", "Vertebrate Mitochondrial"])
def test_offline_genetic_table_acceptance_does_not_expand_production_allowlist(code):
    from primer3.web.schemas.synthesis import SynthesisRequest

    with pytest.raises(ValueError, match="standard"):
        SynthesisRequest(input_kind="cds", sequence="ATGTGA", genetic_code=code)


def load_fixture():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["usage"]["e_coli"]["sha256"] == "5086d4fdfd4ec441d9e0ce0cb08e313a8d0396b6c767c6af97ebd62a0f373e86"
    assert data["usage"]["s_cerevisiae"]["sha256"] == "44f938e5e10b9b22b9689cf55972ee15f4e99c3ef81e85ecbc25b1c99bd1f47d"
    assert data["genetic"]["2"]["sha256"] == "ca5cfad233a7ffffb284eafa93b11a75300eb19fb283f059a4cd0c8826c84716"
    return data


def test_offline_usage_tables_match_frozen_data_and_standard_code():
    from Bio.Data import CodonTable
    from dnachisel import CodonOptimize

    data = load_fixture()
    standard = CodonTable.unambiguous_dna_by_id[1]
    for species, record in data["usage"].items():
        table = record["table"]
        assert len({codon for codons in table.values() for codon in codons}) == 64
        assert sum(len(codons) for codons in table.values()) == 64
        for amino_acid, codons in table.items():
            # Shipped frequencies are rounded to two decimals; do not renormalize.
            assert sum(codons.values()) == pytest.approx(1.0, abs=0.005 * len(codons))
            assert all(value == round(value, 2) for value in codons.values())
            for codon, frequency in codons.items():
                assert 0 <= frequency <= 1
                expected = "*" if codon in standard.stop_codons else standard.forward_table[codon]
                assert amino_acid == expected
        live = CodonOptimize(species=species).codon_usage_table
        assert {aa: codons for aa, codons in live.items() if len(aa) == 1} == table
        plain = {aa: dict(sorted(codons.items())) for aa, codons in sorted(table.items())}
        assert hashlib.sha256(repr(plain).encode()).hexdigest() == record["sha256"]


def test_nonstandard_code_all_64_codons_pass_independent_translation_offline(monkeypatch):
    import socket

    from Bio.Seq import Seq
    from dnachisel import DnaOptimizationProblem, EnforceTranslation

    def no_network(*args, **kwargs):
        raise AssertionError("offline acceptance attempted network access")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    record = load_fixture()["genetic"]["2"]
    mapping = record["codons"]
    assert len(mapping) == 64
    assert (
        hashlib.sha256(json.dumps(mapping, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        == record["sha256"]
    )
    for codon, expected in mapping.items():
        assert str(Seq(codon).translate(table=2)) == expected
        problem = DnaOptimizationProblem(
            sequence=codon,
            constraints=[
                EnforceTranslation(translation=expected, genetic_table="Vertebrate Mitochondrial"),
            ],
            logger=None,
        )
        assert problem.all_constraints_pass()
    differences = {codon for codon, aa in mapping.items() if str(Seq(codon).translate(table=1)) != aa}
    assert differences == {"ATA", "TGA", "AGA", "AGG"}


def test_yeast_objective_offline_acceptance_and_wrong_table_ablation(monkeypatch):
    import socket

    from Bio.Seq import Seq
    from dnachisel import CodonOptimize, DnaOptimizationProblem, EnforceTranslation

    monkeypatch.setattr(socket.socket, "connect", lambda *args, **kwargs: pytest.fail("network used"))
    tables = load_fixture()["usage"]
    yeast = tables["s_cerevisiae"]["table"]
    ecoli = tables["e_coli"]["table"]
    protein = "ACDEFGHIKLMNPQRSTVWY" * 3 + "*"
    baseline = "".join(min(yeast[aa]) for aa in protein)
    products = {}
    for name, table in (("yeast", yeast), ("ecoli", ecoli)):
        problem = DnaOptimizationProblem(
            sequence=baseline,
            constraints=[
                EnforceTranslation(translation=protein),
            ],
            objectives=[CodonOptimize(codon_usage_table=table)],
            logger=None,
        )
        problem.resolve_constraints()
        problem.optimize()
        assert str(Seq(problem.sequence).translate(table=1)) == protein
        products[name] = problem.sequence
        for offset, aa in enumerate(protein):
            codon = problem.sequence[offset * 3 : offset * 3 + 3]
            assert table[aa][codon] == max(table[aa].values())
    assert products["yeast"] != products["ecoli"], "wrong-table substitution was not observable"
    assert any(
        yeast[aa][products["ecoli"][i * 3 : i * 3 + 3]] < max(yeast[aa].values()) for i, aa in enumerate(protein)
    )
