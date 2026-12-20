// @vitest-environment jsdom
// Regression tests for the NumberRangeInput slot-collapse defect (Wave2 #11 /
// R5-1) as it survived in the methylation design page. The contract is
// documented in frontend/src/shared/components/forms/NumberRangeInput.jsx: the
// value is slot-positional, a cleared slot stays in place as an empty segment
// ("-20-27" = min unset, opt 20, max 27), and each empty slot falls back to its
// own field default — never to the neighbouring slot.
//
// Defect pinned here: this page still compacted empty segments, so clearing
// `min` of "18-20-27" submitted primer_size 20/27/27 (opt slid into min). The
// assertions below fail on the pre-fix parser and pass on the slot-positional
// parser.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import MethylationDesignPage from "./MethylationDesignPage"

const mocks = vi.hoisted(() => ({ mutateAsync: vi.fn() }))

vi.mock("@/shared/api/hooks", () => ({
  useMethylationDesign: () => ({ mutateAsync: mocks.mutateAsync, isPending: false }),
  useGenomes: () => ({ data: [{ genome_id: "g1", name: "Demo genome", indexed: true }] }),
  useGenome: () => ({ data: { seqids: ["chr1"] } }),
  useGenomeRegion: () => ({ mutateAsync: vi.fn(), isPending: false }),
}))

const DRAFT_KEY = "primer3-methylation-draft-v1"
const SEQUENCE = "ACGTTGCACGATCGATCGATCGATCGATCGATCGATCGATCG"

function renderPage(draft) {
  window.localStorage.setItem(DRAFT_KEY, JSON.stringify({ sequence: SEQUENCE, ...draft }))
  return render(
    <LanguageProvider initialLang="en">
      <MethylationDesignPage />
    </LanguageProvider>,
  )
}

async function submitAndCapture() {
  fireEvent.click(screen.getByRole("button", { name: /Run methylation primer design/i }))
  await waitFor(() => expect(mocks.mutateAsync).toHaveBeenCalled())
  return mocks.mutateAsync.mock.calls[0][0]
}

function inputValues(group) {
  return [...group.querySelectorAll("input")].map((input) => input.value)
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  window.localStorage.clear()
})

describe("W2 #11 methylation range slots keep their position", () => {
  it("clearing primer-size min submits 18/20/27, not the old opt as min", async () => {
    mocks.mutateAsync.mockResolvedValue({ status: "ok" })
    renderPage({ primerSize: "18-20-27" })
    const group = await screen.findByRole("group", { name: /Primer length/i })
    expect(inputValues(group)).toEqual(["18", "20", "27"])

    fireEvent.change(group.querySelectorAll("input")[0], { target: { value: "" } })
    expect(inputValues(group)).toEqual(["", "20", "27"])

    const payload = await submitAndCapture()
    console.log(
      "F13 methylation primer_size:",
      payload.primer_size_min,
      payload.primer_size_opt,
      payload.primer_size_max,
    )
    expect({
      min: payload.primer_size_min,
      opt: payload.primer_size_opt,
      max: payload.primer_size_max,
    }).toEqual({ min: 18, opt: 20, max: 27 })
  })

  it("clearing primer-tm opt keeps tm max in the max slot (56/60/64)", async () => {
    mocks.mutateAsync.mockResolvedValue({ status: "ok" })
    renderPage({ primerTm: "56-60-64" })
    const group = await screen.findByRole("group", { name: /Primer Tm/i })

    fireEvent.change(group.querySelectorAll("input")[1], { target: { value: "" } })
    expect(inputValues(group)).toEqual(["56", "", "64"])

    const payload = await submitAndCapture()
    console.log(
      "F13 methylation primer_tm:",
      payload.primer_tm_min,
      payload.primer_tm_opt,
      payload.primer_tm_max,
    )
    expect({
      min: payload.primer_tm_min,
      opt: payload.primer_tm_opt,
      max: payload.primer_tm_max,
    }).toEqual({ min: 56, opt: 60, max: 64 })
  })

  it("clearing product-size min keeps the pair in place ([80, 400])", async () => {
    mocks.mutateAsync.mockResolvedValue({ status: "ok" })
    renderPage({ productSize: "80-400" })
    const group = await screen.findByRole("group", { name: /Product size range/i })
    expect(inputValues(group)).toEqual(["80", "400"])

    fireEvent.change(group.querySelectorAll("input")[0], { target: { value: "" } })
    expect(inputValues(group)).toEqual(["", "400"])

    const payload = await submitAndCapture()
    console.log("F13 methylation product_size_range:", JSON.stringify(payload.product_size_range))
    expect(payload.product_size_range).toEqual([80, 400])
  })

  it("clearing primer-gc max falls back to the gc default, not the gc min", async () => {
    mocks.mutateAsync.mockResolvedValue({ status: "ok" })
    renderPage({ primerGc: "30-70" })
    const group = await screen.findByRole("group", { name: /GC content/i })

    fireEvent.change(group.querySelectorAll("input")[1], { target: { value: "" } })
    expect(inputValues(group)).toEqual(["30", ""])

    const payload = await submitAndCapture()
    console.log("F13 methylation primer_gc:", payload.primer_gc_min, payload.primer_gc_max)
    expect({ min: payload.primer_gc_min, max: payload.primer_gc_max }).toEqual({ min: 30, max: 70 })
  })
})
