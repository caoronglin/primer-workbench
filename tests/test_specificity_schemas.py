import pytest
from pydantic import ValidationError

from primer3.web.schemas.specificity import (
    MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS,
    BlastSpecificityRequest,
    BowtieSpecificityRequest,
)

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
        "untrusted_metadata": "x" * (MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS + 1),
    }]
    with pytest.raises(ValidationError, match="pair payload must not exceed"):
        BlastSpecificityRequest(genome_id=GENOME_ID, pairs=pairs)


def test_blast_schema_rejects_gap_budget_above_supported_limit():
    with pytest.raises(ValidationError):
        BlastSpecificityRequest(genome_id=GENOME_ID, pairs=PAIRS, max_gaps=2)
