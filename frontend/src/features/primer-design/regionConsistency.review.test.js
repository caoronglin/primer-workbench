import { readFileSync } from "node:fs"
import { fileURLToPath } from "node:url"

import { describe, expect, it } from "vitest"

import { parseRegions, regionsToPairs } from "@/shared/lib/regions"

/**
 * The batch page used to carry its own region parser: it split on
 * `[-,，\s]+` and read the second number as a length no matter which syntax the
 * user typed, so "100-250" became `[100, 350)` on Batch while Primer Design read
 * it as `[100, 250)`. `batch_service` forwards those numbers to Primer3
 * unchanged, so a batch run silently designed a different interval than the
 * design page displayed.
 *
 * Two guards, and they prove different things:
 *  - the *behavioural* cases pin the meaning of the shared parser at runtime;
 *  - the *wiring* check is a static source assertion. It cannot prove runtime
 *    behaviour on its own, but it is the only thing that catches a page growing
 *    a private parser again while the shared module stays correct.
 */
// Resolved relative to this file, not through the "@/" bundler alias: this runs
// in Node, where that alias is not defined.
const PAGES = {
  batch: "../batch/BatchPage.jsx",
  design: "./PrimerDesignPage.jsx",
}

const readSource = (specifier) =>
  readFileSync(fileURLToPath(new URL(specifier, import.meta.url)), "utf8")

describe("region parsing has a single source of truth", () => {
  describe("meaning (runtime)", () => {
    const CASES = [
      ["100-250", [[100, 150]]],
      ["100,150", [[100, 150]]],
      ["0-100;200-250", [[0, 100], [200, 50]]],
      ["0-100;200,50", [[0, 100], [200, 50]]],
    ]

    it.each(CASES)("%s is read the same way every time", (input, expected) => {
      expect(regionsToPairs(parseRegions(input).regions)).toEqual(expected)
    })

    it("never sends the end offset as a length for a start-end range", () => {
      // The concrete regression: Batch produced [100, 350] for this input.
      expect(regionsToPairs(parseRegions("100-250").regions)).toEqual([[100, 150]])
    })
  })

  describe("wiring (static)", () => {
    it.each(Object.entries(PAGES))("%s imports the shared parser", (_name, specifier) => {
      const source = readSource(specifier)
      expect(source).toMatch(/from "@\/shared\/lib\/regions"/)
      expect(source).toMatch(/\bparseRegions\(/)
    })

    it.each(Object.entries(PAGES))("%s defines no private region parser", (_name, specifier) => {
      // A page-local parseRegions is the exact shape of the divergence that
      // produced the defect. The check is deliberately narrow: a bare
      // `split(/[-,，\s]+/)` appears legitimately elsewhere in both pages to
      // validate the numeric columns of the global-argument table
      // (`numericEntryHasWidth`, the `int-list` branch), which have nothing to
      // do with regions, and flagging those would only add noise.
      expect(readSource(specifier)).not.toMatch(/function parseRegions\s*\(/)
    })

    it("no other page parses region input its own way", () => {
      // Guards the next page that grows a region field.
      const offenders = Object.entries(PAGES)
        .filter(([, specifier]) => {
          const source = readSource(specifier)
          return /included_region|target_region|excluded_region/.test(source)
            && !source.includes('@/shared/lib/regions')
        })
        .map(([name]) => name)
      expect(offenders).toEqual([])
    })
  })
})
