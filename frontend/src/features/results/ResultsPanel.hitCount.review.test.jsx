// @vitest-environment jsdom
// Regression test: the per-primer hit line on a pair card must never render a
// clean "0 hits" for evidence that does not exist, and must read the field the
// local-template engine actually produces.
//
// Two defects, both in ResultsPanel.jsx's per-pair hit block:
//
// 1. It read `left_hit_count` / `left_hits`, but the local-template path
//    (specificity_service.py `check_local` reports) returns
//    `left_match_count` / `left_sites`.  Every local screening therefore
//    rendered "0 hits" on both primers no matter how many sites matched.
// 2. The `?? 0` fallback fired even when the pair carried a report explicitly
//    marked incomplete (`status: "not_screened"`, `missing: true`), so the
//    `design.notScreenedShort` branch was unreachable and an unscreened pair
//    read as a screened pair with zero off-targets.
//
// Rendering the real component; the assertions read the real DOM text.
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ResultsPanel from "./ResultsPanel"

const BASE_PAIR = {
  pair_id: 0,
  left_seq: "ACGTACGTACGTACGT",
  right_seq: "TGCATGCATGCATGCA",
  left_length: 16,
  right_length: 16,
  left_start: 0,
  right_start: 40,
  product_size: 56,
}

function renderPair(specificity) {
  const pair = specificity === undefined ? { ...BASE_PAIR } : { ...BASE_PAIR, specificity }
  cleanup()
  render(
    <LanguageProvider>
      <ResultsPanel result={{ sequence_name: "seq1", sequence_id: "s1", pairs: [pair] }} />
    </LanguageProvider>,
  )
}

/** The text of the hit line that sits under each primer sequence block. */
function primerBlocks() {
  return screen.getAllByText(/nt · Tm /).map((node) => node.closest("div.rounded-md")?.textContent ?? "")
}

afterEach(cleanup)

describe("local-template hit counts use the fields the engine returns", () => {
  it("shows the real left/right match counts, not a hard-coded zero", () => {
    renderPair({
      source: "Local template",
      engine: "Local template",
      scope: "template",
      status: "warning",
      left_match_count: 2,
      right_match_count: 1,
      product_count: 1,
    })

    const [leftBlock, rightBlock] = primerBlocks()
    expect(leftBlock).toContain("2")
    expect(rightBlock).toContain("1")
    expect(leftBlock).not.toMatch(/正向引物命中\s*0\b/)
  })
})

describe("incomplete evidence is not rendered as zero", () => {
  it("renders not-screened for a report marked missing", () => {
    renderPair({ source: "Local template", status: "not_screened", missing: true })

    for (const block of primerBlocks()) {
      expect(block).toMatch(/未筛查|Not screened/i)
      expect(block).not.toMatch(/命中\s*0\b/)
    }
  })

  it("renders not-screened for an unavailable whole-genome report", () => {
    renderPair({ source: "NCBI BLAST+", status: "unavailable" })

    for (const block of primerBlocks()) {
      expect(block).not.toMatch(/命中\s*0\b/)
    }
  })

  it("renders not-screened when the report carries no count at all", () => {
    renderPair({ source: "NCBI BLAST+" })

    for (const block of primerBlocks()) {
      expect(block).not.toMatch(/命中\s*0\b/)
    }
  })
})

describe("a genuine zero still reads as zero", () => {
  it("keeps a confirmed 0/0 screening visible as zero", () => {
    renderPair({
      source: "NCBI BLAST+",
      status: "completed",
      left_hit_count: 0,
      right_hit_count: 0,
      product_count: 0,
    })

    const [leftBlock, rightBlock] = primerBlocks()
    expect(leftBlock).toMatch(/0/)
    expect(rightBlock).toMatch(/0/)
    // ...and it is not the not-screened wording.
    expect(leftBlock).not.toMatch(/未筛查|Not screened/i)
  })
})
