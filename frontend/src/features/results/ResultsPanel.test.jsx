// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ResultsPanel, { serializeDesignResult } from "./ResultsPanel"
import { downloadExport } from "@/shared/api/hooks"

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
    bowtie: {
      left_score: 100,
      right_score: 80,
      pair_score: 90,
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

function renderResults(props = {}) {
  return render(
    <LanguageProvider initialLang="en">
      <ResultsPanel result={result} isLoading={false} error={null} {...props} />
    </LanguageProvider>,
  )
}

describe("single-design export controls", () => {
  beforeEach(() => vi.clearAllMocks())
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

  it("keeps mismatch-aware scoring without exposing the mismatch metric", () => {
    renderResults()

    expect(screen.getByText("Design score: 92.4")).toBeTruthy()
    expect(screen.queryByText("Mismatch rate: 5.0%")).toBeNull()
  })

  it("keeps whole-genome Bowtie evidence out of design cards", () => {
    renderResults()

    expect(screen.queryByText(/Bowtie F\/R: 100 \/ 80/)).toBeNull()
    expect(screen.queryByText(/Bowtie 1/)).toBeNull()
    expect(screen.queryByText("Pair score")).toBeNull()
    expect(screen.queryByText("On target")).toBeNull()
    expect(screen.queryByText("3′ seed mismatches")).toBeNull()
  })

  it("hides candidate-pool summaries while retaining the validation score", () => {
    renderResults()

    expect(screen.queryByText(/Evaluated 300 candidates; showing the best 1 pair/)).toBeNull()
    expect(screen.getByText("Validation score: 94.1")).toBeTruthy()
  })

  it("keeps provisional pairs hidden while final screening is pending", () => {
    renderResults({ result: null, isSpecificityPending: true })

    expect(screen.queryByText("Final candidate screening in progress…")).toBeNull()
    expect(screen.queryByText("ACGTACGTACGTACGTACGT")).toBeNull()
    expect(screen.queryByRole("button", { name: "Download results" })).toBeNull()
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
})
