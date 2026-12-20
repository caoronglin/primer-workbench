// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

// Mutation mock + a mutable pending state so a single mock module can serve
// both the empty/save journey and the pair-mode loading regression.
const { saveTemplateMock, localState, bowtieState } = vi.hoisted(() => ({
  saveTemplateMock: vi.fn(),
  localState: { pairPending: false, singlePending: false },
  bowtieState: { available: false, mutateAsync: vi.fn() },
}))

vi.mock("@/shared/api/hooks", () => ({
  useLocalSpecificity: () => ({ mutateAsync: vi.fn(), isPending: localState.singlePending, data: null }),
  useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: localState.pairPending, data: null }),
  useBlastAvailability: () => ({ data: { available: false }, isLoading: false }),
  useBlastSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useBowtieAvailability: () => ({ data: { available: bowtieState.available }, isLoading: false }),
  useBowtieSpecificity: () => ({ mutateAsync: bowtieState.mutateAsync, isPending: false }),
  useGenomes: () => ({ data: [] }),
  useJob: () => ({ data: null }),
  useSaveTemplate: () => ({ mutateAsync: saveTemplateMock, isPending: false }),
}))

import SpecificityPage from "./SpecificityPage"

function renderPage(props) {
  return render(
    <LanguageProvider initialLang="en">
      <SpecificityPage {...props} />
    </LanguageProvider>,
  )
}

const templateBox = () => screen.getByPlaceholderText(/Paste template DNA sequence/i)

describe("SpecificityPage save as template", () => {
  beforeEach(() => {
    saveTemplateMock.mockReset()
    saveTemplateMock.mockResolvedValue({ genome_id: "g1" })
    localState.pairPending = false
    localState.singlePending = false
    bowtieState.available = false
    bowtieState.mutateAsync.mockReset()
    sessionStorage.clear()
  })
  afterEach(() => cleanup())

  it("saves the cleaned local template under the prompted name", async () => {
    renderPage()
    fireEvent.change(templateBox(), { target: { value: "atgc-xyz" } })
    fireEvent.click(screen.getByRole("button", { name: /Save as template/i }))

    const dialog = document.querySelector("dialog[open]")
    expect(dialog).toBeTruthy()
    const nameInput = within(dialog).getByPlaceholderText("Template YYYYMMDD-HHmm")
    expect(nameInput.value).toMatch(/^Template \d{8}-\d{4}$/)

    fireEvent.change(nameInput, { target: { value: "My template" } })
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }))

    await waitFor(() => expect(saveTemplateMock).toHaveBeenCalledTimes(1))
    expect(saveTemplateMock).toHaveBeenCalledWith({ name: "My template", sequence: "ATGC" })
    await screen.findByText("Template saved.")
  })

  it("rejects an empty name without calling the mutation", async () => {
    renderPage()
    fireEvent.change(templateBox(), { target: { value: "ATGC" } })
    fireEvent.click(screen.getByRole("button", { name: /Save as template/i }))

    const dialog = document.querySelector("dialog[open]")
    const nameInput = within(dialog).getByPlaceholderText("Template YYYYMMDD-HHmm")
    fireEvent.change(nameInput, { target: { value: "   " } })
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }))

    await screen.findByText("Enter a template name.")
    expect(saveTemplateMock).not.toHaveBeenCalled()
  })

  it("rejects an empty sequence before opening the prompt", async () => {
    renderPage()
    fireEvent.click(screen.getByRole("button", { name: /Save as template/i }))

    expect(document.querySelector("dialog[open]")).toBeNull()
    expect(saveTemplateMock).not.toHaveBeenCalled()
    await screen.findByText(/Please enter or prepare a DNA sequence first/i)
  })

  it("prefills the local template from initialSequence until the user edits it", async () => {
    const { rerender } = renderPage({ initialSequence: "AACCGG" })
    expect(templateBox().value).toBe("AACCGG")

    fireEvent.change(templateBox(), { target: { value: "TTTT" } })
    rerender(
      <LanguageProvider initialLang="en">
        <SpecificityPage initialSequence="GGGG" />
      </LanguageProvider>,
    )
    expect(templateBox().value).toBe("TTTT")
  })
})

