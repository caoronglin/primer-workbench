// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ThermoPage from "./ThermoPage"

const mocks = vi.hoisted(() => ({ mutateAsync: vi.fn() }))

vi.mock("@/shared/api/hooks", () => ({
  useThermoCheck: () => ({ mutateAsync: mocks.mutateAsync, isPending: false }),
  useAnalysisExport: () => ({ mutateAsync: vi.fn(), isPending: false }),
}))

describe("thermodynamics input modes", () => {
  afterEach(() => cleanup())

  it("renders editable single and pair primer fields", async () => {
    mocks.mutateAsync.mockResolvedValue({ tm: 60, hairpin_dg: null, homodimer_dg: null })
    render(
      <LanguageProvider initialLang="en">
        <ThermoPage />
      </LanguageProvider>,
    )

    expect(screen.getAllByRole("textbox")).toHaveLength(1)
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "ACGTACGTACGT" } })
    fireEvent.click(screen.getByRole("tab", { name: "Primer pair" }))
    expect(screen.getAllByRole("textbox")).toHaveLength(2)
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "ACGTACGT" } })
    fireEvent.change(screen.getAllByRole("textbox")[1], { target: { value: "TGCATGCA" } })
    fireEvent.click(screen.getByRole("button", { name: "Run check" }))
    await waitFor(() => expect(mocks.mutateAsync).toHaveBeenCalledWith(expect.objectContaining({ left_sequence: "ACGTACGT", right_sequence: "TGCATGCA" })))
  })
})
