// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import SynthesisPage from "./SynthesisPage"

const PROTEIN = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ"

const REPORT = {
  status: "completed",
  input_kind: "protein",
  genetic_code: "standard",
  seed: 7,
  baseline_dna: "ATGAAAACTGCTTATATT",
  optimized_dna: "ATGAAAACCGCGTATAT",
  baseline_protein: PROTEIN + "*",
  optimized_protein: PROTEIN + "*",
  protein_identity_ratio: 1.0,
  protein_identical: true,
  constraints: [
    {
      name: "translation_preserved",
      satisfied_before: true,
      satisfied_after: true,
      violations_before: 0,
      violations_after: 0,
      detail: "re-translated with Biopython and compared residue by residue",
    },
    {
      name: "max_homopolymer_8",
      satisfied_before: false,
      satisfied_after: true,
      violations_before: 2,
      violations_after: 0,
      detail: "longest run 7 nt (limit 8)",
    },
  ],
  rejected_patterns: [],
  objective: {
    codon_table_id: "dnachisel:e_coli",
    codon_table_version: "3.2.16",
    codon_table_sha256: "5086d4fdfd4e112233445566778899aabbccddeeff0011223344556677889900",
    mean_codon_usage_frequency: 0.488364,
    gc_percent: 55.455,
    interpretation: "It is not the CAI and not an expression probability.",
  },
  objective_score_raw: -5.763,
  objective_score_note: "DnaChisel CodonOptimize's raw score. It is not a CAI, not an expression probability.",
  diff_sites: [{ codon_index: 4, dna_start: 12, dna_end: 15, baseline_codon: "TGC", optimized_codon: "CGC", amino_acid: "R" }],
  changed_codon_count: 1,
  changed_nucleotide_count: 2,
  elapsed_ms: 148.0,
  engine: { name: "dnachisel", version: "3.2.16", objective: "CodonOptimize", recheck: "independent" },
  warnings: [],
}

const optimize = vi.fn()
const getJob = vi.fn()
const saveTemplate = vi.fn()

vi.mock("@/shared/api/hooks", () => ({
  useSynthesisOptimize: () => ({ mutate: optimize, isPending: false, isError: false, error: null }),
  useSaveSynthesisTemplate: () => ({ mutate: saveTemplate, isPending: false, isError: false, error: null }),
  useJob: (jobId) => ({ data: jobId ? getJob(jobId) : undefined }),
}))

vi.mock("@/shared/lib/i18n", () => ({
  useT: () => (key, params = {}) => {
    const table = {
      "synthesis.title": "合成优化",
      "synthesis.inputKind": "输入类型",
      "synthesis.kindProtein": "蛋白序列（反向翻译）",
      "synthesis.kindCds": "CDS（重写密码子）",
      "synthesis.sequence": "序列",
      "synthesis.seed": "随机种子",
      "synthesis.seedInvalid": "种子必须是非负整数",
      "synthesis.avoidEnzymes": "回避的酶",
      "synthesis.maxHomopolymer": "同聚物上限",
      "synthesis.avoidPatterns": "回避的片段",
      "synthesis.run": "运行优化",
      "synthesis.resultTitle": "优化结果",
      "synthesis.proteinIdentical": "蛋白完全一致",
      "synthesis.proteinChanged": "蛋白已改变（一致率 {ratio}）",
      "synthesis.changedCodons": "改动 {n} 个密码子",
      "synthesis.changedBases": "改动 {n} 个碱基",
      "synthesis.elapsed": "耗时 {ms} ms",
      "synthesis.constraintBeforeAfter": "优化前 {before} 处 / 优化后 {after} 处",
      "synthesis.baselineDna": "基线 DNA（优化前）",
      "synthesis.optimizedDna": "优化后 DNA",
      "synthesis.scoreRaw": "非最优惩罚（0 = 无非最优密码子）：{value}",
      "synthesis.usageFrequency": "密码子使用频率均值：{value}",
      "synthesis.diffTitle": "改动位点（{n}）",
      "synthesis.diffCodonIndex": "密码子序号",
      "synthesis.diffBefore": "优化前",
      "synthesis.diffAfter": "优化后",
      "synthesis.diffAminoAcid": "氨基酸",
      "synthesis.jobFailed": "优化任务失败",
      "synthesis.jobInfeasible": "约束无法同时满足，没有序列能同时满足这些条件",
      "synthesis.jobTimeout": "超过时限仍未完成，已停止；没有产生序列",
      "synthesis.jobCancelled": "优化任务已取消",
      "synthesis.saveTemplate": "保存为模板",
      "synthesis.templateName": "模板名称",
      "synthesis.templateSaved": "已保存为模板 {name}",
    }
    const text = table[key] ?? key
    return text.replace(/\{(\w+)\}/g, (_match, name) => String(params[name] ?? ""))
  },
}))

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <SynthesisPage />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  cleanup()
  window.localStorage.clear()
  optimize.mockReset()
  getJob.mockReset()
  saveTemplate.mockReset()
})

