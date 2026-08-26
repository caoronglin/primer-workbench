// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import MethylationDesignPage from "./MethylationDesignPage"

const mocks = vi.hoisted(() => ({ mutateAsync: vi.fn() }))

vi.mock("@/shared/api/hooks", () => ({
  useMethylationDesign: () => ({ mutateAsync: mocks.mutateAsync, isPending: false }),
}))

describe("methylation design form", () => {
  afterEach(() => cleanup())

  it("submits a valid bisulfite design request", () => {
    mocks.mutateAsync.mockResolvedValue({ status: "ok", pairs: [], notes: [] })
    render(
      <LanguageProvider initialLang="en">
        <MethylationDesignPage />
      </LanguageProvider>,
    )
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "ACGTTGCACGATCGATCGATCGATCGATCGATCGATCGATCG" } })
    fireEvent.click(screen.getByRole("button", { name: "Run methylation primer design" }))
    expect(mocks.mutateAsync).toHaveBeenCalledWith(expect.objectContaining({ sequence: "ACGTTGCACGATCGATCGATCGATCGATCGATCGATCGATCG", mode: "bsp" }))
  })
})
