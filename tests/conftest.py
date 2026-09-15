"""Pytest fixtures for primer-web v2 tests."""
import os
import sys
from pathlib import Path

import pytest

# Ensure project root is on path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Use a temp data directory for tests
os.environ.setdefault("PRIMER_DATA_DIR", str(ROOT / "primer-data-test"))


@pytest.fixture(scope="session")
def client():
    """FastAPI TestClient that can be reused across the test session."""
    from fastapi.testclient import TestClient

    from primer3.web import create_app
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture(scope="session")
def test_sequence():
    """A realistic test sequence (GAPDH fragment)."""
    return (
        "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
        "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA"
        "TGCCCCCATGTTCCCGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCTACATGGCCT"
        "CCAAGGAGTAAGACCCCTGGACCACCAGCCCCAGCAAGAGCACAAGAGGAAGAGAGAGACCCTCACTGCTGGG"
        "AGTCCCTGCCACACTCAGTCCCCCACCACACTGAATCTCCCCTCCTCACAGTTGCCATGTAGACCCCTTGAAGA"
        "GGGAGGGGGCCTAGGGAGCCGCACCTTGTCATGTACCATCAATAAAGTACCCTGTGCTCAACC"
    )
