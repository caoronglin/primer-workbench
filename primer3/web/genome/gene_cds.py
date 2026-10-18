"""根据 Gene ID 拼接注释 CDS；不改写 phase，也不推测缺失的外显子。"""
from __future__ import annotations

import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple
from urllib.parse import quote

from ..errors import ValidationError

MAX_CDS_BASES = 1_000_000
MAX_CDS_SEGMENTS = 20_000
MAX_TRANSCRIPTS = 1_000
_IUPAC_COMPLEMENT = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")


def annotation_interval_to_fasta(start: int, end: int, sequence_length: int) -> tuple[int, int]:
    """注释 1-based 闭区间 → FASTA 0-based 半开区间，禁止静默截断。"""
    if not 1 <= start <= end <= sequence_length:
        raise ValidationError("CDS 坐标超出参考序列边界，无法提取。")
    return start - 1, end


def _parents(attrs: dict) -> set[str]:
    return {part.strip() for part in str(attrs.get("Parent", "")).split(",") if part.strip()}


class _CdsRecord(NamedTuple):
    """Only the five CDS fields the assembly needs (selected rows only)."""

    seqid: Any
    start: Any
    end: Any
    strand: Any
    phase: Any


class _CdsColumns:
    """Columnar CDS storage: ~40 万行时比每行一个 tuple+frozenset 显著省内存。

    单遍模式对全基因组每一行 CDS 建列；第二遍模式只对属于目标基因的行建列，
    两者共用同一份列布局与同一套拼装代码。
    """

    __slots__ = ("seqid", "start", "end", "strand", "phase", "parent", "gene", "transcript")

    def __init__(self) -> None:
        self.seqid: list[str] = []
        self.start: list[Any] = []
        self.end: list[Any] = []
        self.strand: list[str] = []
        self.phase: list[Any] = []
        self.parent: list[str] = []
        self.gene: list[Any] = []
        self.transcript: list[Any] = []

    def add(self, row: dict[str, Any]) -> None:
        attrs = row.get("attributes") or {}
        seqid = row.get("seqid", "")
        strand = row.get("strand", ".")
        gene_attr = attrs.get("gene_id")
        transcript_attr = attrs.get("transcript_id")
        self.seqid.append(sys.intern(seqid) if isinstance(seqid, str) else seqid)
        self.start.append(row.get("start"))
        self.end.append(row.get("end"))
        self.strand.append(sys.intern(strand) if isinstance(strand, str) else strand)
        self.phase.append(row.get("phase"))
        self.parent.append(str(attrs.get("Parent", "")))
        self.gene.append(sys.intern(gene_attr) if isinstance(gene_attr, str) else gene_attr)
        self.transcript.append(sys.intern(transcript_attr) if isinstance(transcript_attr, str) else transcript_attr)


def _scan_annotation(
    feature_factory: Callable[[], Iterable[dict[str, Any]]],
    gene_id: str,
    checkpoint: Callable[[], None],
    on_gene: Callable[[dict[str, Any]], None],
    on_transcript: Callable[[dict[str, Any]], None],
    on_cds: Callable[[dict[str, Any]], None] | None,
) -> None:
    """One streaming pass with the same row classification both modes share."""
    for count, row in enumerate(feature_factory()):
        if count % 1000 == 0:
            checkpoint()
        attrs = row.get("attributes") or {}
        kind = str(row.get("type", "")).lower()
        if kind in {"gene", "pseudogene"} and gene_id in {attrs.get("ID"), attrs.get("gene_id")}:
            on_gene(row)
        elif kind.endswith("rna") or "transcript" in kind:
            on_transcript(row)
        elif kind == "cds" and on_cds is not None:
            on_cds(row)


