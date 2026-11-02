// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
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

const renderPanel = (genomes, extra = {}) =>
  render(
    <LanguageProvider initialLang="zh">
      <GenomeLibraryPanel
        genomes={genomes}
        selectedGenomeId={null}
        busy={false}
        onSelect={() => {}}
        onDeleteGenome={() => {}}
        {...extra}
      />
    </LanguageProvider>,
  )

/**
 * Open the deletion confirmation for the nth delete button and read back the
 * one sentence the user is asked to agree to. Cancelling afterwards keeps the
 * two same-named entries independently reachable.
 */
function confirmationText(index) {
  fireEvent.click(screen.getAllByRole("button", { name: /删除/ })[index])
  const text = screen.getByRole("dialog").textContent
  fireEvent.click(screen.getByRole("button", { name: "取消" }))
  return text
}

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

describe("GenomeLibraryPanel deletion confirmation", () => {
  afterEach(cleanup)

  it("names the entry it is about to delete when two entries share the name", () => {
    renderPanel([conflicted("a".repeat(64), "Run A"), conflicted("b".repeat(64), "Run A")])

    // The dialog is the last thing read before an irreversible removal. Rows and
    // delete buttons already tell the two apart; a confirmation that says only
    // "Run A" asks the same question twice and answers neither on purpose, so
    // the user confirms a deletion they cannot identify.
    const first = confirmationText(0)
    const second = confirmationText(1)
    expect(first).toContain("Run A")
    expect(first).toContain("a".repeat(8))
    expect(second).toContain("Run A")
    expect(second).toContain("b".repeat(8))
    expect(first).not.toBe(second)
  })

  it("keeps the plain confirmation for a uniquely named entry", () => {
    renderPanel([sole("c".repeat(64), "Reference")])

    // Nothing to disambiguate, so the sentence must read exactly as it always
    // did: adding an id suffix to every entry would be noise, not information.
    const text = confirmationText(0)
    expect(text).toContain("Reference")
    expect(text).not.toContain("条目")
    expect(text).not.toContain("c".repeat(8))
  })

  it("falls back to the entry id when the entry carries no name", () => {
    renderPanel([{ genome_id: "d".repeat(64), name: "", name_conflict: true, name_conflict_count: 2 }])

    const text = confirmationText(0)
    expect(text).toContain("d".repeat(64))
    expect(text).toContain("d".repeat(8))
  })

  it("still deletes exactly the entry whose confirmation was accepted", () => {
    const onDeleteGenome = vi.fn()
    const first = "a".repeat(64)
    const second = "b".repeat(64)
    renderPanel([conflicted(first, "Run A"), conflicted(second, "Run A")], { onDeleteGenome })

    // Naming the entry must not re-point the deletion at anything else.
    fireEvent.click(screen.getAllByRole("button", { name: /删除/ })[1])
    fireEvent.click(screen.getByRole("button", { name: "确认" }))

    expect(onDeleteGenome).toHaveBeenCalledTimes(1)
    expect(onDeleteGenome.mock.calls[0][0]).toBe(second)
  })
})
