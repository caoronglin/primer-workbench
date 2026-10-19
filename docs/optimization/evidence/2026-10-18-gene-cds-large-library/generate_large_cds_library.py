"""Build a >500k-row CDS annotation library through primer3.web's own upload/index path.

The library is *structurally* real (GFF3 in the B73 flavour: chromosome / gene /
mRNA / five_prime_UTR / exon / CDS / three_prime_UTR rows, correct GFF3 phase,
both strands, alternative transcripts, UTR boundaries, CDS parented to the gene
directly) but *synthetically* generated: sequence and gene models come from a
seeded PRNG, not from a real organism. Nothing here touches ``primer-data/``:
``PRIMER_DATA_DIR`` is redirected at ``.tool-tmp/large-cds/data`` before any
product import.

The store is written with the product paths only:
  GenomeService.save_direct_stream -> GenomeService.index_genome
  GenomeService.add_annotation_stream   (+ build_type_histogram sidecar)
so the resulting directory has exactly the state the B73 store has: per-seqid
partition files, ``manifest.json`` (with ``type_counts``) and
``type_histogram.json``.

Usage:
    .venv/bin/python generate_large_cds_library.py [--target-cds 640000]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
# .../<repo>/docs/optimization/evidence/<this dir> -> parents[3] is the repo root.
ROOT = HERE.parents[3]
SCRATCH = ROOT / ".tool-tmp" / "large-cds"
DATA_DIR = SCRATCH / "data"
BUILD_DIR = SCRATCH / "build"

SEED = 20261018
# A compact but multi-partition genome: six sequences so the partition logic
# really fans out, in the same shape as a real assembly (chromosomes + contigs).
SEQIDS: list[tuple[str, float]] = [
    ("chr1", 0.34),
    ("chr2", 0.25),
    ("chr3", 0.20),
    ("chr4", 0.14),
    ("scaffold1", 0.04),
    ("scaffold2", 0.03),
]
FASTA_LINE_WIDTH = 60
# os.urandom-equivalent bytes mapped onto the IUPAC-free ACGT alphabet.
_ACGT_TABLE = bytes(b"ACGT"[value & 3] for value in range(256))


@dataclass
class Transcript:
    tid: str
    exons: list[tuple[int, int]]          # 1-based inclusive, ascending
    phases: list[int | None]              # GFF3 phase per exon/CDS row
    five_prime_utr: tuple[int, int] | None
    three_prime_utr: tuple[int, int] | None

    @property
    def start(self) -> int:
        return self.exons[0][0]

    @property
    def end(self) -> int:
        return self.exons[-1][1]

    @property
    def cds_length(self) -> int:
        return sum(end - start + 1 for start, end in self.exons)


@dataclass
class Gene:
    gid: str
    seqid: str
    strand: str
    start: int
    end: int
    transcripts: list[Transcript] = field(default_factory=list)
    gene_parented_cds: list[tuple[int, int]] = field(default_factory=list)

    @property
    def cds_rows(self) -> int:
        return sum(len(tx.exons) for tx in self.transcripts) + len(self.gene_parented_cds)


def _exon_phases(lengths: list[int], strand: str) -> list[int]:
    """GFF3 phase per exon row: bases to drop to reach the next codon's first base.

    For a minus-strand transcript the coding order runs from the highest
    coordinate down, so the cumulative length is taken from the right.
    """
    phases: list[int] = []
    count = len(lengths)
    for index in range(count):
        if strand == "+":
            cumulative = sum(lengths[:index])
        else:
            cumulative = sum(lengths[index + 1:])
        phases.append((3 - cumulative % 3) % 3)
    return phases


def _utrs(tx_start: int, tx_end: int, strand: str, five: int, three: int):
    if strand == "+":
        return (tx_start - five, tx_start - 1), (tx_end + 1, tx_end + three)
    return (tx_end + 1, tx_end + five), (tx_start - three, tx_start - 1)


def _exon_grid(rng: random.Random, first_start: int, count: int, exon_span: tuple[int, int],
               intron_span: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
    """Lay exons left to right; returns the exon grid and the next free position."""
    exons: list[tuple[int, int]] = []
    position = first_start
    for _ in range(count):
        length = rng.randint(*exon_span)
        exons.append((position, position + length - 1))
        position = position + length + rng.randint(*intron_span) + 1
    return exons, position


def _random_gene(rng: random.Random, gid: str, seqid: str, cursor: int,
                 strand: str) -> tuple[Gene, int]:
    """A B73-shaped protein-coding gene with 1-4 alternatively spliced transcripts.

    Returns the gene plus the next free coordinate on the contig. Every
    transcript, UTR and the gene row itself is laid out inside that span, so the
    contig carries a gap-free, non-overlapping annotation and the cursor walk is
    monotonic in both strand directions.
    """
    transcript_count = rng.choices([1, 2, 3, 4], weights=[40, 35, 18, 7])[0]
    # At least four canonical exons: alternative transcripts trim at most two
    # from either end, so every transcript keeps two whole exons and the
    # sub-range can never invert.
    canonical_count = rng.choices([4, 5, 6, 8, 12, 18, 26],
                                  weights=[18, 18, 16, 14, 12, 12, 10])[0]
    grid, _free = _exon_grid(rng, cursor + rng.randint(300, 520), canonical_count,
                             (70, 190), (50, 140))
    transcripts: list[Transcript] = []
    for number in range(1, transcript_count + 1):
        if number == 1:
            # Transcript 1 spans the whole canonical grid.
            exons = list(grid)
        else:
            # The others lose one or two end exons, and sometimes one internal
            # one, the way alternative splicing does in real GFF3.
            first, last = 0, len(grid) - 1
            if rng.random() < 0.45:
                first = min(len(grid) - 2, rng.randint(0, 2))
            if rng.random() < 0.45:
                last = max(first + 2, len(grid) - 1 - rng.randint(0, 2))
            exons = [(start + (rng.randint(0, 5) if i == first else 0),
                      end - (rng.randint(0, 5) if i == last else 0))
                     for i, (start, end) in enumerate(grid) if first <= i <= last]
            if len(exons) >= 5 and rng.random() < 0.15:
                skip = rng.randrange(first + 1, last)
                exons = [item for i, item in enumerate(exons) if i != skip - first]
        phases = _exon_phases([end - start + 1 for start, end in exons], strand)
        five_utr, three_utr = _utrs(exons[0][0], exons[-1][1], strand,
                                    rng.randint(90, 380), rng.randint(120, 480))
        transcripts.append(Transcript(tid=f"{gid}_T{number:03d}", exons=exons, phases=phases,
                                      five_prime_utr=five_utr, three_prime_utr=three_utr))
    # The gene row must enclose its UTRs too: on the minus strand the 5' UTR
    # sits at the higher coordinate and the 3' UTR at the lower one, so the
    # extent has to be taken over the UTRs as well, not over the exons.
    spans = [(tx.start, tx.end) for tx in transcripts]
    spans += [utr for tx in transcripts for utr in (tx.five_prime_utr, tx.three_prime_utr) if utr]
    gene_start = min(start for start, _ in spans) - rng.randint(120, 400) - 20
    gene_end = max(end for _, end in spans) + rng.randint(150, 520) + 20
    gene = Gene(gid=gid, seqid=seqid, strand=strand, start=gene_start, end=gene_end,
                transcripts=transcripts)
    return gene, gene_end + rng.randint(150, 420)


def _fixed_probe(gid: str, seqid: str, cursor: int, strand: str, transcripts: list[dict],
                 gene_parented: int = 0, flush_utr: bool = False) -> tuple[Gene, int]:
    """A hand-shaped probe gene used for the FASTA equivalence comparison."""
    exons_per_transcript: list[list[tuple[int, int]]] = []
    position = cursor + (60 if flush_utr else rng_gap())
    for spec in transcripts:
        grid: list[tuple[int, int]] = []
        for length in spec["lengths"]:
            grid.append((position, position + length - 1))
            position = position + length + rng_gap() + 1
        exons_per_transcript.append(grid)
    built: list[Transcript] = []
    for number, (spec, grid) in enumerate(zip(transcripts, exons_per_transcript), start=1):
        exons = list(grid)
        phases = _exon_phases([end - start + 1 for start, end in exons], strand)
        if flush_utr:
            five_utr = three_utr = None
        else:
            five_utr, three_utr = _utrs(exons[0][0], exons[-1][1], strand,
                                        spec.get("five", 120), spec.get("three", 180))
        built.append(Transcript(tid=f"{gid}_T{number:03d}", exons=exons, phases=phases,
                                five_prime_utr=five_utr, three_prime_utr=three_utr))
    parented: list[tuple[int, int]] = []
    if gene_parented:
        base = built[0].exons[-1][1] + 90
        for number in range(gene_parented):
            start = base + number * 130
            parented.append((start, start + 60))
        position = max(position, parented[-1][1] + 120)
    gene_start = min(tx.start for tx in built) - (0 if flush_utr else 180)
    gene_end = max(tx.end for tx in built) + (0 if flush_utr else 240)
    return Gene(gid=gid, seqid=seqid, strand=strand, start=gene_start, end=gene_end,
                transcripts=built, gene_parented_cds=parented), position + 500


_PROBE_RNG = random.Random(SEED + 7)


def rng_gap() -> int:
    return _PROBE_RNG.randint(60, 140)


def build_probes() -> dict[str, dict]:
    """Five probe genes covering the interesting extraction shapes."""
    return {
        # 1. plus strand, single transcript, CDS flush against both gene boundaries
        "SYNPROBE01": {"seqid": "chr1", "strand": "+", "flush_utr": True, "gene_parented": 0,
                       "transcripts": [{"lengths": [96, 150, 81, 174, 120, 99]}]},
        # 2. minus strand, three transcripts, one long CDS chain that must win
        "SYNPROBE02": {"seqid": "chr2", "strand": "-", "flush_utr": False, "gene_parented": 0,
                       "transcripts": [
                           {"lengths": [90 + 12 * n for n in range(40)]},
                           {"lengths": [90 + 12 * n for n in range(38)]},
                           {"lengths": [120 + 15 * n for n in range(20)]},
                       ]},
        # 3. plus strand, four transcripts plus a CDS block parented to the gene
        "SYNPROBE03": {"seqid": "chr3", "strand": "+", "flush_utr": False, "gene_parented": 5,
                       "transcripts": [
                           {"lengths": [100 + 3 * n for n in range(31)]},
                           {"lengths": [100 + 3 * n for n in range(30)]},
                           {"lengths": [140 + 5 * n for n in range(12)]},
                           {"lengths": [160 + 7 * n for n in range(8)]},
                       ]},
        # 4. scaffold contig, minus strand, UTR boundaries adjacent to the CDS
        "SYNPROBE04": {"seqid": "scaffold2", "strand": "-", "flush_utr": False, "gene_parented": 0,
                       "transcripts": [
                           {"lengths": [75 + 11 * n for n in range(9)], "five": 30, "three": 45},
                           {"lengths": [75 + 11 * n for n in range(7)], "five": 210, "three": 60},
                       ]},
        # 5. equal-length transcripts: the tie must break the same way on both paths
        "SYNPROBE05": {"seqid": "scaffold1", "strand": "+", "flush_utr": False, "gene_parented": 0,
                       "transcripts": [
                           {"lengths": [110 + 9 * n for n in range(12)], "five": 150, "three": 200},
                           {"lengths": [110 + 9 * n for n in range(12)], "five": 400, "three": 90},
                       ]},
    }


def plan_library(target_cds: int) -> tuple[list[Gene], dict[str, int]]:
    """Lay every gene out on its contig; returns the genes and per-seqid lengths."""
    rng = random.Random(SEED)
    probes = build_probes()
    planned: dict[str, list[Gene]] = {seqid: [] for seqid, _ in SEQIDS}
    cursors = {seqid: 1_000_001 for seqid, _ in SEQIDS}
    probe_meta: dict[str, dict] = {}

    for gid, spec in probes.items():
        gene, cursor = _fixed_probe(gid, spec["seqid"], cursors[spec["seqid"]], spec["strand"],
                                    spec["transcripts"], spec["gene_parented"], spec["flush_utr"])
        planned[spec["seqid"]].append(gene)
        cursors[spec["seqid"]] = cursor
        probe_meta[gid] = {
            "seqid": spec["seqid"], "strand": spec["strand"],
            "transcripts": [tx.tid for tx in gene.transcripts],
            "transcript_cds_rows": [len(tx.exons) for tx in gene.transcripts],
            "transcript_cds_length": [tx.cds_length for tx in gene.transcripts],
            "gene_parented_cds_rows": len(gene.gene_parented_cds),
            "gene_interval": [gene.start, gene.end],
        }

    total_cds = sum(gene.cds_rows for genes in planned.values() for gene in genes)

    # Spread the remaining CDS budget over the contigs in proportion to their
    # share. A single "fill until done" loop per contig would drain the whole
    # budget on chr1 and leave chr2..scaffold2 holding nothing but their probe,
    # so the partition logic would never fan out. Quotas are then topped up in
    # round-robin order for whatever a contig's random genes undershot.
    counters: dict[str, int] = {seqid: 0 for seqid, _ in SEQIDS}

    def add_gene(seqid: str) -> int:
        gene, cursor = _random_gene(rng, f"SYN{seqid}g{counters[seqid]:05d}", seqid,
                                    cursors[seqid], "-" if counters[seqid] % 3 == 0 else "+")
        cursors[seqid] = cursor
        counters[seqid] += 1
        planned[seqid].append(gene)
        return gene.cds_rows

    budget = max(0, target_cds - total_cds)
    for seqid, share in SEQIDS:
        quota = budget * share
        while quota > 0:
            quota -= add_gene(seqid)
    # Re-read the running total: the quota loop spends rows without touching it,
    # and a stale value would let the top-up below run to a second full library.
    total_cds = sum(gene.cds_rows for genes in planned.values() for gene in genes)
    round_index = 0
    while total_cds < target_cds:
        total_cds += add_gene(SEQIDS[round_index % len(SEQIDS)][0])
        round_index += 1

    lengths = {seqid: max((gene.end for gene in genes), default=1000) + 50_000
               for seqid, genes in planned.items()}
    genes = [gene for seqid, _ in SEQIDS for gene in planned[seqid]]
    probe_meta["_layout"] = {"per_seqid_genes": {s: len(planned[s]) for s, _ in SEQIDS}}
    probe_meta["_meta"] = probe_meta.pop("_layout")
    probe_meta["_meta"]["probe_gene_summary"] = {
        gid: probe_meta[gid] for gid in probes
    }
    probe_meta["_meta"]["total_cds_rows"] = total_cds
    return genes, lengths, probe_meta["_meta"]


def write_gff3(genes: list[Gene], path: Path) -> dict[str, int]:
    """Stream the GFF3 out; returns per-type row counts.

    Rows are emitted in ascending coordinate order per transcript: on the minus
    strand the 5' UTR sits at the higher coordinate, so it has to be written
    after the exons, exactly as a real coordinate-sorted GFF3 does.
    """
    counts: dict[str, int] = {}
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("##gff-version 3\n")
        handle.write("# synthetic large-CDS library for primer3 gene CDS extraction evidence\n")
        handle.write("# structure mirrors B73 GFF3; sequence and gene models are generated\n")
        for gene in sorted(genes, key=lambda item: (item.seqid, item.start)):
            strand = gene.strand
            handle.write(
                f"{gene.seqid}\tNAM\tgene\t{gene.start}\t{gene.end}\t.\t{strand}\t.\t"
                f"ID={gene.gid};biotype=protein_coding;logic_name=synthetic_gene\n"
            )
            counts["gene"] = counts.get("gene", 0) + 1
            # (start, end, type, phase, attributes) — sorted before it is written.
            rows: list[tuple[int, int, str, str, str]] = []
            for tx in gene.transcripts:
                protein_id = tx.tid.replace("_T", "_P")
                rows.append((tx.start, tx.end, "mRNA", ".",
                             f"ID={tx.tid};Parent={gene.gid};biotype=protein_coding;"
                             f"transcript_id={tx.tid}"))
                for label, utr in (("five_prime_UTR", tx.five_prime_utr),
                                   ("three_prime_UTR", tx.three_prime_utr)):
                    if utr:
                        rows.append((utr[0], utr[1], label, ".", f"Parent={tx.tid}"))
                for rank, ((start, end), phase) in enumerate(zip(tx.exons, tx.phases), start=1):
                    rows.append((start, end, "exon", ".",
                                 f"Parent={tx.tid};Name={tx.tid}.exon.{rank};"
                                 f"ensembl_phase={phase};exon_id={tx.tid}.exon.{rank};rank={rank}"))
                for (start, end), phase in zip(tx.exons, tx.phases):
                    rows.append((start, end, "CDS", str(phase),
                                 f"ID={protein_id};Parent={tx.tid};protein_id={protein_id}"))
            for index, (start, end) in enumerate(gene.gene_parented_cds, start=1):
                rows.append((start, end, "CDS", "0",
                             f"ID={gene.gid}_Pgene;Parent={gene.gid};protein_id={gene.gid}_Pgene"))
            for start, end, kind, phase, attributes in sorted(
                rows, key=lambda item: (item[0], item[1], item[2])
            ):
                handle.write(f"{gene.seqid}\tNAM\t{kind}\t{start}\t{end}\t.\t{strand}\t{phase}\t"
                             f"{attributes}\n")
                counts[kind] = counts.get(kind, 0) + 1
    return counts


class _BaseStream:
    """Fixed-width ACGT stream sliced out of the PRNG's random bytes."""

    __slots__ = ("_rng", "_block", "_pos")

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._block = b""
        self._pos = 0

    def take(self, count: int) -> bytes:
        parts: list[bytes] = []
        need = count
        while need > 0:
            if self._pos >= len(self._block):
                self._block = self._rng.randbytes(1 << 20).translate(_ACGT_TABLE)
                self._pos = 0
            take = min(need, len(self._block) - self._pos)
            parts.append(self._block[self._pos:self._pos + take])
            self._pos += take
            need -= take
        return parts[0] if len(parts) == 1 else b"".join(parts)


