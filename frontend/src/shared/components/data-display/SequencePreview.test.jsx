// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import SequencePreview from "./SequencePreview"

afterEach(cleanup)

describe("SequencePreview", () => {
  it("renders line numbers and language metadata", () => {
    const { container } = render(<SequencePreview text={">seq1\nACGT\n"} />)
    expect(screen.getByText(/FASTA · 3 行/)).toBeTruthy()
    expect(container.querySelectorAll("pre > div")).toHaveLength(3)
    expect(screen.getByText("ACGT")).toBeTruthy()
  })

  it("renders long input in 1000-line chunks instead of creating every row at once", () => {
    const text = Array.from({ length: 1005 }, (_, i) => `ACGT${i}`).join("\n")
    const { container } = render(<SequencePreview text={text} />)
    expect(container.querySelectorAll("pre > div")).toHaveLength(1000)
    expect(screen.getByRole("button", { name: /显示后续 5 行/ })).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: /显示后续 5 行/ }))
    expect(container.querySelectorAll("pre > div")).toHaveLength(1005)
    expect(screen.queryByRole("button", { name: /显示后续/ })).toBeNull()
  })

  it("resets the rendered chunk when the sequence changes", () => {
    const long = Array.from({ length: 1005 }, (_, i) => `A${i}`).join("\n")
    const { container, rerender } = render(<SequencePreview text={long} />)
    fireEvent.click(screen.getByRole("button", { name: /显示后续/ }))
    expect(container.querySelectorAll("pre > div")).toHaveLength(1005)
    rerender(<SequencePreview text={">new\nACGT"} />)
    expect(container.querySelectorAll("pre > div")).toHaveLength(2)
    expect(screen.queryByRole("button", { name: /显示后续/ })).toBeNull()
  })

  it("toggles wrapping without changing the source text", () => {
    const { container } = render(<SequencePreview text={">seq1\nACGTACGT"} />)
    fireEvent.click(screen.getByRole("button", { name: "自动换行" }))
    const code = container.querySelector("pre > div > span:last-child")
    expect(code.style.whiteSpace).toBe("pre-wrap")
    expect(screen.getByRole("button", { name: "不换行" })).toBeTruthy()
    expect(screen.getByText("ACGTACGT")).toBeTruthy()
  })
})
