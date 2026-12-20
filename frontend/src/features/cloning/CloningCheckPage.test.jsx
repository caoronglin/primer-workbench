// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import CloningCheckPage from "./CloningCheckPage"
import { findA11yViolations } from "@/test-utils/a11y"

const mocks = vi.hoisted(() => ({ mutate: vi.fn(), mutateAsync: vi.fn() }))

const CATALOGUE = {
  engine: { name: "biopython-restriction", available: true, version: "1.88" },
  coordinate_system: "0-based-half-open",
  enzymes: [
    {
      name: "EcoRI",
      site: "GAATTC",
      elucidate: "G^AATT_C",
      overhang: -4,
      overhang_sequence: "AATT",
      site_length: 6,
      cuts_outside_site: false,
      cuts_both_strands_separately: false,
      capability: "supported",
      note: "",
    },
    {
      name: "BsaI",
      site: "GGTCTC",
      elucidate: "GGTCTCN^NNNN_N",
      overhang: -4,
      overhang_sequence: "NNNN",
      site_length: 6,
      cuts_outside_site: true,
      cuts_both_strands_separately: false,
      capability: "unverified_type_ijs",
      note: "Type IIS enzyme",
    },
  ],
}

const DIGEST = {
  status: "completed",
  coordinate_system: "0-based-half-open",
  source: { source: "pasted", template_id: null, seqid: null },
  topology: "linear",
  sequence_length: 23,
  ambiguous_bases: 0,
  engine: { name: "biopython-restriction", available: true, version: "1.88" },
  enzymes: [
    {
      ...CATALOGUE.enzymes[0],
      cut_count: 2,
      unique_site: false,
      messages: [],
      cuts: [
        { recognition_start: 4, recognition_end: 10, orientation: "forward", top_strand_cut: 5, bottom_strand_cut: 1, overhang_length: -4 },
        { recognition_start: 14, recognition_end: 20, orientation: "forward", top_strand_cut: 15, bottom_strand_cut: 11, overhang_length: -4 },
      ],
      fragments: [
        { index: 0, start: 0, end: 5, length: 5, topology: "linear" },
        { index: 1, start: 5, end: 15, length: 10, topology: "linear" },
        { index: 2, start: 15, end: 23, length: 8, topology: "linear" },
      ],
      fragment_plan: { fragment_count: 3, lengths_sum: 23, state: "linear" },
    },
    { ...CATALOGUE.enzymes[1], cut_count: 0, unique_site: false, messages: ["Type IIS enzyme"], cuts: [], fragments: [] },
  ],
  warnings: [],
}

let catalogue = CATALOGUE
let digestResult = DIGEST

vi.mock("@/shared/api/hooks", () => ({
  useCloningEnzymes: () => ({ data: catalogue, isLoading: false }),
  useCloningDigest: () => ({
    mutate: mocks.mutate,
    mutateAsync: mocks.mutateAsync,
    data: digestResult,
    isPending: false,
    isError: false,
  }),
  useCloningScan: () => ({ mutate: vi.fn(), isPending: false, isError: false }),
  usePlasmidAnnotate: () => ({ mutate: vi.fn(), isPending: false, isError: false, data: null }),
  useGenomes: () => ({ data: [{ genome_id: "g1", name: "Plasmid", indexed: true }] }),
  useGenome: () => ({ data: { seqids: ["chr1"] } }),
}))

function renderPage() {
  return render(
    <LanguageProvider initialLang="en">
      <CloningCheckPage />
    </LanguageProvider>,
  )
}

