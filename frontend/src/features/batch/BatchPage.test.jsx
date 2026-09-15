// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import BatchPage from "./BatchPage"
import { findA11yViolations } from "@/test-utils/a11y"

const mocks = vi.hoisted(() => ({
  downloadExport: vi.fn(),
  mutateAsync: vi.fn(),
}))

vi.mock("@/shared/api/hooks", () => ({
  downloadExport: mocks.downloadExport,
  usePresets: () => ({ data: { presets: [{ id: "qpcr", name: "qPCR" }] } }),
  useGenomes: () => ({ data: [] }),
  useSubmitBatch: () => ({
    mutateAsync: mocks.mutateAsync,
    isPending: false,
    isError: false,
    error: null,
  }),
  useBatchJob: (jobId) => ({
    data: jobId ? {
      status: "completed",
      progress: { percent: 100, message: "Done" },
      batch_summary: { total_rows: 1, successful_rows: 1, failed_rows: 0, total_pairs: 1 },
      result: { rows: [] },
    } : undefined,
  }),
}))

function renderBatch() {
  return render(
    <LanguageProvider initialLang="en">
      <BatchPage />
    </LanguageProvider>,
  )
}

describe("batch export controls", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.mutateAsync.mockResolvedValue({ job_id: "batch-123456" })
  })
  afterEach(() => cleanup())

  it("offers XLSX and JSON through the existing server export helper", async () => {
    renderBatch()
    fireEvent.click(screen.getByRole("button", { name: "Text input" }))
    fireEvent.change(screen.getByRole("textbox", { name: "Paste sequences" }), { target: { value: ">seq1\nACGTACGT" } })
    fireEvent.click(screen.getByRole("button", { name: "Start batch design" }))

    await waitFor(() => expect(mocks.mutateAsync).toHaveBeenCalled())
    const xlsx = await screen.findByRole("button", { name: "Export XLSX" })
    const json = screen.getByRole("button", { name: "Export JSON" })

    fireEvent.click(xlsx)
    fireEvent.click(json)

    expect(mocks.downloadExport).toHaveBeenNthCalledWith(1, "batch-123456", "xlsx")
    expect(mocks.downloadExport).toHaveBeenNthCalledWith(2, "batch-123456", "json")
  })
})

describe("batch page accessibility", () => {
  afterEach(() => cleanup())

  it("has no axe violations in text-input mode", async () => {
    const { container } = renderBatch()
    fireEvent.click(screen.getByRole("button", { name: "Text input" }))
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
