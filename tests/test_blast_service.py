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


def test_blast_scan_opens_database_after_v5_sidecars_are_moved(tmp_path, monkeypatch):
    fasta_path = tmp_path / "reference.fa"
    fasta_path.write_text(">chr1\nACGTACGTACGT\n", encoding="ascii")
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "fasta_index.json").write_text("{}", encoding="utf-8")

    makeblastdb = tmp_path / "makeblastdb"
    makeblastdb.write_text("""#!/usr/bin/env python3
import sys
from pathlib import Path

if "-version" in sys.argv:
    print("makeblastdb: 9.9")
    raise SystemExit(0)
out = Path(sys.argv[sys.argv.index("-out") + 1])
out.parent.mkdir(parents=True, exist_ok=True)
for suffix in (".ndb", ".not", ".ntf", ".nto"):
    (out.parent / (out.name + suffix)).write_text("v5", encoding="ascii")
""", encoding="utf-8")
    makeblastdb.chmod(0o755)

    blastn = tmp_path / "blastn"
    blastn.write_text("""#!/usr/bin/env python3
import sys
from pathlib import Path

if "-version" in sys.argv:
    print("blastn: 9.9")
    raise SystemExit(0)
db = Path(sys.argv[sys.argv.index("-db") + 1])
required = (".ndb", ".not", ".ntf", ".nto")
if not all((db.parent / (db.name + suffix)).is_file() for suffix in required):
    print("moved BLAST database sidecars are missing", file=sys.stderr)
    raise SystemExit(2)
(db.parent / "blastn-opened-final-database").write_text(str(db), encoding="utf-8")
Path(sys.argv[sys.argv.index("-out") + 1]).write_text("", encoding="utf-8")
""", encoding="utf-8")
    blastn.chmod(0o755)

    class Uploads:
        def get_path(self, _genome_id):
            return fasta_path

        def genome_dir(self, _genome_id):
            return genome_dir

        def get_genome_dir(self, _genome_id):
            return genome_dir

    service = BlastService(upload_repo=Uploads())
    monkeypatch.setattr(service, "_resolve_tools", lambda: (blastn, makeblastdb, "test"))
    monkeypatch.setattr(service, "_version", lambda _binary: "9.9")

    result = service.check_genome(
        "genome-1",
        [{"pair_id": "candidate-7", "left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA"}],
        params={"word_size": 4},
    )

    assert result["engine"] == "NCBI BLAST+"
    assert len(result["reports"]) == 1
    assert result["reports"][0]["pair_id"] == "candidate-7"
    # Keep the positional field for pre-v3.5 clients while the stable key is
    # used by new consumers.
    assert result["reports"][0]["pair_index"] == 0
    assert service.index_status("genome-1")["status"] == "ready"
    assert service.index_status("genome-1")["format"] == "v5"
    stale_sidecar = genome_dir / "blastdb" / "genome.stale"
    stale_sidecar.write_text("stale", encoding="ascii")
    assert service.index_status("genome-1")["status"] == "missing"
    stale_sidecar.unlink()
    assert (genome_dir / "blastdb" / "blastn-opened-final-database").exists()
    assert not (genome_dir / "blastdb" / ".build").exists()


def test_blast_hit_exposes_uncalibrated_binding_risk():
    class Runner:
        def calc_heterodimer(self, _primer, _target):
            return {"dg": -10_000.0}

    output = "\t".join([
        "q1", "chr1", "10", "19", "10", "0", "0", "1", "10",
        "20", "1e-5", "plus", "100", "AACCGGTTAA", "AACCGGTTAA",
    ])
    parsed = BlastService._parse_hits(
        output, {"q1": 10}, site_limit=10, max_mismatches=2, hybridization_runner=Runner()
    )
    risk = parsed["q1"][0]["binding_risk"]
    assert risk["extendable"] is True
    assert risk["pentamer_dg_kcal_per_mol"] == -10.0
    assert risk["calibrated"] is False


def test_blast_parser_keeps_independent_gap_budget_and_tracks_real_overflow():
    accepted = "\t".join([
        "q1", "chr1", "10", "19", "10", "2", "1", "1", "10",
        "20", "1e-5", "plus", "100", "AACCGGTTAA", "AACCGGTTAA",
    ])
    rejected = accepted.replace("\t2\t1\t", "\t2\t2\t", 1)
    at_limit = BlastService._parse_hits(accepted, {"q1": 10}, site_limit=1, max_mismatches=2, max_gaps=1)
    assert len(at_limit["q1"]) == 1
    assert at_limit["q1"].truncated is False
    overflow = BlastService._parse_hits("\n".join([accepted, accepted, rejected]), {"q1": 10}, site_limit=1, max_mismatches=2, max_gaps=1)
    assert len(overflow["q1"]) == 1
    assert overflow["q1"].truncated is True