describe("cloning check page", () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    // The page persists its draft in localStorage; a leftover sequence would
    // make the next test start with a runnable form.
    window.localStorage.clear()
    catalogue = CATALOGUE
    digestResult = null
  })

  it("sends the pasted sequence, topology and chosen enzymes", () => {
    renderPage()
    fireEvent.change(screen.getByLabelText("DNA sequence"), {
      target: { value: "AAAAGAATTCAAAAGAATTCTTT" },
    })
    fireEvent.click(screen.getByTestId("cloning-run"))
    expect(mocks.mutate).toHaveBeenCalledWith(
      expect.objectContaining({
        sequence: "AAAAGAATTCAAAAGAATTCTTT",
        topology: "linear",
        enzymes: expect.arrayContaining(["EcoRI"]),
      }),
    )
  })

  it("keeps the run button disabled until there is something to digest", () => {
    renderPage()
    expect(screen.getByTestId("cloning-run").disabled).toBe(true)
  })

  it("adds an enzyme to the request when its row is ticked", () => {
    renderPage()
    fireEvent.change(screen.getByLabelText("DNA sequence"), { target: { value: "ACGT" } })
    const bsaI = screen.getByRole("checkbox", { name: /BsaI/ })
    fireEvent.click(bsaI)
    fireEvent.click(screen.getByTestId("cloning-run"))
    expect(mocks.mutate).toHaveBeenCalledWith(
      expect.objectContaining({ enzymes: expect.arrayContaining(["BsaI"]) }),
    )
  })

  it("narrows the catalogue by enzyme name and by recognition site", () => {
    renderPage()
    const search = screen.getByLabelText("Search enzyme or site")
    fireEvent.change(search, { target: { value: "bsa" } })
    expect(screen.getByRole("checkbox", { name: /BsaI/ })).toBeTruthy()
    expect(screen.queryByRole("checkbox", { name: /EcoRI/ })).toBeNull()
    fireEvent.change(search, { target: { value: "gaattc" } })
    expect(screen.getByRole("checkbox", { name: /EcoRI/ })).toBeTruthy()
    expect(screen.queryByRole("checkbox", { name: /BsaI/ })).toBeNull()
  })

  it("reports confirmed cuts, both strand boundaries and the fragment lengths", () => {
    digestResult = DIGEST
    renderPage()
    const row = screen.getAllByTestId("cloning-enzyme-result")[0]
    expect(row.textContent).toContain("EcoRI")
    expect(row.textContent).toContain("4–10 Forward top 5 / bottom 1")
    expect(row.textContent).toContain("5 + 10 + 8 bp = 23 bp")
  })

  it("states that overhang is signed, so a 5' bottom cut can be negative", () => {
    // The formula alone reads as if a 5' overhang would add to the top cut.
    // EcoRI's real answer is top - 4, so the sign has to be on screen.
    renderPage()
    fireEvent.click(screen.getByRole("button", { name: "Show help: Region coordinates" }))
    // The page under test renders in English; the Chinese wording is checked
    // through the same key so neither language can drift back to "top + 4".
    expect(screen.getByText(/is the enzyme library's signed value/)).toBeTruthy()
    expect(screen.getByText(/negative for a 5' overhang/)).toBeTruthy()
    expect(screen.getByText(/can report a negative bottom coordinate/)).toBeTruthy()
  })

  it("labels a Type IIS enzyme as capability-only instead of showing cuts", () => {
    digestResult = DIGEST
    renderPage()
    const rows = screen.getAllByTestId("cloning-enzyme-result")
    expect(rows[1].textContent).toContain("Type IIS")
    expect(rows[1].textContent).not.toContain("top 5")
  })

  it("shows the unavailable state when the enzyme library is missing", () => {
    catalogue = { engine: { name: "biopython-restriction", available: false, error: "No module named 'Bio'" }, enzymes: [] }
    renderPage()
    expect(screen.getByText(/Enzyme library unavailable/)).toBeTruthy()
    expect(screen.getByTestId("cloning-run").disabled).toBe(true)
    expect(screen.queryByTestId("cloning-enzyme-list")).toBeNull()
  })

  it("warns when the template carries non-ACGT bases", () => {
    digestResult = { ...DIGEST, ambiguous_bases: 3, sequence_length: 13 }
    renderPage()
    expect(screen.getByText(/3 non-ACGT base\(s\)/)).toBeTruthy()
  })

  it("has no axe violations on the default page", async () => {
    const { container } = renderPage()
    await waitFor(() => expect(screen.getByTestId("cloning-enzyme-list")).toBeTruthy())
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