def _resolve_gene_rows(gene_rows: list[dict], gene_id: str) -> tuple[set[tuple], set[str]]:
    gene_loci: set[tuple] = set()
    gene_keys = {gene_id}
    for row in gene_rows:
        attrs = row.get("attributes") or {}
        gene_loci.add((row.get("seqid"), row.get("start"), row.get("end"), row.get("strand")))
        if attrs.get("ID"):
            gene_keys.add(str(attrs["ID"]))
        if len(gene_loci) > 1 or len(gene_keys) > MAX_TRANSCRIPTS:
            raise ValidationError("Gene ID 对应多个位点或过多标识，请先消除注释歧义。")
    if len(gene_loci) > 1:
        raise ValidationError("Gene ID 对应多个基因位点，请先消除注释歧义。")
    return gene_loci, gene_keys


def _resolve_transcripts(
    transcript_rows: list[dict], gene_keys: set[str], gene_id: str
) -> tuple[set[str], dict[str, tuple]]:
    transcripts: set[str] = set()
    transcript_loci: dict[str, tuple] = {}
    for row in transcript_rows:
        attrs = row.get("attributes") or {}
        if not (gene_keys & _parents(attrs) or attrs.get("gene_id") == gene_id):
            continue
        # GFF3 的 Parent 指向 ID；即使另有 transcript_id，也不能替换该关系键。
        identity = attrs.get("ID") or attrs.get("transcript_id")
        if identity:
            transcripts.add(str(identity))
            locus = (row.get("seqid"), row.get("start"), row.get("end"), row.get("strand"))
            if str(identity) in transcript_loci and transcript_loci[str(identity)] != locus:
                raise ValidationError("Transcript ID 对应多个位点，请先消除注释歧义。")
            transcript_loci[str(identity)] = locus
        if len(transcripts) > MAX_TRANSCRIPTS:
            raise ValidationError("该基因的转录本数超过提取上限。")
    return transcripts, transcript_loci


def _belongs_to_target(
    row: dict[str, Any], gene_id: str, gene_keys: set[str], transcripts: set[str]
) -> bool:
    """True exactly when ``_group_cds`` would put this CDS row in some bucket.

    A row whose parents match no transcript, whose ``gene_id`` attribute is not
    the requested gene and whose parents match no gene key produces an empty
    target set and is discarded by the grouping step, so the second pass may
    drop it without changing the grouping, the segment budget or any error.
    """
    attrs = row.get("attributes") or {}
    parents = _parents(attrs)
    if parents & transcripts or parents & gene_keys:
        return True
    return attrs.get("gene_id") == gene_id


def _group_cds(
    columns: _CdsColumns, gene_id: str, gene_keys: set[str], transcripts: set[str]
) -> dict[str, list[int]]:
    grouped: dict[str, list[int]] = defaultdict(list)
    segment_count = 0
    for index, parent_text in enumerate(columns.parent):
        parents = {part.strip() for part in parent_text.split(",") if part.strip()}
        targets = parents & transcripts
        if columns.gene[index] == gene_id and not targets:
            targets.add(str(columns.transcript[index] or gene_id))
        # A multi-parent row (`Parent=t1,g1`) resolves to t1; the gene key must
        # not also become a bucket for it, or segments from different transcripts
        # would be stitched into a chimeric pseudo-transcript that wins
        # "longest CDS". The gene bucket is only for rows parented to the gene
        # alone.
        if not targets and gene_keys & parents:
            targets.add(gene_id)
        for target in sorted(targets):
            segment_count += 1
            if segment_count > MAX_CDS_SEGMENTS or len(grouped) >= MAX_TRANSCRIPTS and target not in grouped:
                raise ValidationError("CDS 片段或转录本数超过提取上限。")
            grouped[target].append(index)
    return grouped


def _uses_two_pass(estimated_cds_rows: int | None, max_in_memory_cds_rows: int | None) -> bool:
    """Decide the memory path from the published estimate and the budget.

    ``0`` is an explicit "always take the bounded-memory path" switch. Any other
    budget needs an estimate: without published CDS counts the conservative
    default is the single pass, because guessing "too many rows" would pay for a
    second scan on stores that were always cheap.
    """
    if max_in_memory_cds_rows is None:
        from ..settings import get_settings

        max_in_memory_cds_rows = get_settings().gene_cds_max_in_memory_cds_rows
    budget = max(0, int(max_in_memory_cds_rows))
    if budget == 0:
        return True
    if estimated_cds_rows is None:
        return False
    return int(estimated_cds_rows) > budget


