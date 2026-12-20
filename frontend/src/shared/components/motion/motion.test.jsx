// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, render, screen } from "@testing-library/react"
import { AnimatedNumber } from "./AnimatedNumber"
import { Reveal } from "./Reveal"

const originalMatchMedia = window.matchMedia

function forceReducedMotion(reduced) {
  window.matchMedia = (query) => ({
    matches: query.includes("reduced-motion") ? reduced : false,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  })
}

afterEach(() => {
  cleanup()
  window.matchMedia = originalMatchMedia
  vi.restoreAllMocks()
})

describe("Reveal", () => {
  it("derives a capped stagger delay from the item index", () => {
    render(
      <>
        <Reveal index={0} data-testid="first">a</Reveal>
        <Reveal index={3} data-testid="third">b</Reveal>
        <Reveal index={40} data-testid="late">c</Reveal>
      </>,
    )

    expect(screen.getByTestId("first").style.getPropertyValue("--reveal-delay")).toBe("0ms")
    expect(screen.getByTestId("third").style.getPropertyValue("--reveal-delay")).toBe("72ms")
    // Capped: a forty-card list must not end a full second after it starts.
    expect(screen.getByTestId("late").style.getPropertyValue("--reveal-delay")).toBe("192ms")
  })
})

describe("AnimatedNumber", () => {
  it("shows the real value immediately when reduced motion is requested", () => {
    forceReducedMotion(true)
    render(<AnimatedNumber value={42} />)
    expect(screen.getByText("42")).toBeTruthy()
  })

  it("keeps the final value in the DOM while it counts", async () => {
    forceReducedMotion(false)
    const frames = []
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      frames.push(callback)
      return frames.length
    })
    const { rerender } = render(<AnimatedNumber value={10} />)
    expect(screen.getByText("10")).toBeTruthy()

    rerender(<AnimatedNumber value={20} />)
    const started = performance.now()
    await act(async () => {
      // Drive one frame: an in-between value is allowed while animating...
      frames.at(-1)?.(started + 150)
    })
    expect(document.body.textContent).toMatch(/^\d+$/)

    await act(async () => {
      frames.at(-1)?.(started + 10_000)
    })
    // ...but the settled value is exact, not a rounded frame.
    expect(screen.getByText("20")).toBeTruthy()
  })

  it("renders a placeholder rather than NaN for missing values", () => {
    render(<AnimatedNumber value={null} />)
    expect(screen.getByText("--")).toBeTruthy()
  })

  it("formats through the provided formatter", () => {
    forceReducedMotion(true)
    render(<AnimatedNumber value={0.5236} format={(n) => `${(n * 100).toFixed(1)}%`} />)
    expect(screen.getByText("52.4%")).toBeTruthy()
  })
})
