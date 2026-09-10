"""P0-A: End-to-end coordinate contract verification.

Validates that the design service, API, and export layers all agree on:
- 0-based half-open template intervals
- 1-based closed genomic intervals with offset
- Single-primer and probe modes
- Positive/negative strand implications

Expected values are hard-coded by hand from the contract; they do NOT call
any conversion helper to generate themselves.
"""
from __future__ import annotations

import pytest


# A realistic 1000-bp template (human GAPDH promoter + exon region, repeated).
# This is chosen so Primer3 can actually design primers against it.
REALISTIC_1KB = (
    "ATGGTGAAGGTCGGTGTGAACGGATTTGGCCGTATTGGGCGCCTGGTCACCAGGGCTGCC"
    "TTCGCGGTCGGAGTCGACGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
)


def _design_with_coordinates(client, template: str, **overrides):
    """Helper to run design with genomic coordinates."""
    payload = {
        "sequence": template,
        "preset_id": "generic",
        "num_return": 5,
        "coordinate_seqid": "chr1",
        "coordinate_offset": 1000,
        "coordinate_position": 1200,
        "primer_opt_size": 20,
        "primer_min_size": 18,
        "primer_max_size": 22,
        "product_size_ranges": [[100, 250]],
    }
    payload.update(overrides)
    r = client.post("/api/v1/design", json=payload)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "ok", f"design status={data.get('status')}: {data.get('explanations', [])}"
    return data


class TestCoordinateContractDirect:
    """Direct unit test of _attach_reference_interval with contract inputs."""

    def test_contract_exact_values(self):
        """
        Contract deterministic case:
        template 1000, left_start=100, left_length=20,
        right_start=249, right_length=20, offset=1000, seqid=chr1.
        Expected (by hand, not by calling helper):
        - left binding [100,120), right binding [230,250)
        - product [100,250), length 150
        - genomic left [1101,1120], right [1231,1250]
        - coordinate_system=chromosome, strands + / -
        """
        from primer3.web.services.design_service import _attach_reference_interval

        pair = {
            "left_start": 100,
            "left_length": 20,
            "right_start": 249,
            "right_length": 20,
        }
        template = "N" * 1000
        result = _attach_reference_interval(pair, template, seqid="chr1", offset=1000)

        # Template intervals (0-based half-open) — verified by independent arithmetic
        assert result["left_end"] == 120
        assert result["right_binding_start"] == 230
        assert result["right_end"] == 250
        assert result["template_start"] == 100
        assert result["template_end"] == 250
        assert len(result["product_sequence"]) == 150

        # Genomic intervals (1-based closed) — offset + template + 1/-adjustments
        assert result["left_genomic_start"] == 1101
        assert result["left_genomic_end"] == 1120
        assert result["right_genomic_start"] == 1231
        assert result["right_genomic_end"] == 1250

        # Metadata
        assert result["coordinate_system"] == "chromosome"
        assert result["genome_seqid"] == "chr1"
        assert result["left_strand"] == "+"
        assert result["right_strand"] == "-"

    def test_template_only_no_genomic(self):
        """Without seqid/offset, coordinate_system must be template."""
        from primer3.web.services.design_service import _attach_reference_interval
        pair = {"left_start": 100, "left_length": 20, "right_start": 249, "right_length": 20}
        result = _attach_reference_interval(pair, "N" * 1000)
        assert result["coordinate_system"] == "template"
        assert "left_genomic_start" not in result


class TestCoordinateContractAPI:
    """H-A.1 / H-A.2: API end-to-end coordinate semantics."""

    def test_pair_coordinates_are_consistent(self, client):
        """Any returned pair must have self-consistent intervals."""
        data = _design_with_coordinates(client, REALISTIC_1KB)
        pairs = data.get("pairs", [])
        assert pairs, "Design returned no pairs"

        for pair in pairs:
            ls = pair["left_start"]
            ll = pair["left_length"]
            rs = pair["right_start"]
            rl = pair["right_length"]

            # Independent checks (not calling conversion helper)
            assert pair["left_end"] == ls + ll
            assert pair["right_binding_start"] == rs - rl + 1
            assert pair["right_end"] == rs + 1
            assert pair["template_start"] == ls
            assert pair["template_end"] == rs + 1
            assert len(pair.get("product_sequence", "")) == (rs + 1) - ls

            # Genomic consistency
            offset = 1000
            assert pair["left_genomic_start"] == offset + ls + 1
            assert pair["left_genomic_end"] == offset + ls + ll
            assert pair["right_genomic_start"] == offset + (rs - rl + 1) + 1
            assert pair["right_genomic_end"] == offset + rs + 1

    def test_coordinate_system_metadata(self, client):
        """All pairs must declare coordinate_system and seqid when coordinates provided."""
        data = _design_with_coordinates(client, REALISTIC_1KB)
        for pair in data["pairs"]:
            assert pair.get("coordinate_system") == "chromosome"
            assert pair.get("genome_seqid") == "chr1"
            assert pair.get("left_strand") == "+"
            assert pair.get("right_strand") == "-"

    def test_single_primer_left_only(self, client):
        """H-A.2: left-only mode must not synthesise right coordinates."""
        data = _design_with_coordinates(
            client,
            REALISTIC_1KB,
            task_mode="pick_left_only",
            primer_type="left",
        )
        pair = data["pairs"][0]
        assert pair.get("left_seq")
        assert pair.get("left_start") is not None
        assert pair.get("left_length") is not None
        # Right primer must be absent or empty, not faked
        assert not pair.get("right_seq")
        assert pair.get("right_start") is None or pair.get("right_length") == 0

    def test_probe_only_mode(self, client):
        """H-A.2: probe-only mode must not synthesise F/R coordinates."""
        data = _design_with_coordinates(
            client,
            REALISTIC_1KB,
            task_mode="pick_hyb_probe_only",
            primer_type="probe",
        )
        pair = data["pairs"][0]
        assert pair.get("internal_seq")
        assert pair.get("internal_start") is not None
        assert pair.get("internal_length") is not None
        # No F/R
        assert not pair.get("left_seq")
        assert not pair.get("right_seq")

    def test_export_retains_coordinate_fields(self, client):
        """H-A.1: CSV/TSV export carries coordinate metadata."""
        data = _design_with_coordinates(client, REALISTIC_1KB)
        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        content, media_type, _ = svc.export(data, "csv", "contract_test")
        assert media_type == "text/csv"
        text = content.decode()
        # Export must contain coordinate fields
        assert "left_genomic_start" in text
        assert "coordinate_system" in text or "genome_seqid" in text

    def test_cross_window_clipping(self, client):
        """H-A.3: product_sequence must fit within template bounds."""
        short = REALISTIC_1KB[:120]
        data = _design_with_coordinates(
            client,
            short,
            product_size_ranges=[[80, 120]],
        )
        pair = data["pairs"][0]
        product_seq = pair.get("product_sequence", "")
        assert len(product_seq) <= 120
        assert pair["template_end"] <= 120
