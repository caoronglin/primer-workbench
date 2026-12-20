// @vitest-environment jsdom
// Regression test for defects confirmed by the 2026-09-26 review (see docs/optimization/code-review-ablation-2026-09-26.md,
// docs/optimization/wave2-full-repo-review-2026-09-26.md).
// Covered findings: V3-5, V3-6, V3-8, V3-9, V3-10, HONESTY (display layer).
//
// NAMING CONVENTION — tests whose name starts with "KNOWN DEFECT" assert that a
// defect is still present, i.e. they document current (wrong) behaviour and
// must be inverted once the defect is fixed. They are not a statement of
// intended behaviour. Everything else asserts intended behaviour.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { render, fireEvent, cleanup, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

const mocks = vi.hoisted(() => ({ quality: vi.fn(), export: vi.fn() }))
vi.mock("@/shared/api/hooks", () => ({
  useQualityAnalyze: () => ({ isPending: false, mutateAsync: mocks.quality }),
  useAnalysisExport: () => ({ isPending: false, mutateAsync: mocks.export }),
}))

import QualityReviewPage from "./QualityReviewPage"

const baseMetrics = {
  mismatch_rate: { score: 1, label: "0.0%", value: 0 },
  tm_match: { score: 0.9, label: "good", value: 0.5 },
  gc_content: { score: 0.8, label: "L:good/R:good", left_gc: 50, right_gc: 50 },
  gc_clamp: { score: 0.9, label: "L:good/R:good", left: "good", right: "good" },
  poly_x: { score: 0.9, label: "L:pass/R:pass", left: { max_run: 2, base: "A" }, right: { max_run: 2, base: "T" } },
  length: { score: 0.9, label: "L:good/R:good" },
  hairpin: { score: 0.9, label: "L:good/R:good", left_dg: -1, right_dg: -1 },
  homodimer: { score: 0.9, label: "L:good/R:good", left_dg: -1, right_dg: -1 },
  heterodimer: { score: 0.9, label: "good", dg: -1 },
  // Backend quality_service.py:453 sends score for end_stability.
  end_stability: { score: 0.95, label: "good", dg: null, value: null, left_value: null, right_value: null },
}

function makeResult(recommendations) {
  return {
    overall_score: 92,
    primer_score: 92,
    assay_validation: null,
    recommendations,
    metrics: baseMetrics,
    thermodynamics: {
      left: {}, right: {}, heterodimer_dg: -1, heterodimer_severity: "ok",
      end_stability_risk: "low",
    },
    sequences: {
      left: "ACGTACGTACGTACGTACGT", right: "TGCATGCATGCATGCATGCA",
      left_length: 20, right_length: 20, left_tm: 55, right_tm: 55,
      left_gc: 50, right_gc: 50, tm_diff: 0.5,
    },
  }
}

const ALL_CLEAR = "No computational risk flags were detected; confirm specificity and wet-lab validation before final use."

beforeEach(() => {
  sessionStorage.clear()
  sessionStorage.setItem("primer3-quality-review", JSON.stringify({ left: "ACGTACGTACGTACGTACGT", right: "TGCATGCATGCATGCATGCA" }))
})

async function renderResult(result) {
  mocks.quality.mockResolvedValue(result)
  const view = render(
    <LanguageProvider initialLang="en">
      <QualityReviewPage />
    </LanguageProvider>,
  )
  await waitFor(() => expect(mocks.quality).toHaveBeenCalled())
  await waitFor(() => expect(view.container.textContent).toContain("92"))
  return view
}

function renderReady(recommendations) {
  return renderResult(makeResult(recommendations))
}

/**
 * The pair-thermo "L: … / R: …" end-stability line (QualityReviewPage.jsx:660).
 * Located by its rendered text so the assertion is about the element the user
 * actually sees, not about a hardcoded class string.
 */
function endStabilityPairNode(container) {
  return [...container.querySelectorAll("div.font-mono.font-semibold")]
    .find((node) => /^L: .+ \/ R: .+$/.test(node.textContent))
}

function endStabilityMetricCard(container) {
  const titles = [...container.querySelectorAll("div")].filter((node) => node.textContent === "3' end stability")
  return titles.map((node) => node.closest("div.rounded-lg.border")).find(Boolean)
}

afterEach(() => cleanup())

describe("V3-9", () => {
  it("renders the raw quality.overclamped key", async () => {
    const result = makeResult([ALL_CLEAR])
    result.metrics.gc_clamp = { score: 0.4, label: "L:overclamped/R:overclamped", left: "overclamped", right: "overclamped" }
    result.assay_validation = {
      status: "warning",
      score: 50,
      checks: { amplicon_size: { value: 900, score: 0, label: "not_a_real_label" } },
    }
    mocks.quality.mockResolvedValue(result)
    const view = render(
      <LanguageProvider initialLang="en">
        <QualityReviewPage />
      </LanguageProvider>,
    )
    await waitFor(() => expect(view.container.textContent).toContain("92"))
    console.log("V3-9 raw-key occurrences:", (view.container.textContent.match(/quality\.overclamped/g) || []).length, "| dead default:", view.container.textContent.includes("not_a_real_label"))
    expect(view.container.textContent).toContain("quality.overclamped")
    // defaultValue fallback is dead: the raw key "quality.not_a_real_label" shows instead.
    expect(view.container.textContent).toContain("quality.not_a_real_label")
  })
})

