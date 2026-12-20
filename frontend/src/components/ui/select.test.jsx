// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { Select } from "./select"

afterEach(() => {
  cleanup()
})

describe("Select", () => {
  it("renders the shared dropdown trigger with the option labels", () => {
    render(
      <Select aria-label="Genome" value="ref">
        <option value="ref">Reference genome</option>
        <option value="alt">Alternative</option>
      </Select>,
    )

    const trigger = screen.getByRole("combobox", { name: "Genome" })
    // Same trigger contract as the searchable picker on the primer-design page.
    expect(trigger.tagName).toBe("BUTTON")
    expect(trigger.className).toContain("select-control")
    expect(trigger.className).toContain("h-10")
    expect(trigger.getAttribute("data-select-value")).toBe("ref")
    expect(trigger.textContent).toContain("Reference genome")
  })

  it("sizes the actual trigger independently from the layout wrapper", () => {
    render(
      <Select aria-label="Compact" className="w-32" triggerClassName="h-8 text-xs" value="a">
        <option value="a">All annotations</option>
      </Select>,
    )
    const trigger = screen.getByRole("combobox", { name: "Compact" })
    expect(trigger.className).toContain("h-8")
    expect(trigger.className).not.toContain("h-10")
    expect(trigger.parentElement.className).toContain("w-32")
    expect(trigger.parentElement.className).not.toContain("h-8")
  })

  it("emits a change event shaped like a native select", () => {
    const onChange = vi.fn()
    render(
      <Select aria-label="Genome" name="genome_id" value="ref" onChange={onChange}>
        <option value="ref">Reference genome</option>
        <option value="alt">Alternative</option>
      </Select>,
    )

    fireEvent.click(screen.getByRole("combobox", { name: "Genome" }))
    fireEvent.click(screen.getByRole("option", { name: "Alternative" }))

    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange.mock.calls[0][0].target).toEqual({ value: "alt", name: "genome_id" })
  })

  it("selects with the keyboard and emits the native-shaped change event", () => {
    const onChange = vi.fn()
    render(
      <Select aria-label="Genome" name="genome_id" value="ref" onChange={onChange}>
        <option value="ref">Reference genome</option>
        <option value="alt">Alternative</option>
      </Select>,
    )
    const trigger = screen.getByRole("combobox", { name: "Genome" })

    fireEvent.keyDown(trigger, { key: "ArrowDown" })
    fireEvent.keyDown(trigger, { key: "ArrowDown" })
    expect(trigger.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "Alternative" }).id,
    )

    fireEvent.keyDown(trigger, { key: "Enter" })
    expect(onChange).toHaveBeenCalledWith({ target: { value: "alt", name: "genome_id" } })
  })

  it("resolves option entries from mapped and fragmented children", () => {
    const entries = ["a", "b"]
    render(
      <Select aria-label="Mapped" value="b">
        {entries.map((entry) => (
          <option key={entry} value={entry}>{entry.toUpperCase()}</option>
        ))}
      </Select>,
    )

    const trigger = screen.getByRole("combobox", { name: "Mapped" })
    expect(trigger.getAttribute("data-select-value")).toBe("b")
    expect(trigger.textContent).toContain("B")
  })

  it("disables the control and keeps the shared disabled treatment", () => {
    render(
      <Select aria-label="Sort" disabled value="">
        <option value="">Sort by</option>
      </Select>,
    )

    const trigger = screen.getByRole("combobox", { name: "Sort" })
    expect(trigger.disabled).toBe(true)
    expect(trigger.className).toContain("disabled:bg-muted/55")
  })
})
