// @vitest-environment jsdom
import { describe, expect, it } from "vitest"
import { render } from "@testing-library/react"

import { findA11yViolations } from "@/test-utils/a11y"

describe("axe helper", () => {
  it("reports a violation for an inaccessible control", async () => {
    const { container } = render(<input type="text" />)
    const violations = await findA11yViolations(container)
    expect(violations.map((v) => v.id)).toContain("label")
  })

  it("passes for a labelled control", async () => {
    const { container } = render(
      <div>
        <label htmlFor="a">Name</label>
        <input id="a" type="text" />
      </div>,
    )
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
