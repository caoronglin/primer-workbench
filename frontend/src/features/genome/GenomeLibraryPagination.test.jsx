// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"

import GenomeLibraryPanel from "./GenomeLibraryPanel"

vi.mock("@/shared/lib/i18n", () => ({
  useT: () => (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key),
  useI18n: () => ({ language: "en" }),
}))

function genome(index) {
  return { genome_id: `id-${index}`, name: `Genome ${index}`, sequence_count: 1 }
}

function renderPanel(overrides = {}) {
  const props = {
    genomes: Array.from({ length: 50 }, (_unused, index) => genome(index)),
    selectedGenomeId: null,
    onSelect: () => {},
    isPending: false,
    error: null,
    onRetry: () => {},
    serverPaged: true,
    total: 123,
    page: 0,
    pageSize: 50,
    search: "",
    source: "all",
    onSearchChange: vi.fn(),
    onSourceChange: vi.fn(),
    onPageChange: vi.fn(),
    ...overrides,
  }
  return { ...render(<GenomeLibraryPanel {...props} />), props }
}

afterEach(cleanup)

describe("server-paged genome library", () => {
  it("renders only the rows of the current page and reports the server total", () => {
    renderPanel()
    expect(document.querySelectorAll("button[aria-pressed]").length).toBe(50)
    expect(screen.getByText(/genome.libraryPage/).textContent).toContain('"page":1,"pages":3')
    expect(screen.getByRole("status").textContent).toContain('"total":123')
  })

  it("navigates pages through the callback instead of slicing locally", () => {
    const { props } = renderPanel({ page: 1 })
    fireEvent.click(screen.getByRole("button", { name: "genome.libraryNext" }))
    expect(props.onPageChange).toHaveBeenCalledWith(2)
    fireEvent.click(screen.getByRole("button", { name: "genome.libraryPrevious" }))
    expect(props.onPageChange).toHaveBeenCalledWith(0)
  })

  it("sends search and source changes to the server (debounce lives in the workspace)", () => {
    const { props } = renderPanel()
    fireEvent.change(screen.getByRole("textbox", { name: "genome.librarySearch" }), { target: { value: "maize" } })
    expect(props.onSearchChange).toHaveBeenCalledWith("maize")
    fireEvent.change(screen.getByRole("combobox", { name: "genome.librarySource" }), { target: { value: "reference" } })
    expect(props.onSourceChange).toHaveBeenCalledWith("reference")
  })

  it("shows no-matches for an active filter and empty-library otherwise", () => {
    const { unmount } = renderPanel({ genomes: [], total: 0, search: "zzz" })
    expect(screen.getByText("genome.libraryNoMatches")).toBeTruthy()
    unmount()
    renderPanel({ genomes: [], total: 0, search: "", source: "all" })
    expect(screen.getByText("genome.libraryEmpty")).toBeTruthy()
  })

  it("keeps the legacy client-side mode when serverPaged is false", () => {
    renderPanel({
      serverPaged: false, total: null, page: 0,
      genomes: Array.from({ length: 60 }, (_unused, index) => genome(index)),
      search: "", source: "all",
    })
    // 60 rows client-side / 50 per page: still one rendered page of 50.
    expect(document.querySelectorAll("button[aria-pressed]").length).toBe(50)
  })
})
