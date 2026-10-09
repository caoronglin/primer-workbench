import pytest
from pydantic import ValidationError

from primer3.web.schemas.specificity import BlastSpecificityRequest, BowtieSpecificityRequest

GENOME_ID = "a" * 64
PAIRS = [{"left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA"}]


def test_bowtie_schema_defaults_match_service_defaults():
    request = BowtieSpecificityRequest(genome_id=GENOME_ID, pairs=PAIRS)
    assert request.max_mismatches == 3
    assert request.max_amplicon_length == 2000


def test_blast_schema_exposes_independent_mismatch_gap_and_hsp_defaults():
    request = BlastSpecificityRequest(genome_id=GENOME_ID, pairs=PAIRS)
    assert (request.max_mismatches, request.max_gaps, request.max_amplicon_length, request.max_hsps) == (2, 1, 2000, 3)




@pytest.mark.parametrize("schema", [BowtieSpecificityRequest, BlastSpecificityRequest])
def test_specificity_schema_rejects_oversized_primer_sequences(schema):
    pairs = [{"left_sequence": "A" * 1001, "right_sequence": "TGCATGCA"}]
    with pytest.raises(ValidationError, match="must not exceed 1000 bases"):
        schema(genome_id=GENOME_ID, pairs=pairs)


def test_specificity_schema_rejects_oversized_nested_pair_payload():
    pairs = [{
        "left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA",
        "untrusted_metadata": "x" * 1_000_001,
    }]
    with pytest.raises(ValidationError, match="pair payload must not exceed"):
        BlastSpecificityRequest(genome_id=GENOME_ID, pairs=pairs)


def test_blast_schema_rejects_gap_budget_above_supported_limit():
    with pytest.raises(ValidationError):
        BlastSpecificityRequest(genome_id=GENOME_ID, pairs=PAIRS, max_gaps=2)


@pytest.mark.parametrize("target", [
    {"seqid": "chr1"},
    {"seqid": "chr1", "left_start": 101},
    {"left_start": 101, "right_end": 220},
    {"seqid": "chr1", "left_start": 0, "right_end": 220},
    {"seqid": "chr1", "left_start": 300, "right_end": 220},
    {"seqid": "chr1", "left_start": True, "right_end": 220},
])
def test_blast_rejects_partial_or_invalid_expected_target(target):
    pairs = [{**PAIRS[0], "expected_target": target}]
    with pytest.raises(ValidationError, match="expected_target"):
        BlastSpecificityRequest(genome_id=GENOME_ID, pairs=pairs)


def test_blast_accepts_complete_expected_target():
    target = {"seqid": "chr1", "left_start": 101, "right_end": 220, "product_size": 120}
    request = BlastSpecificityRequest(genome_id=GENOME_ID, pairs=[{**PAIRS[0], "expected_target": target}])
    assert request.pairs[0]["expected_target"] == target