describe("SpecificityPage pair-mode loading", () => {
  beforeEach(() => {
    saveTemplateMock.mockReset()
    localState.pairPending = true
    localState.singlePending = false
    bowtieState.available = false
    bowtieState.mutateAsync.mockReset()
    sessionStorage.clear()
  })
  afterEach(() => cleanup())

  it("uses localPending so pair mode shows its own loading state", () => {
    const { container } = renderPage()

    // Single mode is idle even though the pair mutation is pending.
    expect(screen.getByRole("button", { name: /Run Check/i }).disabled).toBe(false)

    fireEvent.click(container.querySelector('button[data-select-value="single"]'))
    fireEvent.click(screen.getByRole("option", { name: "Primer pair / amplicon" }))

    // Old code keyed off specMutation.isPending and left this enabled.
    expect(screen.getByRole("button", { name: /Checking/i }).disabled).toBe(true)
  })
})

describe("SpecificityPage Bowtie handoff", () => {
  beforeEach(() => {
    saveTemplateMock.mockReset()
    localState.pairPending = false
    localState.singlePending = false
    bowtieState.mutateAsync.mockReset()
    bowtieState.mutateAsync.mockResolvedValue({ job_id: "bowtie-job" })
    bowtieState.available = true
    sessionStorage.clear()
  })
  afterEach(() => cleanup())

  it("prefills and auto-runs a complete Bowtie handoff exactly once", async () => {
    sessionStorage.setItem("primer3-bowtie-analysis", JSON.stringify({
      left: "ACGTACGTACGT",
      right: "TGCATGCATGCA",
      genome_id: "g1",
      coordinate_seqid: "chr1",
      coordinate_position: 500,
    }))
    renderPage()

    await waitFor(() => expect(bowtieState.mutateAsync).toHaveBeenCalledTimes(1))
    expect(bowtieState.mutateAsync).toHaveBeenCalledWith(expect.objectContaining({
      genome_id: "g1",
      seqid: "chr1",
      position: 500,
    }))
    // The handoff key is consumed so a remount cannot replay it.
    expect(sessionStorage.getItem("primer3-bowtie-analysis")).toBeNull()
    expect(screen.getByDisplayValue("ACGTACGTACGT")).toBeTruthy()
    expect(screen.getByDisplayValue("TGCATGCATGCA")).toBeTruthy()
  })

  it("only prefills an incomplete handoff instead of fabricating a run", async () => {
    sessionStorage.setItem("primer3-bowtie-analysis", JSON.stringify({
      left: "ACGTACGTACGT",
      right: "TGCATGCATGCA",
      genome_id: "g1",
      coordinate_seqid: "",
      coordinate_position: null,
    }))
    renderPage()

    expect(await screen.findByDisplayValue("ACGTACGTACGT")).toBeTruthy()
    expect(bowtieState.mutateAsync).not.toHaveBeenCalled()
  })

  it("shows Bowtie as unavailable without pretending it ran", async () => {
    bowtieState.available = false
    sessionStorage.setItem("primer3-bowtie-analysis", JSON.stringify({
      left: "ACGTACGTACGT",
      right: "TGCATGCATGCA",
      genome_id: "g1",
      coordinate_seqid: "chr1",
      coordinate_position: 500,
    }))
    renderPage()

    expect(await screen.findByDisplayValue("ACGTACGTACGT")).toBeTruthy()
    expect(screen.getAllByText("Bowtie 1 is unavailable").length).toBeGreaterThan(0)
    expect(bowtieState.mutateAsync).not.toHaveBeenCalled()
  })
})
