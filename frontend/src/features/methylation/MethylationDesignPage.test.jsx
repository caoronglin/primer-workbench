// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import MethylationDesignPage from "./MethylationDesignPage"
import { findA11yViolations } from "@/test-utils/a11y"

const mocks = vi.hoisted(() => ({ mutateAsync: vi.fn(), referenceMutateAsync: vi.fn() }))

vi.mock("@/shared/api/hooks", () => ({
  useMethylationDesign: () => ({ mutateAsync: mocks.mutateAsync, isPending: false }),
  useGenomes: () => ({ data: [{ genome_id: "g1", name: "Demo genome", indexed: true }] }),
  useGenome: () => ({ data: { seqids: ["chr1"] } }),
  useGenomeRegion: () => ({ mutateAsync: mocks.referenceMutateAsync, isPending: false }),
}))

describe("methylation design form", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks() })

  it("submits a valid bisulfite design request", () => {
    mocks.mutateAsync.mockResolvedValue({ status: "ok", pairs: [], notes: [] })
    render(
      <LanguageProvider initialLang="en">
        <MethylationDesignPage />
      </LanguageProvider>,
    )
    fireEvent.change(screen.getByPlaceholderText(/promoter/), { target: { value: "ACGTTGCACGATCGATCGATCGATCGATCGATCGATCGATCG" } })
    fireEvent.click(screen.getByRole("button", { name: "Run methylation primer design" }))
    expect(mocks.mutateAsync).toHaveBeenCalledWith(expect.objectContaining({ sequence: "ACGTTGCACGATCGATCGATCGATCGATCGATCGATCGATCG", mode: "bsp" }))
  })

  it("loads a reference sequence into the design form", async () => {
    mocks.referenceMutateAsync.mockResolvedValue({ sequence: "ACGTACGT" })
    render(
      <LanguageProvider initialLang="en">
        <MethylationDesignPage />
      </LanguageProvider>,
    )
    fireEvent.change(screen.getAllByRole("combobox")[0], { target: { value: "g1" } })
    fireEvent.change(screen.getAllByRole("combobox")[1], { target: { value: "chr1" } })
    fireEvent.click(screen.getByRole("button", { name: "Extract and load reference sequence" }))
    await waitFor(() => expect(mocks.referenceMutateAsync).toHaveBeenCalledWith(expect.objectContaining({ genomeId: "g1", seqid: "chr1" })))
    await waitFor(() => expect(screen.getByPlaceholderText(/promoter/).value).toBe("ACGTACGT"))
  })

  it("has no axe violations on the default form", async () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <MethylationDesignPage />
      </LanguageProvider>,
    )
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
