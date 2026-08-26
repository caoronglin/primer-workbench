from pathlib import Path

from primer3.web.services.blast_service import BlastService, _archive_name_matches


def test_blast_archive_platform_name_is_recognized():
    assert _archive_name_matches(Path("ncbi-blast-2.17.0+-x64-linux.tar (1).gz"))


def test_blast_hit_parser_requires_full_length_and_mismatch_budget():
    output = "\n".join([
        "pair1_left\tchr1\t10\t29\t20\t0\t0\t1\t20\t40.0\t1e-10\tplus\t100",
        "pair1_right\tchr1\t50\t31\t20\t1\t0\t1\t20\t38.0\t1e-8\tminus\t100",
        "pair1_left\tchr1\t80\t90\t11\t0\t0\t2\t12\t20.0\t1e-2\tplus\t55",
    ])
    hits = BlastService._parse_hits(output, {"pair1_left": 20, "pair1_right": 20}, site_limit=10, max_mismatches=1)
    assert len(hits["pair1_left"]) == 1
    assert hits["pair1_left"][0]["strand"] == "+"
    assert hits["pair1_right"][0]["strand"] == "-"
    assert hits["pair1_right"][0]["mismatches"] == 1
