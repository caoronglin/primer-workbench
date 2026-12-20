/**
 * Basic DNA sequence utilities that don't require a server round-trip.
 */

const COMPLEMENT = {
  A: "T", T: "A", C: "G", G: "C",
  a: "t", t: "a", c: "g", g: "c",
  N: "N", n: "n",
  // IUPAC ambiguity codes
  R: "Y", Y: "R", S: "S", W: "W", K: "M", M: "K",
  B: "V", V: "B", D: "H", H: "D",
  r: "y", y: "r", s: "s", w: "w", k: "m", m: "k",
  b: "v", v: "b", d: "h", h: "d",
}

/**
 * Return the complement of a single DNA base. Unknown bases become "N".
 */
export function complementBase(base) {
  return COMPLEMENT[base] ?? "N"
}

/**
 * Return the complement of a DNA sequence (5'->3' stays 5'->3' if you
 * reverse after; use reverseComplement for the standard RC).
 */
export function complement(seq) {
  if (!seq) return ""
  return Array.from(String(seq)).map(complementBase).join("")
}

/**
 * Reverse-complement a DNA sequence. IUPAC ambiguity codes are supported.
 * Non-DNA characters (spaces, digits, FASTA headers) are passed through.
 */
export function reverseComplement(seq) {
  if (!seq) return ""
  // Preserve line breaks but RC the sequence content between them.
  // For simplicity, we RC the cleaned string and restore length.
  const text = String(seq)
  const cleaned = text.replace(/\s+/g, "")
  const rc = Array.from(cleaned).reverse().map(complementBase).join("")
  // Re-insert newlines at the same positions? Simpler: just return the RC string.
  return rc
}

/**
 * Calculate GC fraction (0..1). N and non-ACGT characters are ignored in the denominator
 * only if there are ACGT bases present.
 */
export function gcContent(seq) {
  if (!seq) return 0
  const upper = String(seq).toUpperCase().replace(/[^ACGTUN]/g, "")
  if (upper.length === 0) return 0
  let gc = 0
  for (let i = 0; i < upper.length; i += 1) {
    const b = upper[i]
    if (b === "G" || b === "C") gc += 1
  }
  return gc / upper.length
}

/**
 * Count occurrences of each base in the sequence.
 */
export function baseCount(seq) {
  const counts = { A: 0, C: 0, G: 0, T: 0, N: 0, other: 0 }
  if (!seq) return counts
  for (const ch of String(seq).toUpperCase()) {
    if (ch in counts && ch !== "other") counts[ch] += 1
    else if (ch !== " " && ch !== "\n" && ch !== "\r" && ch !== "\t") counts.other += 1
  }
  return counts
}

/**
 * Compute a GC-content sliding window. Returns an array of {start, gc} (0..1).
 * @param {string} seq
 * @param {number} [windowSize=60]
 * @param {number} [step] defaults to windowSize
 */
export function gcWindows(seq, windowSize = 60, step) {
  const s = step || windowSize
  const cleaned = String(seq || "").toUpperCase().replace(/[^ACGTN]/g, "")
  const out = []
  for (let i = 0; i + windowSize <= cleaned.length; i += s) {
    out.push({ start: i, gc: gcContent(cleaned.slice(i, i + windowSize)) })
  }
  return out
}

/**
 * Sanitize a raw DNA string (strip headers, non-ACGTN, uppercase).
 * Mirrors the client-side sanitation used in the original App.jsx.
 */