afterEach(() => {
  window.localStorage.clear()
})

describe("synthesis page", () => {
  it.each(["synthesis_infeasible", "synthesis_timeout"])("announces %s as a real error alert", async (code) => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "failed", error_code: code, error: "failure detail" })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("failure detail"))
    expect(screen.getByRole("alert").className).toContain("bg-destructive/10")
  })

  it("announces cancellation as a warning rather than neutral information", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "cancelled" })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("优化任务已取消"))
    expect(screen.getByRole("status").className).toContain("bg-warning/10")
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("cannot run with an empty sequence", () => {
    renderPage()
    const run = screen.getByTestId("synthesis-run")
    expect(run.disabled).toBe(true)
  })

  it("refuses to run a protein whose seed is not a number", async () => {
      renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.change(screen.getByLabelText("随机种子"), { target: { value: "" } })
    fireEvent.change(screen.getByLabelText("随机种子"), { target: { value: "abc" } })
    expect(screen.getByTestId("synthesis-run").disabled).toBe(true)
    expect(screen.getByText("种子必须是非负整数")).toBeTruthy()
  })

  it("sends the protein, the seed and the declared constraints", async () => {
      optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.change(screen.getByLabelText("回避的酶"), { target: { value: "BsaI EcoRI" } })
    fireEvent.change(screen.getByLabelText("同聚物上限"), { target: { value: "8" } })
    fireEvent.change(screen.getByLabelText("回避的片段"), { target: { value: "gagacc" } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    expect(optimize).toHaveBeenCalledTimes(1)
    const [payload] = optimize.mock.calls[0]
    expect(payload.input_kind).toBe("protein")
    expect(payload.sequence).toBe(PROTEIN)
    expect(payload.seed).toBe(7)
    expect(payload.genetic_code).toBe("standard")
    expect(payload.constraints.avoid_enzyme_sites).toEqual(["BsaI", "EcoRI"])
    expect(payload.constraints.max_homopolymer).toBe(8)
    expect(payload.constraints.avoid_patterns).toEqual(["GAGACC"])
  })

  it("shows the report the independent recheck produced", async () => {
      optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "completed", result: REPORT })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByTestId("synthesis-verdict")).toBeTruthy())
    expect(screen.getByText("蛋白完全一致")).toBeTruthy()
    expect(screen.getByTestId("synthesis-baseline").textContent).toBe(REPORT.baseline_dna)
    expect(screen.getByTestId("synthesis-optimized").textContent).toBe(REPORT.optimized_dna)
    // Every constraint is shown with its measured before/after count, not just
    // a green tick.
    expect(screen.getByText("优化前 2 处 / 优化后 0 处")).toBeTruthy()
  })

  it("publishes the score with what it is not", async () => {
      optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "completed", result: REPORT })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByTestId("synthesis-score")).toBeTruthy())
    // A number between 0 and 1 with no caveat reads as a CAI. The caveat is
    // part of the payload, not an optional extra.
    expect(screen.getByText(/not a CAI, not an expression probability/)).toBeTruthy()
    expect(screen.getByText(/not the CAI/)).toBeTruthy()
    expect(screen.getByTestId("synthesis-usage").textContent).toContain("0.488364")
  })

  it("does not claim success when the recheck found the protein changed", async () => {
      optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({
      status: "completed",
      result: {
        ...REPORT,
        protein_identical: false,
        protein_identity_ratio: 0.9,
        warnings: ["The optimised DNA does not translate back to the baseline protein."],
        constraints: [{ ...REPORT.constraints[0], satisfied_after: false, violations_after: 1 }],
      },
    })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByText("蛋白已改变（一致率 0.9）")).toBeTruthy())
    expect(screen.getByRole("alert").textContent).toContain("does not translate back")
  })

  it("reports a failed job instead of an empty result", async () => {
      optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({
      status: "failed",
      error_code: "synthesis_infeasible",
      error: "No sequence satisfies avoid_patterns together with the other constraints.",
    })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() =>
      expect(screen.getByText("No sequence satisfies avoid_patterns together with the other constraints."))
        .toBeTruthy(),
    )
    expect(screen.queryByTestId("synthesis-verdict")).toBeNull()
  })

  it("a CDS carries no seed, because nothing is back-translated", async () => {
      optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    renderPage()
    // The shared Select renders the app's own listbox, not a native <select>,
    // so choosing an option means opening the trigger and clicking the entry.
    fireEvent.click(screen.getByRole("combobox", { name: "输入类型" }))
    fireEvent.click(screen.getByRole("option", { name: "CDS（重写密码子）" }))
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: "ATGAAAACCGCG" } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    const [payload] = optimize.mock.calls[0]
    expect(payload.input_kind).toBe("cds")
    expect(payload.seed).toBeNull()
  })
  it("names an infeasible run instead of a bare failure", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({
      status: "failed",
      error_code: "synthesis_infeasible",
      error: "No sequence satisfies avoid_patterns together with the other constraints.",
    })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    // "These constraints cannot all hold" is an answer the user can act on;
    // "the job failed" is not, and the two must not read the same.
    await waitFor(() => expect(screen.getByText("约束无法同时满足，没有序列能同时满足这些条件")).toBeTruthy())
    expect(screen.queryByText("优化任务失败")).toBeNull()
  })

  it("says a timeout produced no sequence, rather than showing one", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({
      status: "failed",
      error_code: "synthesis_timeout",
      error: "Optimisation exceeded its 300s deadline; no sequence was produced.",
    })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByText("超过时限仍未完成，已停止；没有产生序列")).toBeTruthy())
    expect(screen.queryByTestId("synthesis-verdict")).toBeNull()
  })

  it("an unexpected failure without a code still gets a usable message", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "failed", error: "Traceback (most recent call last)" })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    // `error` is a plain string on the wire, so `error.message` is always
    // undefined here. The raw text still has to reach the user.
    await waitFor(() => expect(screen.getByText("Traceback (most recent call last)")).toBeTruthy())
  })

  it("a finished report offers to save the result, and says so once saved", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "completed", result: REPORT })
    saveTemplate.mockImplementation((_payload, options) =>
      options.onSuccess({ genome_id: "abc123", name: "opt-1" }),
    )
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByTestId("synthesis-verdict")).toBeTruthy())
    fireEvent.change(screen.getByLabelText("模板名称"), { target: { value: "opt-1" } })
    fireEvent.click(screen.getByTestId("synthesis-save-template"))

    await waitFor(() => expect(screen.getByText("已保存为模板 opt-1")).toBeTruthy())
    const [payload] = saveTemplate.mock.calls[0]
    // The job id has to travel: the server keys the entry off it, and saving
    // "the latest result" would persist whatever finished most recently.
    expect(payload).toEqual({ jobId: "job-1", name: "opt-1" })
  })

  it("will not submit an empty template name", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({ status: "completed", result: REPORT })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByTestId("synthesis-verdict")).toBeTruthy())
    // The button stays disabled, so the request is never made — the server has
    // a rule for this, but a round trip to learn it is the wrong interface.
    expect(screen.getByTestId("synthesis-save-template").disabled).toBe(true)
  })

  it("offers no save action when the run did not finish", async () => {
    optimize.mockImplementation((_payload, options) => options.onSuccess({ job_id: "job-1" }))
    getJob.mockReturnValue({
      status: "failed",
      error_code: "synthesis_infeasible",
      error: "No sequence satisfies avoid_patterns.",
    })
    renderPage()
    fireEvent.change(screen.getByLabelText("序列"), { target: { value: PROTEIN } })
    fireEvent.click(screen.getByTestId("synthesis-run"))

    await waitFor(() => expect(screen.getByText("约束无法同时满足，没有序列能同时满足这些条件")).toBeTruthy())
    // There is nothing to save, so the control is absent rather than disabled:
    // a disabled button invites the question of what would enable it.
    expect(screen.queryByTestId("synthesis-save-template")).toBeNull()
  })
})
