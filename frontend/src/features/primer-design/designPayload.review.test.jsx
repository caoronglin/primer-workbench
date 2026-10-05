// @vitest-environment jsdom
// Regression tests for defects confirmed by the 2026-09-26 review (see
// docs/optimization/code-review-ablation-2026-09-26.md,
// docs/optimization/wave2-full-repo-review-2026-09-26.md).
// Covered findings: R5-1 / W2 #11 (range slots collapse) and R5-5 / W2 #15
// (Thermo dntp_conc 0.6).
//
// Handed off — the removed blocks are owned by other fix lines:
//   R5-3 batch job status badge  -> BatchPage.review.test.jsx
//   R5-4 client CSV escaping     -> ResultsPanel.review.test.jsx
// Their defect-asserting `it(...)` blocks lived here and were deleted so they
// cannot contradict (or fail against) those fixes.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import NumberRangeInput from "@/shared/components/forms/NumberRangeInput"

const hk = vi.hoisted(() => ({
  designMutate: vi.fn(),
  thermoMutate: vi.fn(),
  exportMutate: vi.fn(),
  uploadMutate: vi.fn(),
  job: { value: null },
}))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null })
  return {
    ...actual,
    // ---- PrimerDesignPage ----
    useDesignPrimers: () => ({ mutateAsync: hk.designMutate, isPending: false }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomes: () => query([
      { genome_id: "g1", name: "Demo genome", indexed: true, seqids: ["chr1"] },
      { genome_id: "g2", name: "New uploaded genome", indexed: true, seqids: ["chr1"] },
    ]),
    useGenome: (genomeId) => query(genomeId === "g2"
      ? { genome_id: "g2", name: "New uploaded genome", indexed: true, seqids: ["chr1"], has_repeat: false }
      : { genome_id: "g1", name: "Demo genome", indexed: true, seqids: ["chr1"], has_repeat: false }),
    useGenomeRegion: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomeRegionWindow: () => query(null),
    useGenomeFeatures: () => query({ items: [], has_more: false }),
    useGenomeFeatureTypes: () => query({ types: [], total: 0, available: true }),
    useUploadGenome: () => ({ mutateAsync: hk.uploadMutate, isPending: false }),
    useUploadGenomeSupportingFiles: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useDeleteGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useJob: () => query(hk.job.value),
    useSaveTemplate: () => ({ mutateAsync: vi.fn(), isPending: false }),
    // ---- ThermoPage ----
    useThermoCheck: () => ({ mutateAsync: hk.thermoMutate, isPending: false }),
    useAnalysisExport: () => ({ mutateAsync: hk.exportMutate, isPending: false }),
  }
})

vi.mock("@/features/jobs/useJobHistory", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useCancelJob: () => ({ mutate: vi.fn(), isPending: false }) }
})

// Keep the design page's context panel deterministic; ResultsPanel renders from
// the result prop only.
vi.mock("./GenomeContextPanel", async (importOriginal) => {
  const actual = await importOriginal()
  const React = await import("react")
  return { ...actual, default: () => React.createElement("div", { "data-testid": "ctx" }) }
})

const { default: PrimerDesignPage } = await import("./PrimerDesignPage")
const { default: ThermoPage } = await import("@/features/thermo/ThermoPage")

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  hk.job.value = null
  window.localStorage.clear()
})

const WINDOW = "ACGT".repeat(250)

/* --------------------------------------- R5-1 / W2 #11: range slot semantics */
describe("V7 R5-1 NumberRangeInput keeps slot positions", () => {
  const wrap = (ui) => render(<LanguageProvider initialLang="en">{ui}</LanguageProvider>)

  it("pair: clearing min only empties min; max stays in its slot ('-27')", () => {
    const onChange = vi.fn()
    const { container } = wrap(<NumberRangeInput pair value="18-27" onChange={onChange} min={10} max={50} />)
    const inputs = [...container.querySelectorAll("input")]
    expect(inputs.map((i) => i.value)).toEqual(["18", "27"])
    fireEvent.change(inputs[0], { target: { value: "" } })
    const emitted = onChange.mock.calls[0][0]
    console.log("V7 pair emit:", JSON.stringify(emitted))
    expect(emitted).toBe("-27")

    // Re-render with what the parent would now store: the max slot must not
    // slide left into min.
    const { container: c2 } = wrap(<NumberRangeInput pair value={emitted} onChange={() => {}} min={10} max={50} />)
    const after = [...c2.querySelectorAll("input")].map((i) => i.value)
    console.log("V7 pair re-read:", JSON.stringify(after))
    expect(after).toEqual(["", "27"])
  })

  it("pair: clearing max only empties max ('18-')", () => {
    const onChange = vi.fn()
    const { container } = wrap(<NumberRangeInput pair value="18-27" onChange={onChange} min={10} max={50} />)
    fireEvent.change([...container.querySelectorAll("input")][1], { target: { value: "" } })
    expect(onChange.mock.calls[0][0]).toBe("18-")
  })

  it("triple: clearing min emits '-20-27' and opt/max keep their slots", () => {
    const onChange = vi.fn()
    const { container } = wrap(<NumberRangeInput value="18-20-27" onChange={onChange} min={10} max={50} />)
    fireEvent.change(container.querySelectorAll("input")[0], { target: { value: "" } })
    const emitted = onChange.mock.calls[0][0]
    console.log("V7 triple emit:", JSON.stringify(emitted))
    expect(emitted).toBe("-20-27")
    const { container: c2 } = wrap(<NumberRangeInput value={emitted} onChange={() => {}} min={10} max={50} />)
    const after = [...c2.querySelectorAll("input")].map((i) => i.value)
    console.log("V7 triple re-read (min/opt/max):", JSON.stringify(after))
    expect(after).toEqual(["", "20", "27"])
  })

  it("triple: clearing opt emits '18--27' (max must not become opt)", () => {
    const onChange = vi.fn()
    const { container } = wrap(<NumberRangeInput value="18-20-27" onChange={onChange} min={10} max={50} />)
    fireEvent.change(container.querySelectorAll("input")[1], { target: { value: "" } })
    const emitted = onChange.mock.calls[0][0]
    expect(emitted).toBe("18--27")
    const { container: c2 } = wrap(<NumberRangeInput value={emitted} onChange={() => {}} min={10} max={50} />)
    expect([...c2.querySelectorAll("input")].map((i) => i.value)).toEqual(["18", "", "27"])
  })

  it("end-to-end: the real design payload defaults only the cleared slot", async () => {
    window.localStorage.setItem("primer3-design-draft-v1", JSON.stringify({
      sequence: WINDOW,
      primer_size: "18-20-27",
      included_regions: "0,1000",
      target_regions: "500,1",
    }))
    hk.designMutate.mockResolvedValue({ status: "ok", pairs: [], metrics: {}, pair_count: 0 })
    render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    const group = await screen.findByRole("group", { name: /Primer length/i })
    expect([...group.querySelectorAll("input")].map((b) => b.value)).toEqual(["18", "20", "27"])
    fireEvent.change(group.querySelectorAll("input")[0], { target: { value: "" } })
    expect([...group.querySelectorAll("input")].map((b) => b.value)).toEqual(["", "20", "27"])

    fireEvent.click(screen.getByRole("button", { name: /Design Primers/i }))
    await waitFor(() => expect(hk.designMutate).toHaveBeenCalled())
    const payload = hk.designMutate.mock.calls[0][0]
    console.log("V7 design size payload:", payload.primer_size_min, payload.primer_size_opt, payload.primer_size_max)
    // Only the cleared min falls back to its own default; opt/max keep the
    // values the user still has on screen (never 20/27/27).
    expect({ min: payload.primer_size_min, opt: payload.primer_size_opt, max: payload.primer_size_max })
      .toEqual({ min: 18, opt: 20, max: 27 })
  })
})

