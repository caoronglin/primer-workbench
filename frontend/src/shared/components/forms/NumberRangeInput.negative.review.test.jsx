// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest"
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"

import { LanguageProvider } from "@/shared/lib/i18n"
import NumberRangeInput from "@/shared/components/forms/NumberRangeInput"

/**
 * The value is **slot-positional** (see the component's own contract): clearing
 * a slot must leave an empty segment rather than sliding the survivors left.
 *
 * The dash-joined format can only stay unambiguous if the numbers themselves
 * are never negative. "18-20-27" is three slots, but "-5-20-27" is genuinely
 * ambiguous -- a leading dash is both "min is empty" (what clearing min emits)
 * and "-5, 20, 27" (what a negative entry means). A bare `split("-")` therefore
 * turned a minus typed into one box into a shift of every later box: "-5-20-27"
 * parsed as ["", "5", "20", "27"], moving 5 into opt and 20 into max. These are
 * primer size / Tm / GC parameters, so the UI would then show values other than
 * the ones submitted to Primer3.
 *
 * The fix is the non-negative contract the numbers already have (every consumer
 * sets `min` on the input, and Primer3 sizes/Tm/GC are never negative): a
 * leading sign is dropped as it is typed, so each box keeps its own value and no
 * slot can ever move.
 */
afterEach(cleanup)

describe("NumberRangeInput slot parsing", () => {
  const setup = (initial, props = {}) => {
    const onChange = vi.fn()
    render(
      <LanguageProvider>
        <NumberRangeInput value={initial} onChange={onChange} {...props} />
      </LanguageProvider>,
    )
    const [first, second, third] = screen.getAllByRole("spinbutton")
    return { onChange, first, second, third }
  }

  const type = (box, value) => fireEvent.change(box, { target: { value } })

  it("keeps ordinary triples in their own slots", () => {
    const { onChange, first, second, third } = setup("18-20-27")

    expect(first).toHaveValue(18)
    expect(second).toHaveValue(20)
    expect(third).toHaveValue(27)

    type(second, "22")
    expect(onChange).toHaveBeenLastCalledWith("18-22-27")
  })

  it("leaves an emptied opt slot empty instead of compacting", () => {
    const { onChange, first, second, third } = setup("18-20-27")

    type(second, "")

    expect(onChange).toHaveBeenLastCalledWith("18--27")
    expect(first).toHaveValue(18)
    expect(third).toHaveValue(27)
  })

  it("leaves a cleared min slot empty instead of compacting", () => {
    const { onChange, first, second, third } = setup("18-20-27")

    type(first, "")

    // Leading empty segment: min unset, opt and max stay where the user sees them.
    expect(onChange).toHaveBeenLastCalledWith("-20-27")
    expect(second).toHaveValue(20)
    expect(third).toHaveValue(27)
  })

  it("does not shift slots when a minus is typed into min", () => {
    const { onChange } = setup("18-20-27")

    type(screen.getAllByRole("spinbutton")[0], "-5")

    // The sign is dropped and 5 stays in the min box, rather than becoming
    // "min empty, opt 5, max 20".
    expect(onChange).toHaveBeenLastCalledWith("5-20-27")
  })

  it("does not shift slots when a minus is typed into opt", () => {
    const { onChange, second } = setup("18-20-27")

    type(second, "-1")

    expect(onChange).toHaveBeenLastCalledWith("18-1-27")
  })

  it("does not shift slots when a minus is typed into max", () => {
    const { onChange, third } = setup("18-20-27")

    type(third, "-2")

    expect(onChange).toHaveBeenLastCalledWith("18-20-2")
  })

  it("still separates a negative pair from its other slot", () => {
    const { onChange, first } = setup("0-5", { pair: true })

    type(first, "-3")

    expect(onChange).toHaveBeenLastCalledWith("3-5")
  })

  it("round-trips a cleared min without letting later slots move", () => {
    const onChange = vi.fn()
    const { rerender } = render(
      <LanguageProvider>
        <NumberRangeInput value="18-20-27" onChange={onChange} />
      </LanguageProvider>,
    )
    type(screen.getAllByRole("spinbutton")[0], "")

    rerender(
      <LanguageProvider>
        <NumberRangeInput value={onChange.mock.calls.at(-1)[0]} onChange={onChange} />
      </LanguageProvider>,
    )

    const [first, second, third] = screen.getAllByRole("spinbutton")
    expect(first).toHaveValue(null)
    expect(second).toHaveValue(20)
    expect(third).toHaveValue(27)
  })
})