def write_fasta(lengths: dict[str, int], path: Path) -> dict[str, int]:
    """Deterministic pseudo-random ACGT sequence, one record per contig.

    Every record is wrapped at ``FASTA_LINE_WIDTH`` columns with only the last
    line short, and the stream is shared across records so the same seed always
    yields the same bytes for the same layout.
    """
    stream = _BaseStream(random.Random(SEED + 99))
    written: dict[str, int] = {}
    pending: list[bytes] = []
    with path.open("wb") as handle:
        for seqid in sorted(lengths):
            # The line buffer spans records, so it has to reach the file before
            # the next header: flushing it afterwards would interleave the tail
            # of one record into the body of the next.
            if pending:
                handle.write(b"".join(pending))
                pending.clear()
            handle.write(f">{seqid} synthetic_contig\n".encode())
            remaining = lengths[seqid]
            while remaining >= FASTA_LINE_WIDTH:
                pending.append(stream.take(FASTA_LINE_WIDTH))
                pending.append(b"\n")
                remaining -= FASTA_LINE_WIDTH
                if len(pending) >= 8192:
                    handle.write(b"".join(pending))
                    pending.clear()
            if remaining:
                pending.append(stream.take(remaining))
                pending.append(b"\n")
            written[seqid] = lengths[seqid]
        if pending:
            handle.write(b"".join(pending))
    return written


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _dir_bytes(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-cds", type=int, default=640_000)
    parser.add_argument("--fresh", action="store_true", help="delete the scratch data dir first")
    args = parser.parse_args()

    if args.fresh and DATA_DIR.exists():
        shutil.rmtree(DATA_DIR)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    genes, lengths, probe_meta = plan_library(args.target_cds)
    print(f"[plan] {len(genes)} genes, {sum(g.cds_rows for g in genes)} CDS rows, "
          f"{sum(lengths.values())} bases", flush=True)

    gff_path = BUILD_DIR / "synthetic_large_cds.gff3"
    fasta_path = BUILD_DIR / "synthetic_large_cds.fa"
    gff_counts = write_gff3(genes, gff_path)
    write_fasta(lengths, fasta_path)
    print(f"[files] gff3 {gff_path.stat().st_size} B, fasta {fasta_path.stat().st_size} B "
          f"({time.perf_counter() - started:.1f}s)", flush=True)

    # Everything below is the product upload/index path, with a redirected data root.
    os.environ["PRIMER_DATA_DIR"] = str(DATA_DIR)
    sys.path.insert(0, str(ROOT))
    from primer3.web.genome.feature_store import build_type_histogram, load_partition_manifest
    from primer3.web.services.genome_service import GenomeService

    service = GenomeService()
    with fasta_path.open("rb") as handle:
        uploaded = service.save_direct_stream(handle, "synthetic_large_cds.fa",
                                             "text/x-fasta", "fasta")
    genome_id = uploaded["file_hash"]
    info = service.index_genome(genome_id)
    print(f"[index] genome_id={genome_id} seqids={info['sequence_count']} "
          f"total_length={info['total_length']}", flush=True)

    with gff_path.open("rb") as handle:
        annotation = service.add_annotation_stream(genome_id, handle,
                                                  "synthetic_large_cds.gff3", fmt="gff3")
    genome_dir = Path(service._uploads.genome_dir(genome_id))
    partition_dir = genome_dir / "gff_features_by_seqid"
    histogram = build_type_histogram(partition_dir)
    manifest = load_partition_manifest(partition_dir)
    print(f"[annot] features={manifest.get('feature_count')} "
          f"partitions={len(manifest.get('seqids') or {})} "
          f"histogram_complete={bool(histogram and histogram.get('complete'))}", flush=True)

    type_counts = manifest.get("type_counts") or {}
    flat: dict[str, int] = {}
    for per_seqid in type_counts.values():
        for feature_type, count in per_seqid.items():
            flat[feature_type] = flat.get(feature_type, 0) + count
    cds_rows = sum(count for feature_type, count in flat.items()
                   if feature_type.lower() == "cds")

    fingerprint = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "baseline_commit": "b353a19",
        "seed": SEED,
        "data_dir": str(DATA_DIR),
        "genome_id": genome_id,
        "genome_dir": str(genome_dir),
        "seqid_lengths": lengths,
        "gff3": {"path": str(gff_path), "bytes": gff_path.stat().st_size,
                 "sha256": _sha256_file(gff_path), "row_types": gff_counts},
        "fasta": {"path": str(fasta_path), "bytes": fasta_path.stat().st_size,
                  "sha256": _sha256_file(fasta_path)},
        "manifest": {"path": str(partition_dir / "manifest.json"),
                     "sha256": _sha256_file(partition_dir / "manifest.json"),
                     "feature_count": manifest.get("feature_count"),
                     "partitions": {seqid: {"file": entry["file"], "count": entry["count"]}
                                    for seqid, entry in (manifest.get("seqids") or {}).items()},
                     "type_counts": type_counts},
        "published_cds_rows": cds_rows,
        "annotation_result": {key: annotation.get(key) for key in
                              ("filename", "format", "feature_count") if isinstance(annotation, dict)},
        "store_bytes": _dir_bytes(genome_dir),
        "probe_genes": probe_meta,
        "elapsed_s": round(time.perf_counter() - started, 1),
    }
    out = SCRATCH / "library_fingerprint.json"
    out.write_text(json.dumps(fingerprint, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"cds_rows": cds_rows, "features": manifest.get("feature_count"),
                      "partitions": len(manifest.get("seqids") or {}),
                      "store_bytes": fingerprint["store_bytes"],
                      "fingerprint": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
