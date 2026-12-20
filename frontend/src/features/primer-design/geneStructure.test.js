import { describe, expect, it } from "vitest"
import { clippedSegment, packRows, segmentExonContent } from "./geneStructure"

describe("packRows", () => {
  it("shares a row for non-overlapping spans and adds the minimum extra rows", () => {
    const rows = packRows([
      { start: 0, end: 100 },
      { start: 100, end: 200 },
      { start: 150, end: 250 },
      { start: 300, end: 400 },
    ])
    expect(rows[0]).toBe(0)
    expect(rows[1]).toBe(0)
    expect(rows[2]).toBe(1)
    expect(rows[3]).toBe(0)
  })

  it("treats half-open touching spans as non-overlapping", () => {
    expect(packRows([{ start: 0, end: 50 }, { start: 50, end: 80 }])).toEqual([0, 0])
  })
})

describe("clippedSegment", () => {
  it("returns null for empty intersections and clips partial overlaps", () => {
    expect(clippedSegment({ start: 0, end: 10 }, { start: 10, end: 20 })).toBeNull()
    expect(clippedSegment({ start: 0, end: 15 }, { start: 10, end: 20 })).toEqual({ start: 10, end: 15 })
  })
})

describe("segmentExonContent", () => {
  it("clips CDS and UTR segments to the exon without fusing entities", () => {
    const exon = { start: 100, end: 300 }
    const result = segmentExonContent(
      exon,
      [{ start: 80, end: 180 }],
      [
        { start: 100, end: 140, kind: "five_prime_utr" },
        { start: 250, end: 320, kind: "three_prime_utr" },
      ],
    )
    expect(result.cds).toEqual([{ start: 100, end: 180 }])
    expect(result.utr5).toEqual([{ start: 100, end: 140 }])
    expect(result.utr3).toEqual([{ start: 250, end: 300 }])
  })

  it("keeps a misannotated CDS/UTR overlap as separate segments", () => {
    const result = segmentExonContent(
      { start: 0, end: 100 },
      [{ start: 20, end: 60 }],
      [{ start: 40, end: 80, kind: "three_prime_utr" }],
    )
    expect(result.cds).toEqual([{ start: 20, end: 60 }])
    expect(result.utr3).toEqual([{ start: 40, end: 80 }])
  })
})
