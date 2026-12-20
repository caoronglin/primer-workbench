// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { useMediaQuery, usePrefersReducedMotion } from "./useMediaQuery"

const originalMatchMedia = window.matchMedia

// One shared MediaQueryList per query string, like a browser: `matchMedia` is a
// lookup, not a factory. A fresh object per call would hide the leak this test
// is about, because React hands a different list to the unsubscribe.
function installMatchMedia(matches) {
  window.matchMedia = vi.fn((query) => ({
    matches: typeof matches === "function" ? matches(query) : matches,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
  return window.matchMedia
}

afterEach(() => {
  cleanup()
  window.matchMedia = originalMatchMedia
})

function Probe({ query = "(prefers-reduced-motion: reduce)" }) {
  const reduced = usePrefersReducedMotion()
  const raw = useMediaQuery(query)
  return <output data-testid="probe">{String(reduced)}|{String(raw)}</output>
}

describe("useMediaQuery", () => {
  it("reports false when the environment has no matchMedia", () => {
    window.matchMedia = undefined
    render(<Probe />)
    expect(screen.getByTestId("probe").textContent).toBe("false|false")
  })

  it("reflects the current media state", () => {
    installMatchMedia((query) => query.includes("reduced-motion"))
    render(<Probe query="(min-width: 900px)" />)
    expect(screen.getByTestId("probe").textContent).toBe("true|false")
  })

  it("stops listening once unmounted", () => {
    installMatchMedia(false)
    const added = []
    const removed = []
    const base = window.matchMedia
    window.matchMedia = (query) => {
      const list = base(query)
      return {
        ...list,
        addEventListener: (_event, handler) => added.push(handler),
        removeEventListener: (_event, handler) => removed.push(handler),
      }
    }
    const { unmount } = render(<Probe />)
    expect(added).toHaveLength(2)
    unmount()
    expect(removed).toEqual(added)
  })
})
