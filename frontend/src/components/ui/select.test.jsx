// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { Select } from "./select"

afterEach(() => {
  cleanup()
})

describe("Select", () => {
  it("applies the unified default native-select treatment", () => {
    render(<Select aria-label="Genome"><option>Reference genome</option></Select>)

    const select = screen.getByRole("combobox", { name: "Genome" })
    expect(select.tagName).toBe("SELECT")
    expect(select.className).toContain("select-control")
    expect(select.className).toContain("h-10")
    expect(select.className).toContain("focus-visible:ring-2")
  })

  it("has no per-call-site size variants, so every dropdown matches", () => {
    render(<Select disabled aria-label="Sort"><option>Validation</option></Select>)

    const select = screen.getByRole("combobox", { name: "Sort" })
    expect(select.className).toContain("h-10")
    expect(select.className).not.toMatch(/h-8|h-9/)
    expect(select.className).toContain("disabled:bg-muted/55")
    expect(select.disabled).toBe(true)
  })
})
