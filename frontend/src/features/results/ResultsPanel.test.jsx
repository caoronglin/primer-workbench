// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ResultsPanel, { BOWTIE_ANALYSIS_STORAGE_KEY, serializeDesignResult } from "./ResultsPanel"
import { downloadExport } from "@/shared/api/hooks"
import { findA11yViolations } from "@/test-utils/a11y"

vi.mock("@/shared/api/hooks", () => ({
  downloadExport: vi.fn(),
}))

const result = {
  status: "ok",
  pair_count: 1,
  candidate_count: 300,
  candidate_multiplier: 100,
  metrics: { sequence_length: 120, gc_content: 0.5 },
  pairs: [{
    pair_id: 0,
    quality: "good",
    product_size: 100,
    left_seq: "ACGTACGTACGTACGTACGT",
    right_seq: "TGCATGCATGCATGCATGCA",
    left_start: 10,
    left_length: 20,
    left_tm: 60,
    left_gc: 50,
    right_start: 90,
    right_length: 20,
    right_tm: 60.5,
    right_gc: 50,
    pair_penalty: 0.25,
    rank: 1,
    quality_score: 92.4,
    validation_score: 94.1,
    validation_status: "pass",
    candidate_rank: 1,
    mismatch_count: 1,
    mismatch_rate: 0.05,
    left_mismatch_count: 1,
    right_mismatch_count: 0,
    left_mismatch_rate: 0.05,
    right_mismatch_rate: 0,
    bowtie: {
      left_score: 100,
      right_score: 80,
      pair_score: 90,
      left_mismatch_rate: 0.05,
      right_mismatch_rate: 0,
      scope: "10kb_window",
      left_hits: [],
      right_hits: [],
      amplicon_count: 1,
      target_status: "on_target",
      on_target_amplicon_count: 1,
      off_target_amplicon_count: 0,
      left: { best_hit: { three_prime_seed_mismatches: 0 } },
      right: { best_hit: { three_prime_seed_mismatches: 1 } },
    },
  }],
}

const blastResultPair = {
  ...result.pairs[0],
  specificity: {
    source: "NCBI BLAST+",
    specific: true,
    status: "single_amplicon",
    left_hits: [{ seqid: "chr1", start: 101, end: 120, strand: "+", mismatches: 0, query_coverage: 100 }],
    right_hits: [{ seqid: "chr1", start: 201, end: 220, strand: "-", mismatches: 0, query_coverage: 100 }],
    left_hit_count: 1,
    right_hit_count: 1,
    left_exact_hit_count: 1,
    right_exact_hit_count: 1,
    left_off_target_hit_count: 0,
    right_off_target_hit_count: 0,
    on_target_amplicon_count: 1,
    off_target_amplicon_count: 0,
    amplicons: [{ seqid: "chr1", start: 101, end: 220, length: 120, target_class: "on_target" }],
  },
}

function renderResults(props = {}) {
  return render(
    <LanguageProvider initialLang="en">
      <ResultsPanel result={result} isLoading={false} error={null} {...props} />
    </LanguageProvider>,
  )
}

/** Pick an option from the shared custom dropdown (trigger button + panel). */
function chooseOption(trigger, optionName) {
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole("option", { name: optionName }))
}