def extract_gene_cds(
    feature_factory: Callable[[], Iterable[dict[str, Any]]],
    read_region: Callable[[str, int, int], str],
    sequence_lengths: dict[str, int],
    gene_id: str,
    transcript_id: str | None = None,
    checkpoint: Callable[[], None] = lambda: None,
    *,
    estimated_cds_rows: int | None = None,
    max_in_memory_cds_rows: int | None = None,
) -> dict[str, Any]:
    """一次或两遍流式读取注释，内存只保留目标基因/转录本与紧凑 CDS 记录；相同长度按转录本 ID 排序。

    ``estimated_cds_rows`` is the store's published CDS row count (from the GFF
    partition manifest's ``type_counts``); with it, a genome whose annotation
    holds more CDS rows than ``max_in_memory_cds_rows`` takes the two-pass path:
    the first scan collects only gene/transcript rows, the second collects only
    the CDS rows that can reach this gene. Both paths share the selection,
    ordering, phase/coordinate semantics and error messages below.
    """
    gene_id = gene_id.strip()
    transcript_id = transcript_id.strip() if transcript_id else None
    if not gene_id or any(char.isspace() or ord(char) < 32 for char in gene_id):
        raise ValidationError("Gene ID 不能为空或包含空白。")
    two_pass = _uses_two_pass(estimated_cds_rows, max_in_memory_cds_rows)
    # One scan collects the target gene rows, every transcript row, and compact
    # CDS records. The selection rules below are applied afterwards in exactly
    # the same order as the former multi-pass implementation.
    transcripts: set[str] = set()
    gene_loci: set[tuple] = set()
    gene_keys = {gene_id}
    gene_rows: list[dict] = []
    transcript_rows: list[dict] = []
    # Columnar CDS storage: ~40 万行时比每行一个 tuple+frozenset 显著省内存。
    columns = _CdsColumns()
    if two_pass:
        # Pass one: no CDS column is built, so the peak stays proportional to the
        # gene's own records instead of the genome's CDS count.
        _scan_annotation(feature_factory, gene_id, checkpoint, gene_rows.append, transcript_rows.append, None)
        gene_loci, gene_keys = _resolve_gene_rows(gene_rows, gene_id)
        transcripts, transcript_loci = _resolve_transcripts(transcript_rows, gene_keys, gene_id)

        def keep_cds(row: dict[str, Any]) -> None:
            if _belongs_to_target(row, gene_id, gene_keys, transcripts):
                columns.add(row)

        _scan_annotation(feature_factory, gene_id, checkpoint, lambda _row: None, lambda _row: None, keep_cds)
    else:
        _scan_annotation(feature_factory, gene_id, checkpoint, gene_rows.append, transcript_rows.append, columns.add)
        gene_loci, gene_keys = _resolve_gene_rows(gene_rows, gene_id)
        transcripts, transcript_loci = _resolve_transcripts(transcript_rows, gene_keys, gene_id)

    grouped = _group_cds(columns, gene_id, gene_keys, transcripts)
    checkpoint()
    if not grouped:
        raise ValidationError("未找到该 Gene ID 的 CDS。需要匹配的 GFF3/GTF CDS 注释；不会用连续基因组片段替代。")

    candidates: list[dict] = []
    loci: set[tuple[str, str]] = set()
    for identity, indexes in grouped.items():
        rows = [
            _CdsRecord(columns.seqid[i], columns.start[i], columns.end[i], columns.strand[i], columns.phase[i])
            for i in indexes
        ]
        row_loci = {(str(row.seqid), str(row.strand)) for row in rows}
        if len(row_loci) != 1:
            raise ValidationError("同一转录本的 CDS 位于不同染色体或链，无法拼接。")
        seqid, strand = next(iter(row_loci))
        if strand not in {"+", "-"} or seqid not in sequence_lengths:
            raise ValidationError("CDS 链向未知或参考序列不存在，无法提取。")
        loci.add((seqid, strand))
        if identity in transcript_loci:
            tx_seqid, tx_start, tx_end, tx_strand = transcript_loci[identity]
            if seqid != tx_seqid or strand != tx_strand or any(
                int(row.start) < tx_start or int(row.end) > tx_end for row in rows
            ):
                raise ValidationError("CDS 与转录本记录的位置或链向不一致。")
        segments: list[dict] = []
        seen: dict[tuple[int, int], int | None] = {}
        for row in sorted(rows, key=lambda item: (int(item.start), int(item.end))):
            start, end = int(row.start), int(row.end)
            annotation_interval_to_fasta(start, end, sequence_lengths[seqid])
            raw_phase = row.phase
            if raw_phase not in {None, ".", "0", "1", "2", 0, 1, 2}:
                raise ValidationError("CDS phase 必须为 0、1、2 或缺失。")
            phase = int(raw_phase) if raw_phase not in {None, "."} else None
            if (start, end) in seen:
                if seen[start, end] != phase:
                    raise ValidationError("重复 CDS 片段的 phase 不一致。")
                continue
            if segments and start <= segments[-1]["end"]:
                raise ValidationError("CDS 片段重叠，无法无歧义地拼接。")
            seen[start, end] = phase
            segments.append({"start": start, "end": end, "phase": phase})
        length = sum(segment["end"] - segment["start"] + 1 for segment in segments)
        candidates.append({"transcript_id": identity, "length": length, "seqid": seqid,
                           "strand": strand, "segments": segments})
    if len(loci) != 1:
        raise ValidationError("Gene ID 的 CDS 跨越不同染色体或链，存在注释歧义。")
    if gene_loci:
        gene_seqid, gene_start, gene_end, gene_strand = next(iter(gene_loci))
        for candidate in candidates:
            if candidate["seqid"] != gene_seqid or candidate["strand"] != gene_strand or any(
                segment["start"] < gene_start or segment["end"] > gene_end for segment in candidate["segments"]
            ):
                raise ValidationError("CDS 与基因记录的位置或链向不一致。")
    candidates.sort(key=lambda item: (-item["length"], item["transcript_id"]))
    selected = next((item for item in candidates if item["transcript_id"] == transcript_id), None) if transcript_id else candidates[0]
    if selected is None:
        raise ValidationError("指定的 Transcript ID 不属于该基因的有 CDS 转录本。")
    if selected["length"] > MAX_CDS_BASES:
        raise ValidationError("拼接 CDS 超过 1,000,000 bp 提取上限。")
    chunks: list[str] = []
    ordered_segments = selected["segments"][::-1] if selected["strand"] == "-" else selected["segments"]
    for segment in ordered_segments:
        checkpoint()
        start, end = annotation_interval_to_fasta(segment["start"], segment["end"], sequence_lengths[selected["seqid"]])
        chunk = read_region(selected["seqid"], start, end).upper()
        if len(chunk) != end - start or set(chunk) - set("ACGTRYSWKMBDHVN"):
            raise ValidationError("参考序列读取不完整或包含非 IUPAC DNA 字符。")
        chunks.append(chunk.translate(_IUPAC_COMPLEMENT)[::-1] if selected["strand"] == "-" else chunk)
    sequence = "".join(chunks)
    header = f"{quote(selected['transcript_id'], safe='._:-')} gene={quote(gene_id, safe='._:-')} length={len(sequence)} strand={selected['strand']} seqid={quote(selected['seqid'], safe='._:-')}"
    return {**selected, "segments": ordered_segments, "gene_id": gene_id, "sequence": sequence,
            "selection": "explicit_transcript" if transcript_id else "longest_cds",
            "transcript_count": len(candidates), "interval_semantics": "1-based-inclusive",
            "phase_policy": "preserve_all_annotated_bases", "coordinate_system": "chromosome",
            "fasta": ">" + header + "\n" + "\n".join(sequence[i:i + 80] for i in range(0, len(sequence), 80)) + "\n"}
