import { describe, expect, it } from "vitest"

import { parseRegions, regionsToPairs, regionsToPreview } from "@/shared/lib/regions"

/**
 * `100-250` used to mean [100, 250) on Primer Design and [100, 350) on Batch,
 * and the batch page forwarded the latter to Primer3 as `start,length`. These
 * tests pin one meaning for both pages, because a batch run and a single design
 * over the same text must design the same interval.
 */
describe("parseRegions", () => {
  it("reads start-end as a half-open range", () => {
    expect(parseRegions("100-250").regions).toEqual([{ start: 100, length: 150 }])
  })

  it("still reads the legacy start,length form", () => {
    expect(parseRegions("100,150").regions).toEqual([{ start: 100, length: 150 }])
  })

  it("still reads the legacy whitespace form", () => {
    expect(parseRegions("100 150").regions).toEqual([{ start: 100, length: 150 }])
  })

  it("accepts the full-width comma and all three dash characters", () => {
    for (const dash of ["-", "–", "—"]) {
      expect(parseRegions(`100${dash}250`).regions).toEqual([{ start: 100, length: 150 }])
    }
    expect(parseRegions("100，150").regions).toEqual([{ start: 100, length: 150 }])
  })

  it("reads several regions separated by ; or ；", () => {
    const expected = [
      { start: 0, length: 100 },
      { start: 200, length: 50 },
    ]
    expect(parseRegions("0-100;200-250").regions).toEqual(expected)
    expect(parseRegions("0-100；200-250").regions).toEqual(expected)
  })

  it("mixes both syntaxes across regions", () => {
    // Regions are separated by `;`; within one region the syntax is one of the
    // two. A comma alone cannot separate two regions without being ambiguous
    // with the legacy `start,length` form, so it does not.
    expect(parseRegions("0-100;200,50").regions).toEqual([
      { start: 0, length: 100 },
      { start: 200, length: 50 },
    ])
  })

  it("does not treat a comma as a region separator", () => {
    // "0-100,200,50" is not three regions; refusing it beats guessing which
    // reading the user meant.
    expect(parseRegions("0-100,200,50").invalid).toBe(true)
  })

  it.each([
    ["", { regions: [], invalid: false, outOfBounds: false }],
    ["   ", { regions: [], invalid: false, outOfBounds: false }],
    [";;", { regions: [], invalid: false, outOfBounds: false }],
  ])("treats %j as empty", (input, expected) => {
    const state = parseRegions(input)
    expect(state.regions).toEqual(expected.regions)
    expect(state.invalid).toBe(expected.invalid)
  })

  it.each([
    ["100"],
    ["abc"],
    ["100-"],
    ["-250"],
    ["100-50"],
    ["100-"],
    ["-100"],
    ["100,,250"],
    ["100--250"],
  ])("marks %j invalid and yields nothing for it", (input) => {
    const state = parseRegions(input)
    expect(state.regions).toEqual([])
    expect(state.invalid).toBe(true)
  })

  it("rejects a zero or negative length", () => {
    expect(parseRegions("100,0").invalid).toBe(true)
    expect(parseRegions("100-100").invalid).toBe(true)
  })

  it("flags a region past the template length", () => {
    const state = parseRegions("100-250", 200)
    expect(state.outOfBounds).toBe(true)
    expect(state.regions).toHaveLength(1)
  })

  it("does not flag out-of-bounds when the length is unknown", () => {
    expect(parseRegions("100-250").outOfBounds).toBe(false)
  })

  it("keeps the good regions when a sibling entry is malformed", () => {
    const state = parseRegions("0-100;nonsense;200-250")
    expect(state.regions).toEqual([
      { start: 0, length: 100 },
      { start: 200, length: 50 },
    ])
    expect(state.invalid).toBe(true)
  })
})

describe("regionsToPreview", () => {
  it("shows the half-open interval the user typed", () => {
    expect(regionsToPreview(parseRegions("100-250").regions)).toBe("[100,250)")
  })

  it("joins several regions", () => {
    expect(regionsToPreview(parseRegions("0-100;200-250").regions)).toBe("[0,100) · [200,250)")
  })
})

describe("regionsToPairs", () => {
  it("produces the [start, length] pairs the batch API takes", () => {
    expect(regionsToPairs(parseRegions("100-250").regions)).toEqual([[100, 150]])
  })
})
