// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import SequenceMetrics from "./SequenceMetrics"
import { LanguageProvider } from "@/shared/lib/i18n"

const originalMatchMedia = window.matchMedia

// The metric cards count to their value; under reduced motion they snap, which
// is what makes the assertion about the settled text stable.
function renderMetrics(props) {
  window.matchMedia = (query) => ({
    matches: query.includes("reduced-motion"),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  })
  return render(
    <LanguageProvider initialLang="en">
      <SequenceMetrics {...props} />
    </LanguageProvider>,
  )
}

afterEach(() => {
  cleanup()
  window.matchMedia = originalMatchMedia
})

describe("SequenceMetrics", () => {
  it("prints the exact length and GC percentage of the analysed sequence", () => {
    renderMetrics({ metrics: { length: 1234, gc_content: 0.5236, n_count: 3, invalid_count: 0 } })

    expect(screen.getByText("1234 bp")).toBeTruthy()
    expect(screen.getByText("52.4%")).toBeTruthy()
    expect(screen.getByText("3")).toBeTruthy()
  })

  it("computes the same figures client-side when only the sequence is given", () => {
    renderMetrics({ sequence: "GGGGCCCCTTAA" })

    expect(screen.getByText("12 bp")).toBeTruthy()
    expect(screen.getByText("66.7%")).toBeTruthy()
  })

  it("falls back to a placeholder instead of NaN for a missing sequence", () => {
    renderMetrics({})
    expect(screen.getAllByText("--").length).toBeGreaterThanOrEqual(2)
    expect(document.body.textContent).not.toContain("NaN")
  })
})
