// @vitest-environment jsdom
// Regression tests for the NumberRangeInput slot-collapse defect (Wave2 #11 /
// R5-1) in the batch page's submitted design params. The contract is documented
// in frontend/src/shared/components/forms/NumberRangeInput.jsx: the value is
// slot-positional, so a cleared slot must not let its neighbours slide left.
//
// Defect pinned here: buildDesignParams still compacted empty segments, so
// clearing the product-size min of "80-400" submitted PRIMER_PRODUCT_SIZE_RANGE
// [[400, 400]] and clearing the primer-size min of "18-20-27" submitted
// PRIMER_MIN_SIZE 20 / PRIMER_OPT_SIZE 27. Both assertions fail on the pre-fix
// parser and pass on the slot-positional parser.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import { ThemeProvider } from "@/shared/hooks/useTheme"
import BatchPage from "@/features/batch/BatchPage"

const mocks = vi.hoisted(() => ({ mutateAsync: vi.fn() }))

vi.mock("@/shared/api/hooks", () => ({
  downloadExport: vi.fn(),
  usePresets: () => ({ data: { presets: [] } }),
  useGenomes: () => ({ data: [] }),
  useSubmitBatch: () => ({ mutateAsync: mocks.mutateAsync, isPending: false, isError: false, error: null }),
  useBatchJob: () => ({ data: undefined }),
}))

const DRAFT_KEY = "primer3-batch-draft-v1"

function renderPage(draft) {
  window.localStorage.setItem(DRAFT_KEY, JSON.stringify({
    inputMode: "text",
    textInput: ">seq1\nACGTACGTACGTACGTACGT",
    taskMode: "pick_pcr_primers",
    primerType: "pair",
    numReturn: 3,
    primerSize: "18-20-27",
    primerTm: "56-60-64",
    primerGc: "30-70",
    productSize: "80-400",
    ...draft,
  }))
  return render(
    <ThemeProvider>
      <LanguageProvider initialLang="en">
        <BatchPage />
      </LanguageProvider>
    </ThemeProvider>,
  )
}

async function submitAndCapture() {
  fireEvent.click(screen.getByRole("button", { name: /Start batch design/i }))
  await waitFor(() => expect(mocks.mutateAsync).toHaveBeenCalled())
  return mocks.mutateAsync.mock.calls[0][0].params
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  window.localStorage.clear()
})

describe("batch region payloads", () => {
  it("converts start-end and forwards every target and excluded region", async () => {
    mocks.mutateAsync.mockResolvedValue({ job_id: "batch-123456" })
    renderPage({ includedRegions: "100-250", targetRegion: "120-140;180-200", excludedRegions: "150-160;210-220" })
    const params = await submitAndCapture()
    expect(params.included_region).toEqual([100, 150])
    expect(params.target_region).toEqual([[120, 20], [180, 20]])
    expect(params.excluded_regions).toEqual([[150, 10], [210, 10]])
  })

  it.each(["100-250;300-400", "100-250;bad"])("blocks ambiguous included constraints: %s", async (includedRegions) => {
    renderPage({ includedRegions })
    fireEvent.click(screen.getByRole("button", { name: /Start batch design/i }))
    await waitFor(() => expect(screen.getByText(/one included interval|Invalid interval/i)).toBeTruthy())
    expect(mocks.mutateAsync).not.toHaveBeenCalled()
  })
})

describe("W2 #11 batch range params keep their slot positions", () => {
  it("clearing product-size min submits [80, 400], not [400, 400]", async () => {
    mocks.mutateAsync.mockResolvedValue({ job_id: "batch-123456" })
    renderPage({})
    const group = await screen.findByRole("group", { name: /Product size range/i })
    expect([...group.querySelectorAll("input")].map((input) => input.value)).toEqual(["80", "400"])

    fireEvent.change(group.querySelectorAll("input")[0], { target: { value: "" } })

    const params = await submitAndCapture()
    console.log("F13 batch product size range:", JSON.stringify(params.global_args.PRIMER_PRODUCT_SIZE_RANGE))
    expect(params.global_args.PRIMER_PRODUCT_SIZE_RANGE).toEqual([[80, 400]])
  })

  it("clearing primer-size min submits 18/20/27, not 20/27/27", async () => {
    mocks.mutateAsync.mockResolvedValue({ job_id: "batch-123456" })
    renderPage({})
    const group = await screen.findByRole("group", { name: /Primer length/i })

    fireEvent.change(group.querySelectorAll("input")[0], { target: { value: "" } })

    const params = await submitAndCapture()
    console.log(
      "F13 batch primer size:",
      params.global_args.PRIMER_MIN_SIZE,
      params.global_args.PRIMER_OPT_SIZE,
      params.global_args.PRIMER_MAX_SIZE,
    )
    expect({
      min: params.global_args.PRIMER_MIN_SIZE,
      opt: params.global_args.PRIMER_OPT_SIZE,
      max: params.global_args.PRIMER_MAX_SIZE,
    }).toEqual({ min: 18, opt: 20, max: 27 })
  })

  it("clearing primer-gc min submits 30/70, not 70/70", async () => {
    mocks.mutateAsync.mockResolvedValue({ job_id: "batch-123456" })
    renderPage({})
    const group = await screen.findByRole("group", { name: /GC content/i })

    fireEvent.change(group.querySelectorAll("input")[0], { target: { value: "" } })

    const params = await submitAndCapture()
    console.log("F13 batch primer gc:", params.global_args.PRIMER_MIN_GC, params.global_args.PRIMER_MAX_GC)
    expect({ min: params.global_args.PRIMER_MIN_GC, max: params.global_args.PRIMER_MAX_GC })
      .toEqual({ min: 30, max: 70 })
  })
})