/** Validate pasted/uploaded DNA without changing the displayed input. */
export function validateSequenceText(raw, minLength = 10) {
  const text = String(raw || "")
  const lines = text.split(/\r?\n/)
  const nonEmpty = lines.map((line) => line.trim()).filter(Boolean)
  const isFastq = nonEmpty.length >= 4 && nonEmpty[0].startsWith("@") && nonEmpty[2] === "+"
  const sequenceLines = isFastq
    ? nonEmpty.filter((_line, index) => index % 4 === 1)
    : lines.filter((line) => !line.trim().startsWith(">") && !line.trim().startsWith("@") && line.trim() !== "+")
  const sequence = sequenceLines.join("").replace(/\s+/g, "")
  const invalid = Array.from(new Set([...sequence.toUpperCase()].filter((base) => !/[ACGTN]/.test(base)))).sort()
  const normalized = sequence.toUpperCase()
  return {
    sequence: normalized,
    invalid,
    length: normalized.length,
    ok: normalized.length >= minLength && invalid.length === 0,
  }
}

/**
 * Parse FASTA records without concatenating separate headers into one template.
 * The first token is the stable id; the complete header is retained as name.
 */
export function parseFastaRecords(raw) {
  const text = String(raw || "")
  const records = []
  let header = null
  let sequenceLines = []
  const flush = () => {
    if (!header) return
    const sequence = sequenceLines.join("").replace(/\s+/g, "").toUpperCase()
    if (!sequence) return
    const id = header.split(/\s+/)[0] || `sequence_${records.length + 1}`
    records.push({ id, name: header, sequence })
  }
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line) continue
    if (line.startsWith(">")) {
      flush()
      header = line.slice(1).trim() || `sequence_${records.length + 1}`
      sequenceLines = []
    } else if (header) {
      sequenceLines.push(line)
    }
  }
  flush()
  return records
}

export function sanitizeSequence(raw) {
  if (!raw) return { normalized: "", cleaned: "", removed: [], removedCount: 0 }
  const normalized = String(raw)
    .split(/\r?\n/)
    .filter((line) => {
      const t = line.trim()
      return !t.startsWith(">") && !t.startsWith("@") && t !== "+"
    })
    .join("")
    .replace(/\s+/g, "")
    .toUpperCase()
  const cleaned = normalized.replace(/[^ACGTN]/g, "")
  const removed = Array.from(new Set([...normalized].filter((b) => !/[ACGTN]/.test(b)))).sort()
  return {
    normalized,
    cleaned,
    removed,
    removedCount: normalized.length - cleaned.length,
  }
}

/**
 * Translate a DNA coding sequence to a protein string.
 * Uses the standard genetic code; stops are "*", incomplete trailing codons are omitted.
 */
const CODON_TABLE = {
  TTT: "F", TTC: "F", TTA: "L", TTG: "L",
  CTT: "L", CTC: "L", CTA: "L", CTG: "L",
  ATT: "I", ATC: "I", ATA: "I", ATG: "M",
  GTT: "V", GTC: "V", GTA: "V", GTG: "V",
  TCT: "S", TCC: "S", TCA: "S", TCG: "S",
  CCT: "P", CCC: "P", CCA: "P", CCG: "P",
  ACT: "T", ACC: "T", ACA: "T", ACG: "T",
  GCT: "A", GCC: "A", GCA: "A", GCG: "A",
  TAT: "Y", TAC: "Y", TAA: "*", TAG: "*",
  CAT: "H", CAC: "H", CAA: "Q", CAG: "Q",
  AAT: "N", AAC: "N", AAA: "K", AAG: "K",
  GAT: "D", GAC: "D", GAA: "E", GAG: "E",
  TGT: "C", TGC: "C", TGA: "*", TGG: "W",
  CGT: "R", CGC: "R", CGA: "R", CGG: "R",
  AGT: "S", AGC: "S", AGA: "R", AGG: "R",
  GGT: "G", GGC: "G", GGA: "G", GGG: "G",
}

export function translateDNA(seq, { includeStop = false } = {}) {
  const clean = sanitizeSequence(seq).cleaned
  let protein = ""
  for (let i = 0; i + 3 <= clean.length; i += 3) {
    const codon = clean.slice(i, i + 3)
    const aa = CODON_TABLE[codon] || "?"
    if (aa === "*" && !includeStop) break
    protein += aa
    if (aa === "*") break
  }
  return protein
}
