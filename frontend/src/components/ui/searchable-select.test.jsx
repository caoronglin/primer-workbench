// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen } from "@testing-library/react"
import { SearchableSelect } from "./searchable-select"

const options = [
  { value: "chr1", label: "chr1" },
  { value: "chr2", label: "chr2" },
  { value: "scaf_21", label: "scaf_21" },
]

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
})