describe("V3-10", () => {
  it("clicks an anchor attached to the document, then revokes the URL", async () => {
    const { container } = await renderReady([ALL_CLEAR])
    const attached = []
    const revoked = []
    URL.createObjectURL = vi.fn(() => "blob:mock")
    URL.revokeObjectURL = vi.fn((u) => revoked.push(u))
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() {
      attached.push(document.body.contains(this))
    })
    mocks.export.mockResolvedValue({ blob: new Blob(["x"]), filename: "q.xlsx" })
    const button = [...container.querySelectorAll("button")].find((b) => /XLSX/.test(b.textContent))
    fireEvent.click(button)
    await waitFor(() => expect(mocks.export).toHaveBeenCalled())
    await waitFor(() => expect(revoked.length).toBe(1))
    // Firefox/Safari ignore a click on a detached anchor: the download must be
    // in the document at click time, and removed again afterwards.
    expect(attached).toEqual([true])
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1)
    expect(document.querySelector("a[download='q.xlsx']")).toBeNull()
  })
})

describe("V3-6", () => {
  it("KNOWN DEFECT (V3-6): the end_stability metric card ignores the backend score and paints a hardcoded 50%", async () => {
    // QualityReviewPage.jsx:748 never passes `score` to the end_stability
    // MetricCard, so MetricCard's `safeScore` fallback (0.5) fires for every
    // result — baseMetrics.end_stability.score is 0.95 here. Asserted so the
    // defect cannot quietly ship as "correct"; invert once the score is wired.
    const { container } = await renderReady([ALL_CLEAR])
    const card = endStabilityMetricCard(container)
    expect(card).toBeTruthy()
    console.log("V3-6 CARD:", card.textContent, "| warning:", card.innerHTML.includes("bg-warning"))
    expect(card.textContent).toContain("50%")
    expect(card.innerHTML).toContain("bg-warning")
  })
})

describe("HONESTY end_stability presentation", () => {
  it("never paints an unknown end-stability risk with the success colour", async () => {
    // Evidence honesty (AGENTS.md): evidence that could not be computed is
    // `unknown`, and `unknown` must not look like a screened-clean "pass".
    const result = makeResult([ALL_CLEAR])
    result.thermodynamics.end_stability_risk = "unknown"
    const { container } = await renderResult(result)
    const node = endStabilityPairNode(container)
    expect(node).toBeTruthy()
    console.log("HONESTY unknown-risk class:", node.className)
    expect(node.className).not.toContain("text-success")
    // Neutral, using an existing semantic token (theme.css --color-muted-foreground).
    expect(node.className).toContain("text-muted-foreground")
  })

  it("keeps the screened-clean (pass) end-stability risk on the success colour", async () => {
    // Control for the test above: the neutral treatment is for unavailable
    // evidence only, not a blanket removal of the success colour.
    const result = makeResult([ALL_CLEAR])
    result.thermodynamics.end_stability_risk = "pass"
    const { container } = await renderResult(result)
    const node = endStabilityPairNode(container)
    expect(node.className).toContain("text-success")
  })

  it("renders an em dash for a failed measurement instead of +0.00 kcal/mol", async () => {
    // The backend sends value/left_value/right_value = null when the
    // end-stability calculation failed (quality_service.py _end_stability_score
    // -> "unknown"). Number(null) === 0, so a missing null short-circuit used
    // to print a measured-looking "+0.00 kcal/mol".
    const result = makeResult([ALL_CLEAR])
    expect(result.metrics.end_stability.value).toBeNull()
    expect(result.metrics.end_stability.left_value).toBeNull()
    expect(result.metrics.end_stability.right_value).toBeNull()
    const { container } = await renderResult(result)
    const node = endStabilityPairNode(container)
    expect(node.textContent).toBe("L: — / R: —")
    expect(container.textContent).not.toContain("+0.00 kcal/mol")
  })

  it("does not print +0.00 kcal/mol in the end_stability metric card either", async () => {
    const { container } = await renderResult(makeResult([ALL_CLEAR]))
    const card = endStabilityMetricCard(container)
    expect(card.textContent).toContain("L: — / R: —")
    expect(card.textContent).not.toContain("+0.00 kcal/mol")
  })

  it("localizes the unknown quality label instead of printing the raw token", async () => {
    const result = makeResult([ALL_CLEAR])
    result.metrics.end_stability.label = "unknown"
    const { container } = await renderResult(result)
    const card = endStabilityMetricCard(container)
    console.log("HONESTY unknown label card:", card.textContent)
    expect(card.textContent).toContain("Unknown")
    expect(card.textContent).not.toContain("unknown")
  })
})

describe("V3-5", () => {
  it("all-clear recommendation renders destructive icon", async () => {
    const { container } = await renderReady([ALL_CLEAR])
    const li = container.querySelector("li")
    const svg = li.querySelector("svg")
    console.log("V3-5 LI:", li.textContent, "| svg class:", svg.getAttribute("class"))
    expect(svg.getAttribute("class")).toContain("text-destructive")
    expect(svg.getAttribute("class")).not.toContain("text-success")
  })
})
