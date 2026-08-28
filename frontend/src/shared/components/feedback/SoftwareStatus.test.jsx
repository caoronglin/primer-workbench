// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import SoftwareStatus from "./SoftwareStatus"

describe("SoftwareStatus", () => {
  afterEach(() => cleanup())

  it("renders the software name, state, and version together", () => {
    render(<SoftwareStatus name="Bowtie 1" status="可用" version="1.3.1" details="全基因组" available />)

    expect(screen.getByRole("status")).toBeTruthy()
    expect(screen.getByText("Bowtie 1")).toBeTruthy()
    expect(screen.getByText("可用")).toBeTruthy()
    expect(screen.getByText("1.3.1")).toBeTruthy()
    expect(screen.getByText("全基因组")).toBeTruthy()
  })

  it("supports compact attribution labels without a status role", () => {
    render(<SoftwareStatus compact name="Primer3 Core" version="2.6.1" available />)

    expect(screen.getByText("Primer3 Core")).toBeTruthy()
    expect(screen.getByText("2.6.1")).toBeTruthy()
    expect(screen.queryByRole("status")).toBeNull()
  })
})