describe("single-design export controls", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionStorage.clear()
    window.location.hash = ""
  })
  afterEach(() => cleanup())

  it("serializes the complete design response as readable JSON", () => {
    expect(JSON.parse(serializeDesignResult(result))).toEqual(result)
  })

  it("offers JSON and clearly disables server XLSX without a job id", () => {
    renderResults()
    fireEvent.click(screen.getByRole("button", { name: "Download results" }))

    expect(screen.getByRole("menuitem", { name: "Export JSON" })).toBeTruthy()
    const xlsx = screen.getByRole("menuitem", { name: "Export XLSX (server job required)" })
    expect(xlsx.disabled).toBe(true)
    expect(downloadExport).not.toHaveBeenCalled()
  })

  it("shows non-specificity rates and counts on design cards", () => {
    renderResults()

    expect(screen.getByText("Design score: 92.4")).toBeTruthy()
    expect(screen.getByText("Template mismatch rate")).toBeTruthy()
    // This pair has no BLAST specificity evidence, so both primer cards must
    // say "Not screened" instead of rendering a clean zero.
    expect(screen.getAllByText("Not screened")).toHaveLength(2)
    expect(screen.getAllByText("5.00%")).toHaveLength(1)
  })

  it("shows Bowtie scoring evidence on design cards", () => {
    renderResults()
    fireEvent.click(screen.getByRole("button", { name: "More details" }))

    expect(screen.getByText("Bowtie scoring results")).toBeTruthy()
    expect(screen.getByText("Forward score")).toBeTruthy()
    expect(screen.getByText("90.0")).toBeTruthy()
    expect(screen.getByText("On target")).toBeTruthy()
    expect(screen.getByText("3′ seed non-specific differences")).toBeTruthy()
  })

  it("shows BLAST hit counts and expandable hit details", () => {
    const { container } = renderResults({ result: { ...result, pairs: [blastResultPair] } })
    // Per-primer genome specificity is shown on the always-visible primer cards.
    expect(container.textContent).toContain("forward hits 1")
    expect(container.textContent).toContain("reverse hits 1")
    fireEvent.click(screen.getByRole("button", { name: "More details" }))

    expect(screen.getByText("NCBI BLAST+ results")).toBeTruthy()
    expect(screen.getByText("Specific")).toBeTruthy()
    expect(screen.getAllByText("1 (1 exact)")).toHaveLength(2)
    fireEvent.click(screen.getByText("Show BLAST hit details"))
    expect(screen.getByText(/chr1:101..120/)).toBeTruthy()
  })

  it("hides candidate-pool summaries while retaining the validation score", () => {
    renderResults()

    expect(screen.queryByText(/Evaluated 300 candidates; showing the best 1 pair/)).toBeNull()
    expect(screen.getByText("Validation score: 94.1")).toBeTruthy()
  })

  it("sorts candidates by Primer3 penalty when selected", () => {
    const pairs = [
      { ...result.pairs[0], pair_id: 0, pair_penalty: 4, validation_score: 98 },
      { ...result.pairs[0], pair_id: 1, pair_penalty: 1, validation_score: 80 },
    ]
    renderResults({ result: { ...result, pairs } })

    chooseOption(screen.getByRole("combobox", { name: "Sort by" }), "Primer3 penalty (low to high)")

    expect(screen.getAllByText(/Penalty (4.00|1.00)/).map((element) => element.textContent)).toEqual(["Penalty 1.00", "Penalty 4.00"])
  })

  it("explains design, validation, and penalty scores", () => {
    renderResults()

    expect(screen.getByTitle("Design score reflects Primer3 candidate design quality.")).toBeTruthy()
    expect(screen.getByTitle(/Validation score combines Primer3/)).toBeTruthy()
    expect(screen.getByTitle(/Lower Primer3 penalty/)).toBeTruthy()
  })


  it("keeps safety tiers ahead of numeric validation scores in every view", () => {
    const base = result.pairs[0]
    const pairs = [
      { ...base, pair_id: 3, rank: 4, validation_status: "fail", recommendation_tier: "rejected", validation_score: 100, recommendation_score: 100 },
      { ...base, pair_id: 2, rank: 3, validation_status: "not_screened", recommendation_tier: "pending", validation_score: 99, recommendation_score: null },
      { ...base, pair_id: 1, rank: 2, validation_status: "warning", recommendation_tier: "review", validation_score: 60, recommendation_score: 60 },
      { ...base, pair_id: 0, rank: 1, validation_status: "pass", recommendation_tier: "recommended", validation_score: 40, recommendation_score: 40 },
    ]
    renderResults({ result: { ...result, pairs } })

    const tiers = [...document.querySelectorAll("[data-recommendation-tier]")]
      .map((element) => element.dataset.recommendationTier)
    expect(tiers).toEqual(["recommended", "review", "pending", "rejected"])

    fireEvent.change(screen.getByRole("combobox", { name: "Sort by" }), { target: { value: "penalty" } })
    const penaltyTiers = [...document.querySelectorAll("[data-recommendation-tier]")]
      .map((element) => element.dataset.recommendationTier)
    expect(penaltyTiers).toEqual(["recommended", "review", "pending", "rejected"])
  })


  it("never labels a specificity hard failure as recommended or excellent", () => {
    const rejected = {
      ...result.pairs[0],
      quality: "excellent",
      validation_status: "fail",
      recommendation_tier: "rejected",
      recommendation_eligible: false,
    }
    renderResults({ result: { ...result, pairs: [rejected] } })

    expect(screen.getByText("Rejected")).toBeTruthy()
    expect(screen.queryByText("Excellent")).toBeNull()
    expect(document.querySelector('[data-recommendation-tier="rejected"]')).toBeTruthy()
  })

  it("keeps provisional pairs hidden while final screening is pending", () => {
    renderResults({ result: null, isSpecificityPending: true })

    expect(screen.queryByText("Final candidate screening in progress…")).toBeNull()
    expect(screen.queryByText("ACGTACGTACGTACGTACGT")).toBeNull()
    expect(screen.queryByRole("button", { name: "Download results" })).toBeNull()
  })

  it("shows primer sequences by default and keeps thermo/evidence collapsed", () => {
    const safePair = {
      ...result.pairs[0],
      mismatch_count: 0,
      mismatch_rate: 0,
      left_mismatch_count: 0,
      right_mismatch_count: 0,
      left_mismatch_rate: 0,
      right_mismatch_rate: 0,
      bowtie: null,
      recommendation_tier: "recommended",
      pair_thermo: { heterodimer_dg: -3, heterodimer_risk: "pass", tm_diff: 0.5, tm_diff_risk: "pass" },
    }
    renderResults({ result: { ...result, pairs: [safePair] } })

    const toggle = screen.getByRole("button", { name: "More details" })
    expect(toggle.getAttribute("aria-expanded")).toBe("false")
    expect(toggle.getAttribute("aria-controls")).toBeNull()
    // Primer sequences are always visible; mismatch evidence and thermodynamics
    // live behind the expand toggle.
    expect(screen.getByText("ACGTACGTACGTACGTACGT")).toBeTruthy()
    expect(screen.getByText("Template mismatch rate")).toBeTruthy()
    expect(screen.queryByText("Compl any/end")).toBeNull()
    fireEvent.click(toggle)
    expect(screen.getByRole("button", { name: "Less details" }).getAttribute("aria-expanded")).toBe("true")
    expect(screen.getByText("Compl any/end")).toBeTruthy()
  })

  it("keeps medium-risk cards compact too and expands on demand", () => {
    const reviewPair = {
      ...result.pairs[0],
      validation_status: "warning",
      recommendation_tier: "review",
      pair_thermo: { heterodimer_dg: -8, heterodimer_risk: "warning", tm_diff: 3, tm_diff_risk: "warning" },
    }
    renderResults({ result: { ...result, pairs: [reviewPair] } })

    const toggle = screen.getByRole("button", { name: "More details" })
    expect(toggle.getAttribute("aria-expanded")).toBe("false")
    // The risk badge and the primer sequences are visible without expanding;
    // the thermodynamics are not.
    expect(screen.getByText("Review")).toBeTruthy()
    expect(screen.getByText("ACGTACGTACGTACGTACGT")).toBeTruthy()
    expect(screen.queryByText("Compl any/end")).toBeNull()
    fireEvent.click(toggle)
    expect(screen.getByRole("button", { name: "Less details" }).getAttribute("aria-expanded")).toBe("true")
    expect(screen.getByText("Compl any/end")).toBeTruthy()
  })

  it("falls back safely when the server sends an unknown recommendation tier", () => {
    const futurePair = { ...result.pairs[0], recommendation_tier: "future_tier" }
    renderResults({ result: { ...result, pairs: [futurePair] } })

    expect(screen.getByText("Pending specificity")).toBeTruthy()
    expect(screen.queryByText("pair.recommendation.future_tier")).toBeNull()
  })

  it("opens not-screened quality details rather than treating them as clear", () => {
    const pendingPair = {
      ...result.pairs[0],
      validation_status: "not_screened",
      recommendation_tier: "pending",
      pair_thermo: { heterodimer_dg: -3, heterodimer_risk: "pass", tm_diff: 0.5, tm_diff_risk: "pass" },
    }
    renderResults({ result: { ...result, pairs: [pendingPair] } })

    // Not-screened candidates are never silently treated as clear: the badge
    // says so, and the audit explains it once expanded.
    expect(screen.getByText("Pending specificity")).toBeTruthy()
    const toggle = screen.getByRole("button", { name: "More details" })
    expect(toggle.getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(toggle)
    expect(screen.getByText("Validation evidence")).toBeTruthy()
    expect(screen.getByText("Specificity evidence is missing or incomplete; this candidate is excluded from the pass group.")).toBeTruthy()
  })

  it("marks non-specific hard failures in the always-visible annotation", () => {
    const failed = {
      ...result.pairs[0],
      validation_status: "fail",
      recommendation_tier: "rejected",
      validation: { checks: { hard_fail: true, hard_fail_reasons: ["blast_specificity_below_45"] } },
      mismatch_rate: 0.12,
    }
    renderResults({ result: { ...result, pairs: [failed] } })

    const note = document.querySelector('[data-specificity-note="destructive"]')
    expect(note).toBeTruthy()
    expect(note.className).toContain("text-destructive")
    expect(screen.getByText("Hard fail: BLAST specificity score is below the threshold (multiple binding sites or off-target products).")).toBeTruthy()
    expect(screen.getByText("12.00%").className).toContain("text-destructive")
    // The former always-visible mismatch grid is collapsed.
    expect(screen.queryByText("Template non-specificity evidence")).toBeNull()
  })

  it("uses the server export endpoint for XLSX when a job id exists", () => {
    renderResults({ jobId: "job-123456" })
    fireEvent.click(screen.getByRole("button", { name: "Download results" }))
    fireEvent.click(screen.getByRole("menuitem", { name: "Export XLSX" }))

    expect(downloadExport).toHaveBeenCalledWith("job-123456", "xlsx", "pairs")
  })

  it("translates the export options in Chinese", () => {
    render(
      <LanguageProvider initialLang="zh">
        <ResultsPanel result={result} isLoading={false} error={null} />
      </LanguageProvider>,
    )
    fireEvent.click(screen.getByRole("button", { name: "下载结果" }))

    expect(screen.getByRole("menuitem", { name: "导出 JSON" })).toBeTruthy()
    expect(screen.getByRole("menuitem", { name: "导出 XLSX（需要服务器任务）" })).toBeTruthy()
  })

  it("supports pair selection and highlights the selected card", () => {
    const multiPairs = [
      { ...result.pairs[0], pair_id: 0, rank: 1 },
      { ...result.pairs[0], pair_id: 1, rank: 2 },
      { ...result.pairs[0], pair_id: 2, rank: 3 },
    ]
    const onSelect = vi.fn()
    const { container } = render(
      <LanguageProvider initialLang="en">
        <ResultsPanel result={{ ...result, pairs: multiPairs }} isLoading={false} error={null} selectedPairId={1} onSelectPairId={onSelect} />
      </LanguageProvider>,
    )

    const cards = container.querySelectorAll('button[aria-pressed]')
    expect(cards.length).toBe(3)

    fireEvent.click(cards[2])
    expect(onSelect).toHaveBeenCalledWith(2)
  })

  it("hands the candidate pair to the Bowtie 1 analysis page", () => {
    renderResults()
    fireEvent.click(screen.getByRole("button", { name: "Bowtie 1 analysis" }))

    expect(JSON.parse(sessionStorage.getItem(BOWTIE_ANALYSIS_STORAGE_KEY))).toEqual({
      left: "ACGTACGTACGTACGTACGT",
      right: "TGCATGCATGCATGCATGCA",
      genome_id: null,
      coordinate_seqid: null,
      coordinate_position: null,
    })
    expect(window.location.hash).toBe("#/specificity")
  })

  it("forwards genome context to the Bowtie handoff when the result has it", () => {
    renderResults({
      result: {
        ...result,
        genome_id: "genome-1",
        coordinate_seqid: "chr1",
        coordinate_position: 500,
      },
    })
    fireEvent.click(screen.getByRole("button", { name: "Bowtie 1 analysis" }))

    expect(JSON.parse(sessionStorage.getItem(BOWTIE_ANALYSIS_STORAGE_KEY))).toMatchObject({
      genome_id: "genome-1",
      coordinate_seqid: "chr1",
      coordinate_position: 500,
    })
  })
})

describe("pending asynchronous BLAST evidence UX", () => {
  afterEach(() => cleanup())

  it("retains candidates and calculated design information without claiming a BLAST pass", () => {
    const { container } = renderResults({
      result: { ...result, pairs: [blastResultPair] },
      isSpecificityPending: true,
    })
    expect(screen.getByText("Candidates ready; genome-wide screening pending")).toBeTruthy()
    expect(screen.getByText("Pending specificity")).toBeTruthy()
    expect(container.querySelector('[data-screening-kind="auxiliary_only"]')).not.toBeNull()
    expect(screen.getByRole("button", { name: "More details" })).toBeTruthy()
    expect(screen.queryByText("No potential off-target amplicon within the screened scope.")).toBeNull()
  })
})

describe("accessibility smoke", () => {
  afterEach(() => cleanup())

  it("has no axe violations in the single-result view", async () => {
    const { container } = renderResults()
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
