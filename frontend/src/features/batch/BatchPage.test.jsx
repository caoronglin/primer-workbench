// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react"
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

describe("batch queue backoff", () => {
  afterEach(() => { cleanup(); vi.useRealTimers() })
  it("keeps text editable and retries only on request after Retry-After", async () => {
    mocks.mutateAsync.mockReset()
    mocks.mutateAsync.mockRejectedValueOnce(Object.assign(new Error("Queue full"), { status: 429, retryAfter: 2 }))
    mocks.mutateAsync.mockResolvedValue({ job_id: "batch-retry" })
    renderBatch()
    vi.useFakeTimers()
    fireEvent.click(screen.getByRole("button", { name: "Text input" }))
    const input = screen.getByRole("textbox", { name: "Paste sequences" })
    fireEvent.change(input, { target: { value: ">seq1\nACGTACGT" } })
    const button = screen.getByRole("button", { name: "Start batch design" })
    await act(async () => { fireEvent.click(button) })
    expect(screen.getByText("The job queue is busy. Wait 2 seconds before submitting again.")).toBeTruthy()
    // 提交失败现在用**内联提示条**（不是模态框）：关闭按钮是 Dismiss。
    fireEvent.click(screen.getAllByRole("button", { name: "Dismiss" })[0])
    fireEvent.change(input, { target: { value: ">seq2\nTTTTAAAA" } })
    expect(input.disabled).toBe(false)
    expect(button.disabled).toBe(true)
    fireEvent.click(button)
    expect(mocks.mutateAsync).toHaveBeenCalledTimes(1)
    act(() => vi.advanceTimersByTime(2000))
    expect(button.disabled).toBe(false)
    expect(mocks.mutateAsync).toHaveBeenCalledTimes(1)
    await act(async () => { fireEvent.click(button) })
    expect(mocks.mutateAsync).toHaveBeenCalledTimes(2)
    expect(mocks.mutateAsync.mock.calls[1][0].designs).toEqual([{ name: "seq2", sequence: "TTTTAAAA" }])
  })
})
