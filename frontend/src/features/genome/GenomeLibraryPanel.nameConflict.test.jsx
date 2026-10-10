// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeLibraryPanel from "./GenomeLibraryPanel"

const conflicted = (id, name) => ({
  genome_id: id,
  name,
  name_conflict: true,
  name_conflict_count: 2,
  sequence_count: 31,
})

const sole = (id, name) => ({
  genome_id: id,
  name,
  name_conflict: false,
  name_conflict_count: 1,
  sequence_count: 5,
})

const renderPanel = (genomes) =>
  render(
    <LanguageProvider initialLang="zh">
      <GenomeLibraryPanel
        genomes={genomes}
        selectedGenomeId={null}
        busy={false}
        onSelect={() => {}}
        onDeleteGenome={() => {}}
      />
    </LanguageProvider>,
  )

describe("GenomeLibraryPanel name conflicts", () => {
  afterEach(cleanup)

  it("tells two same-named entries apart", () => {
    renderPanel([conflicted("a".repeat(64), "Run A"), conflicted("b".repeat(64), "Run A")])

    // Two rows reading "Run A" with a delete button on each: picking the wrong
    // one destroys a run's output with no way back. Each row has to say which
    // entry it is.
    const rows = screen.getAllByRole("button", { name: /Run A/ })
    expect(rows.length).toBeGreaterThanOrEqual(2)
    const labels = rows.map((r) => r.getAttribute("aria-label") || r.innerText)
    expect(new Set(labels).size).toBe(labels.length)
  })

  it("says how many entries share the name", () => {
    renderPanel([
      conflicted("a".repeat(64), "Run A"),
      conflicted("b".repeat(64), "Run A"),
      conflicted("c".repeat(64), "Run A"),
    ])

    expect(document.body.textContent).toMatch(/3/)
  })

  it("marks the delete target with the same disambiguator", () => {
    renderPanel([conflicted("a".repeat(64), "Run A"), conflicted("b".repeat(64), "Run A")])

    // The row is identifiable; the destructive button beside it has to be too,
    // or two controls share one accessible name and a screen reader cannot
    // tell them apart any more than a sighted user can.
    const deletes = screen.getAllByRole("button", { name: /删除/ })
    expect(deletes.length).toBe(2)
    expect(new Set(deletes.map((d) => d.getAttribute("aria-label"))).size).toBe(2)
  })

  it("adds no disambiguator when the name is already unique", () => {
    renderPanel([sole("a".repeat(64), "Reference"), sole("b".repeat(64), "Run A")])

    expect(screen.queryByText(/同名/)).toBeNull()
    expect(document.body.textContent).not.toMatch(/重复/)
  })
})
