// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import { findA11yViolations } from "@/test-utils/a11y"
import GenomeLibraryPanel from "./GenomeLibraryPanel"

const genomes = Array.from({ length: 101 }, (_, i) => ({
  genome_id: `g${i}`, name: `Template ${i}`, sequence_count: i + 1,
  ...(i % 2 ? { resource_id: `r${i}` } : {}),
}))
function fixture(props = {}, language = "en") {
  return <LanguageProvider initialLang={language}><GenomeLibraryPanel genomes={genomes} onSelect={vi.fn()} {...props} /></LanguageProvider>
}
afterEach(cleanup)

describe("installed template library", () => {
  it("paginates all installed entries without silently hiding the remainder", () => {
    render(fixture())
    expect(screen.getAllByRole("button", { name: /^Template \d/ })).toHaveLength(50)
    expect(screen.getByText("Showing 50 · 101 matches · 101 installed")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    expect(screen.getByRole("button", { name: /^Template 50(?![\d])/ })).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    expect(screen.getAllByRole("button", { name: /^Template \d/ })).toHaveLength(1)
    expect(screen.getByRole("button", { name: "Next page" }).disabled).toBe(true)
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }))
    expect(screen.getByText("Page 2 of 3")).toBeTruthy()
  })
  it("keeps the keyboard focus on the toolbar when a paging button turns disabled", () => {
    // A disabled button cannot hold the focus: the browser drops it to
    // <body> and the keyboard user has to tab back in from the top of the
    // document. The sibling button takes the focus over instead.
    render(fixture())
    const next = screen.getByRole("button", { name: "Next page" })
    next.focus()
    expect(document.activeElement).toBe(next)
    fireEvent.click(next)
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    // The last page disables "Next", so the focus moves to "Previous".
    expect(screen.getByRole("button", { name: "Next page" }).disabled).toBe(true)
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Previous page" }))
    expect(document.activeElement).not.toBe(document.body)
  })
  it("moves focus back to Next when Previous becomes disabled on the first page", () => {
    render(fixture())
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    const previous = screen.getByRole("button", { name: "Previous page" })
    previous.focus()
    fireEvent.click(previous)
    expect(previous.disabled).toBe(true)
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Next page" }))
  })
  it.each([false, true])("does not reclaim focus after the user leaves during a page request (blur=%s)", (blur) => {
    const onPageChange = vi.fn()
    const props = { serverPaged: true, total: 100, page: 0, onPageChange, genomes: genomes.slice(0, 50) }
    const { rerender } = render(fixture(props))
    const next = screen.getByRole("button", { name: "Next page" })
    next.focus()
    fireEvent.click(next)
    expect(onPageChange).toHaveBeenCalledWith(1)
    const search = screen.getByRole("textbox")
    search.focus()
    if (blur) search.blur()
    const destination = document.activeElement
    rerender(fixture({ ...props, page: 1, genomes: genomes.slice(50, 100) }))
    expect(screen.getByRole("button", { name: "Next page" }).disabled).toBe(true)
    expect(document.activeElement).toBe(destination)
  })
  it("does not claim focus for an unfocused programmatic page request", () => {
    const props = { serverPaged: true, total: 100, page: 0, onPageChange: vi.fn(), genomes: genomes.slice(0, 50) }
    const { rerender } = render(fixture(props))
    const search = screen.getByRole("textbox")
    search.focus()
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    rerender(fixture({ ...props, page: 1, genomes: genomes.slice(50, 100) }))
    expect(document.activeElement).toBe(search)
  })
  it("filters case-insensitive names and resets the page", () => {
    render(fixture())
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    fireEvent.change(screen.getByRole("textbox"), { target: { value: " template 100 " } })
    expect(screen.getByRole("button", { name: /^Template 100/ })).toBeTruthy()
    expect(screen.getAllByRole("button", { name: /^Template \d/ })).toHaveLength(1)
    expect(screen.queryByText(/Page 2/)).toBeNull()
  })
  it("filters by source, including legacy demo resources", () => {
    render(fixture({ genomes: [{ genome_id: "demo", name: "Legacy demo", is_demo_resource: true }, ...genomes] }))
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "reference" } })
    expect(screen.getByRole("button", { name: /^Legacy demo/ })).toBeTruthy()
    expect(screen.queryByRole("button", { name: /^Template 0(?![\d])/ })).toBeNull()
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "upload" } })
    expect(screen.queryByRole("button", { name: /^Legacy demo/ })).toBeNull()
    expect(screen.getByRole("button", { name: /^Template 0(?![\d])/ })).toBeTruthy()
  })
  it("searches genome and resource IDs without selecting or mutating data", () => {
    const onSelect = vi.fn()
    render(fixture({ onSelect }))
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "r99" } })
    expect(screen.getByRole("button", { name: /^Template 99/ })).toBeTruthy()
    expect(onSelect).not.toHaveBeenCalled()
    expect(genomes).toHaveLength(101)
  })
  it("bounds an invalid page when a server refresh shrinks the list", () => {
    const { rerender } = render(fixture())
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    rerender(fixture({ genomes: genomes.slice(0, 2) }))
    expect(screen.getAllByRole("button", { name: /^Template \d/ })).toHaveLength(2)
    expect(screen.queryByRole("button", { name: "Next page" })).toBeNull()
  })
  it("keeps selection by ID after reordered data arrives", () => {
    const onSelect = vi.fn()
    const { rerender } = render(fixture({ selectedGenomeId: "g0", onSelect }))
    fireEvent.click(screen.getByRole("button", { name: /^Template 1(?![\d])/ }))
    expect(onSelect).toHaveBeenCalledWith("g1")
    rerender(fixture({ genomes: [...genomes.slice(0, 2)].reverse(), selectedGenomeId: "g0", onSelect }))
    expect(screen.getByRole("button", { name: /^Template 0(?![\d])/ }).getAttribute("aria-pressed")).toBe("true")
  })
  it("separates empty and filtered-empty states", () => {
    const { rerender } = render(fixture({ genomes: [] }))
    expect(screen.getByText(/No installed templates/)).toBeTruthy()
    rerender(fixture())
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "missing" } })
    expect(screen.getByText(/No matching templates/)).toBeTruthy()
  })
  it("reports a failed refresh as stale rather than an empty successful library", () => {
    const onRetry = vi.fn()
    render(fixture({ genomes: [], error: new Error("network"), onRetry }))
    expect(screen.getByRole("alert").textContent).toContain("could not be refreshed")
    expect(screen.queryByText(/No installed templates/)).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Reload" }))
    expect(onRetry).toHaveBeenCalledOnce()
  })
  it("shows loading and busy states without reporting missing templates", () => {
    render(fixture({ genomes: [], isPending: true, busy: true }))
    expect(screen.getByRole("status").textContent).toContain("Loading genome information")
    expect(screen.getByText(/Switch templates after/)).toBeTruthy()
    expect(screen.queryByText(/No installed templates/)).toBeNull()
  })
  it("localizes controls in Chinese", () => {
    render(fixture({}, "zh"))
    expect(screen.getByRole("textbox", { name: "搜索模板名称或 ID" })).toBeTruthy()
    expect(screen.getByRole("combobox", { name: "模板来源" })).toBeTruthy()
    expect(screen.getByText("本页 50 条 · 匹配 101 条 · 库内共 101 条")).toBeTruthy()
  })
  it("has no axe violations for filtering, selection, and pagination", async () => {
    const { container } = render(fixture({ selectedGenomeId: "g0" }))
    expect(await findA11yViolations(container)).toEqual([])
  })
})
