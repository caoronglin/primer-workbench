/**
 * Gene-structure layout helpers for the merged gene preview track (2026-09-10
 * design: gene / mRNA / CDS / UTR share one structure row per gene; separate
 * genes share rows when their coordinate spans do not overlap).
 *
 * All intervals are 0-based half-open template coordinates. These helpers
 * never merge different biological entities — genes keep their own structure
 * and isoforms are never fused into a fake "union transcript".
 */

/**
 * Greedy row packing for interval spans sorted by start. Returns the row
 * index per input interval; overlapping spans land on separate rows, the
 * minimum number of rows is used.
 */
export function packRows(intervals) {
  if (!Array.isArray(intervals)) return []
  const order = intervals
    .map((interval, index) => ({ index, start: interval.start, end: interval.end }))
    .sort((a, b) => a.start - b.start || a.end - b.end)
  const rowEnds = []
  const rows = new Array(intervals.length).fill(0)
  for (const { index, start, end } of order) {
    let row = rowEnds.findIndex((rowEnd) => start >= rowEnd)
    if (row === -1) {
      row = rowEnds.length
      rowEnds.push(end)
    } else {
      rowEnds[row] = end
    }
    rows[index] = row
  }
  return rows
}

/** Clip one half-open interval against another; null when empty. */
export function clippedSegment(part, bounds) {
  const start = Math.max(part.start, bounds.start)
  const end = Math.min(part.end, bounds.end)
  return end > start ? { start, end } : null
}

/**
 * Split exon content into painted segments within the exon outline:
 * CDS solid segments, 5′UTR and 3′UTR segments. Every part is clipped to the
 * exon; overlapping CDS/UTR annotations are left as separate segments and the
 * renderer paints CDS last, so a misannotated overlap never erases the CDS
 * call.
 */
export function segmentExonContent(exon, cdsParts, utrParts) {
  const clip = (parts) => (parts || [])
    .map((part) => clippedSegment(part, exon))
    .filter(Boolean)
    .sort((a, b) => a.start - b.start)
  return {
    cds: clip(cdsParts),
    utr5: clip(utrParts.filter((part) => part.kind === "five_prime_utr")),
    utr3: clip(utrParts.filter((part) => part.kind === "three_prime_utr")),
  }
}