/* ------------------------------- R5-5 / W2 #15: Thermo dntp_conc default */
describe("H1 async complete updates the selected reference genome", () => {
  it("selects the genome id from the completed finalize job result", async () => {
    window.localStorage.setItem("primer3-design-draft-v1", JSON.stringify({ sequence: WINDOW, genome_id: "g1" }))
    hk.uploadMutate.mockResolvedValue({
      job_id: "finalize-job-1",
      upload_id: "upload-1",
      phase: "finalizing",
      index_job: { job_id: "finalize-job-1", status: "queued" },
    })
    hk.job.value = null
    const view = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    const fileInput = screen.getByLabelText("Upload FASTA")
    expect(fileInput).toBeTruthy()
    fireEvent.change(fileInput, { target: { files: [new File(["ACGT".repeat(100)], "new-reference.fa")] } })
    await waitFor(() => expect(hk.uploadMutate).toHaveBeenCalled())
    await waitFor(() => expect(screen.getByRole("combobox", { name: /reference template/i }).textContent).toContain("Demo genome"))

    hk.job.value = {
      job_id: "finalize-job-1",
      status: "completed",
      error: null,
      progress: { percent: 100, stage: "indexing" },
      result: { genome_id: "g2", index: { indexed: true } },
    }
    view.rerender(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)

    await waitFor(() => expect(screen.getByRole("combobox", { name: /reference template/i }).textContent).toContain("New uploaded genome"))
    expect(screen.getByRole("combobox", { name: /reference template/i }).textContent).toContain("New uploaded genome")
  })
})

describe("V7 R5-5 Thermo dntp_conc follows the engine default", () => {
  it("omits dntp_conc from the payload so the backend contract decides", async () => {
    hk.thermoMutate.mockResolvedValue({ tm: 60 })
    render(<LanguageProvider initialLang="en"><ThermoPage /></LanguageProvider>)
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "ACGTACGTACGT" } })
    fireEvent.click(screen.getByRole("button", { name: /Run check/ }))
    await waitFor(() => expect(hk.thermoMutate).toHaveBeenCalled())
    const payload = hk.thermoMutate.mock.calls[0][0]
    console.log("V7 thermo payload chem:", payload.dntp_conc, payload.mv_conc, payload.dv_conc)
    expect(payload).not.toHaveProperty("dntp_conc")
    // The other chemistry values are still explicit.
    expect(payload.mv_conc).toBe(50)
    expect(payload.dv_conc).toBe(1.5)
  })

  it("renders the advanced-form dntp input empty (= engine default)", () => {
    render(<LanguageProvider initialLang="en"><ThermoPage /></LanguageProvider>)
    const dntp = document.querySelector("#thermo-dntp-conc")
    console.log("V7 rendered dntp input value:", JSON.stringify(dntp?.value))
    expect(dntp?.value).toBe("")
  })

  it("still submits an explicit dntp_conc when the user opts into legacy conditions", async () => {
    hk.thermoMutate.mockResolvedValue({ tm: 60 })
    render(<LanguageProvider initialLang="en"><ThermoPage /></LanguageProvider>)
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "ACGTACGTACGT" } })
    fireEvent.change(document.querySelector("#thermo-dntp-conc"), { target: { value: "0.6" } })
    fireEvent.click(screen.getByRole("button", { name: /Run check/ }))
    await waitFor(() => expect(hk.thermoMutate).toHaveBeenCalled())
    expect(hk.thermoMutate.mock.calls[0][0].dntp_conc).toBe(0.6)
  })
})
