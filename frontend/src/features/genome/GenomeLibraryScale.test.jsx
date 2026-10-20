// @vitest-environment jsdom
// The parent plan (line 264) asks for DOM and operation counts at 10 / 1,000 /
// 10,000 rows, not just server timings. The server half is measured in
// tests/benchmark/test_p1_library_scale.py; this file covers what the browser
// actually builds, because a 50-row cap is only a claim until the DOM is
// counted.
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import GenomeLibraryPanel from "./GenomeLibraryPanel"

const SIZES = [10, 1_000, 10_000]

vi.mock("@/shared/lib/i18n", () => ({
  useT: () => (key) => key,
  useI18n: () => ({ language: "en" }),
}))

function buildLibrary(size) {
  return Array.from({ length: size }, (_unused, index) => ({
    genome_id: `${index.toString(16).padStart(64, "0")}`,
    resource_id: `assembly-${index}.fa`,
    name: `Assembly ${String(index).padStart(5, "0")}`,
    is_reference: index % 4 === 0,
  }))
}

function renderPanel(genomes) {
  return render(
    <GenomeLibraryPanel
      genomes={genomes}
      selectedGenomeId={null}
      onSelect={() => {}}
      isPending={false}
      error={null}
      onRetry={() => {}}
    />,
  )
}

// Each row's primary control is the only button carrying aria-pressed, so this
// counts rendered rows without adding a test-only attribute to the component.
function countRows(container) {
  return container.querySelectorAll("button[aria-pressed]").length
}

afterEach(cleanup)

describe("library scale", () => {
  it.each(SIZES)("renders at most one page of %i rows", (size) => {
    const { container } = renderPanel(buildLibrary(size))
    const rows = countRows(container)
    expect(rows).toBe(Math.min(size, 50))
    // The cap is the point: a 10,000-row library must not put 10,000 rows in
    // the document, and the assertion fails loudly if the cap is ever raised
    // without a measurement behind it.
    expect(rows).toBeLessThanOrEqual(50)
  })

  it.each(SIZES)("keeps every row of %i reachable through paging", (size) => {
    const genomes = buildLibrary(size)
    const { container } = renderPanel(genomes)
    const expectedPages = Math.ceil(size / 50)
    // One page means no pager is rendered at all, which is itself part of the
    // contract: a 10-row library must not show dead navigation.
    const next = screen.queryByRole("button", { name: "genome.libraryNext" })
    if (expectedPages === 1) {
      expect(next).toBeNull()
      expect(countRows(container)).toBe(size)
      return
    }
    expect(next).toBeTruthy()
    let pages = 1
    for (let guard = 0; guard < expectedPages + 2; guard += 1) {
      if (next.disabled) break
      fireEvent.click(next)
      pages += 1
      expect(countRows(container)).toBeLessThanOrEqual(50)
    }
    expect(pages).toBe(expectedPages)
    // The last page holds the remainder, and the pager is disabled there
    // rather than letting the user walk past the end.
    expect(next.disabled).toBe(true)
    // Walking 200 pages of a 10,000-row library costs ~3.9 s on an idle
    // machine, which is already 78% of Vitest's 5 s default timeout; under the
    // parallel full-suite load it crossed that line and failed as a timeout.
    // The assertions above are unchanged, only the budget for this expensive
    // case is declared.
  }, 30_000)

  it("filters without a refetch and without losing the page cap", () => {
    const genomes = buildLibrary(1_000)
    const onSelect = vi.fn()
    const { container } = render(
      <GenomeLibraryPanel
        genomes={genomes}
        selectedGenomeId={null}
        onSelect={onSelect}
        isPending={false}
        error={null}
        onRetry={() => {}}
      />,
    )
    // Search is a substring match, so the needle has to be the padded form to
    // be unambiguous: "Assembly 00042" cannot also match Assembly 420.
    fireEvent.change(screen.getByLabelText("genome.librarySearch"), { target: { value: "Assembly 00042" } })
    expect(countRows(container)).toBe(1)
    fireEvent.click(screen.getByRole("button", { name: /Assembly 00042/ }))
    expect(onSelect).toHaveBeenCalledTimes(1)
  })

  it("a search that matches nothing says so instead of rendering an empty shell", () => {
    const { container } = renderPanel(buildLibrary(1_000))
    fireEvent.change(screen.getByLabelText("genome.librarySearch"), { target: { value: "no-such-assembly" } })
    expect(countRows(container)).toBe(0)
    expect(screen.getByText("genome.libraryNoMatches")).toBeTruthy()
  })
})
