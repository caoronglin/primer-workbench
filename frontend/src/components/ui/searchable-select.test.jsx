// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { SearchableSelect } from "./searchable-select"

const options = [
  { value: "chr1", label: "chr1" },
  { value: "chr2", label: "chr2" },
  { value: "scaf_21", label: "scaf_21" },
]

afterEach(() => {
  cleanup()
})

describe("SearchableSelect", () => {
  it("filters a long option list and returns the selected value", () => {
    const onValueChange = vi.fn()
    render(
      <SearchableSelect
        id="sequence-id"
        value=""
        onValueChange={onValueChange}
        options={options}
        placeholder="Select chromosome or sequence"
        searchPlaceholder="Search chromosomes or sequence IDs"
        emptyText="No matches"
        clearLabel="Clear search"
      />,
    )

    const trigger = screen.getByRole("combobox")
    expect(trigger.getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(trigger)
    expect(trigger.getAttribute("aria-expanded")).toBe("true")

    fireEvent.change(screen.getByRole("searchbox", { name: "Search chromosomes or sequence IDs" }), { target: { value: "scaf_21" } })
    expect(screen.getByRole("option", { name: "scaf_21" })).toBeTruthy()
    expect(screen.queryByRole("option", { name: "chr1" })).toBeNull()

    fireEvent.click(screen.getByRole("option", { name: "scaf_21" }))
    expect(onValueChange).toHaveBeenCalledWith("scaf_21")
    expect(trigger.getAttribute("aria-expanded")).toBe("false")
  })

  it("renders a concise accessible menu for short reference lists", () => {
    render(
      <SearchableSelect
        id="reference-genome"
        value="b73"
        onValueChange={vi.fn()}
        options={[{ value: "b73", label: "mazie_b73_v5_gnome" }]}
        placeholder="Select an indexed reference template"
        searchable={false}
        aria-label="Reference template"
      />,
    )

    const trigger = screen.getByRole("combobox", { name: "Reference template" })
    expect(trigger).toBeTruthy()
    fireEvent.click(trigger)
    expect(screen.queryByRole("searchbox")).toBeNull()
    expect(screen.getByRole("option", { name: "mazie_b73_v5_gnome" })).toBeTruthy()
  })

  it("reuses the native Select trigger treatment so all dropdowns match", () => {
    render(
      <SearchableSelect id="unified" value="" onValueChange={vi.fn()} options={options} placeholder="Pick" />,
    )
    const trigger = screen.getByRole("combobox")
    expect(trigger.className).toContain("select-control")
    expect(trigger.className).toContain("h-10")
    expect(trigger.className).toContain("focus-visible:ring-2")
    // The chevron comes from the shared CSS variable, not a component-local icon.
    expect(trigger.querySelector("svg")).toBeNull()
  })

  it("renders menu options with the shared dropdown item contract", () => {
    render(
      <SearchableSelect id="items" value="chr1" onValueChange={vi.fn()} options={options} />,
    )
    fireEvent.click(screen.getByRole("combobox"))
    expect(screen.getByRole("option", { name: "chr1" }).className).toContain("bg-primary/10")
    expect(screen.getByRole("option", { name: "chr2" }).className).toContain("hover:bg-muted")
  })

  it("opens with the keyboard, moves the active option and selects it with Enter", () => {
    const onValueChange = vi.fn()
    render(
      <SearchableSelect
        id="keyboard-list"
        value="chr1"
        onValueChange={onValueChange}
        options={options}
        searchable={false}
        aria-label="Chromosome"
      />,
    )
    const trigger = screen.getByRole("combobox", { name: "Chromosome" })

    fireEvent.keyDown(trigger, { key: "ArrowDown" })
    expect(trigger.getAttribute("aria-expanded")).toBe("true")
    // Opening starts the active option on the current selection.
    expect(trigger.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "chr1" }).id,
    )

    fireEvent.keyDown(trigger, { key: "ArrowDown" })
    expect(trigger.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "chr2" }).id,
    )

    fireEvent.keyDown(trigger, { key: "End" })
    expect(trigger.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "scaf_21" }).id,
    )

    fireEvent.keyDown(trigger, { key: "Home" })
    expect(trigger.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "chr1" }).id,
    )

    fireEvent.keyDown(trigger, { key: "ArrowDown" })
    fireEvent.keyDown(trigger, { key: "Enter" })

    expect(onValueChange).toHaveBeenCalledWith("chr2")
    expect(trigger.getAttribute("aria-expanded")).toBe("false")
    expect(screen.queryByRole("option")).toBeNull()
  })

  it("moves the active option inside the search field and selects with Enter", () => {
    const onValueChange = vi.fn()
    render(
      <SearchableSelect
        id="keyboard-search"
        value=""
        onValueChange={onValueChange}
        options={options}
        placeholder="Pick"
        searchPlaceholder="Search"
      />,
    )
    const trigger = screen.getByRole("combobox")
    fireEvent.keyDown(trigger, { key: "ArrowDown" })

    const input = screen.getByRole("searchbox", { name: "Search" })
    expect(input.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "chr1" }).id,
    )

    fireEvent.keyDown(input, { key: "ArrowDown" })
    expect(input.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "chr2" }).id,
    )

    fireEvent.keyDown(input, { key: "Enter" })
    expect(onValueChange).toHaveBeenCalledWith("chr2")
    expect(trigger.getAttribute("aria-expanded")).toBe("false")
  })

  it("resets the active option to the first match when the query changes", () => {
    const onValueChange = vi.fn()
    render(
      <SearchableSelect
        id="keyboard-filter"
        value=""
        onValueChange={onValueChange}
        options={options}
        placeholder="Pick"
        searchPlaceholder="Search"
      />,
    )
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "ArrowDown" })
    const input = screen.getByRole("searchbox", { name: "Search" })

    fireEvent.change(input, { target: { value: "scaf" } })
    expect(input.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "scaf_21" }).id,
    )

    fireEvent.keyDown(input, { key: "Enter" })
    expect(onValueChange).toHaveBeenCalledWith("scaf_21")
  })

  it("closes on Escape and returns focus to the trigger", () => {
    render(
      <SearchableSelect
        id="escape"
        value=""
        onValueChange={vi.fn()}
        options={options}
        searchable={false}
        aria-label="Chromosome"
      />,
    )
    const trigger = screen.getByRole("combobox", { name: "Chromosome" })
    fireEvent.keyDown(trigger, { key: "ArrowDown" })
    expect(trigger.getAttribute("aria-expanded")).toBe("true")

    fireEvent.keyDown(document, { key: "Escape" })
    expect(trigger.getAttribute("aria-expanded")).toBe("false")
    expect(document.activeElement).toBe(trigger)
  })
})
