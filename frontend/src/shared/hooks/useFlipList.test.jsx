// @vitest-environment jsdom
import { render } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { useFlipList } from "./useFlipList"

function Fixture({ keys }) {
  const ref = useFlipList(keys)
  return <div data-testid="item" ref={ref("candidate-1")}>candidate</div>
}

describe("useFlipList", () => {
  afterEach(() => vi.restoreAllMocks())

  it("skips Web Animations when reduced motion is preferred", () => {
    vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })
    const animate = vi.fn(() => ({ cancel: vi.fn() }))
    Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate })
    let left = 0
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(() => ({ left, top: 0, right: left + 10, bottom: 10, width: 10, height: 10, x: left, y: 0, toJSON: () => ({}) }))
    const { rerender } = render(<Fixture keys={["candidate-1"]} />)
    left = 50
    rerender(<Fixture keys={["candidate-1"]} />)
    expect(animate).not.toHaveBeenCalled()
  })
})
