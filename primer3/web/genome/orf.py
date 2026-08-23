"""ORF/CDS detection in nucleotide sequences."""
from __future__ import annotations

import logging
from typing import Iterator

logger = logging.getLogger(__name__)

# Standard genetic code - codon -> amino acid
CODON_TABLE = {
    "TTT": "F", "TTC": "F", "TTA": "L", "TTG": "L",
    "CTT": "L", "CTC": "L", "CTA": "L", "CTG": "L",
    "ATT": "I", "ATC": "I", "ATA": "I", "ATG": "M",
    "GTT": "V", "GTC": "V", "GTA": "V", "GTG": "V",
    "TCT": "S", "TCC": "S", "TCA": "S", "TCG": "S",
    "CCT": "P", "CCC": "P", "CCA": "P", "CCG": "P",
    "ACT": "T", "ACC": "T", "ACA": "T", "ACG": "T",
    "GCT": "A", "GCC": "A", "GCA": "A", "GCG": "A",
    "TAT": "Y", "TAC": "Y", "TAA": "*", "TAG": "*",
    "CAT": "H", "CAC": "H", "CAA": "Q", "CAG": "Q",
    "AAT": "N", "AAC": "N", "AAA": "K", "AAG": "K",
    "GAT": "D", "GAC": "D", "GAA": "E", "GAG": "E",
    "TGT": "C", "TGC": "C", "TGA": "*", "TGG": "W",
    "CGT": "R", "CGC": "R", "CGA": "R", "CGG": "R",
    "AGT": "S", "AGC": "S", "AGA": "R", "AGG": "R",
    "GGT": "G", "GGC": "G", "GGA": "G", "GGG": "G",
}

COMPLEMENT = str.maketrans("ACGTNacgtn", "TGCANtgcan")


def reverse_complement(seq: str) -> str:
    """Return reverse complement of a DNA sequence."""
    return seq.translate(COMPLEMENT)[::-1]


def translate(seq: str, frame: int = 0) -> str:
    """Translate a nucleotide sequence to protein in given reading frame (0,1,2)."""
    protein = []
    for i in range(frame, len(seq) - 2, 3):
        codon = seq[i:i+3].upper()
        if len(codon) < 3:
            break
        aa = CODON_TABLE.get(codon, "X")
        protein.append(aa)
        if aa == "*":
            break
    return "".join(protein)


def find_orfs(sequence: str, min_length: int = 150, start_codons: list[str] | None = None,
              stop_codons: list[str] | None = None, both_strands: bool = True,
              seqid: str = "seq") -> list[dict]:
    """Find all ORFs in a sequence.

    Args:
        sequence: Nucleotide sequence (uppercase, ACGTN)
        min_length: Minimum ORF length in nucleotides (including stop codon)
        start_codons: Start codons to search for (default: ["ATG"])
        stop_codons: Stop codons (default: ["TAA","TAG","TGA"])
        both_strands: Also search reverse complement
        seqid: Sequence identifier for result labeling

    Returns:
        List of ORF dicts with: seqid, start, end, strand, frame, length_nt, length_aa, protein
        Positions are 1-based inclusive.
    """
    if start_codons is None:
        start_codons = ["ATG"]
    if stop_codons is None:
        stop_codons = ["TAA", "TAG", "TGA"]

    start_set = set(c.upper() for c in start_codons)
    stop_set = set(c.upper() for c in stop_codons)

    orfs = []

    def search_strand(seq: str, strand: str):
        seq_len = len(seq)
        for frame in range(3):
            i = frame
            while i < seq_len - 2:
                codon = seq[i:i+3].upper()
                if codon in start_set:
                    # Found a start, look for stop
                    protein = []
                    j = i
                    found_stop = False
                    while j < seq_len - 2:
                        c = seq[j:j+3].upper()
                        if c in stop_set:
                            found_stop = True
                            j += 3  # include stop codon
                            break
                        aa = CODON_TABLE.get(c, "X")
                        protein.append(aa)
                        j += 3

                    orf_len = j - i
                    if found_stop and orf_len >= min_length:
                        if strand == "+":
                            start_pos = i + 1  # 1-based
                            end_pos = j
                        else:
                            # On minus strand, positions are reversed
                            start_pos = seq_len - j + 1
                            end_pos = seq_len - i

                        protein_str = "".join(protein)
                        orfs.append({
                            "feature_id": f"{seqid}:{strand}{i // 3 + 1}",
                            "seqid": seqid,
                            "start": start_pos,
                            "end": end_pos,
                            "strand": strand,
                            "frame": frame,
                            "length_nt": orf_len,
                            "length_aa": len(protein_str),
                            "protein_seq": protein_str,
                            "source": "orf",
                            "attributes": {"start_codon": codon},
                        })
                    i = j if found_stop else i + 3
                else:
                    i += 3

    seq = sequence.upper().replace(" ", "").replace("\n", "").replace("\r", "")
    search_strand(seq, "+")
    if both_strands:
        rc = reverse_complement(seq)
        search_strand(rc, "-")

    # Sort by position
    orfs.sort(key=lambda o: (o["seqid"], o["start"]))
    return orfs
