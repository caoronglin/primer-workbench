// @vitest-environment jsdom
// Regression test for a defect confirmed by the 2026-09-26 review (see docs/optimization/code-review-ablation-2026-09-26.md,
// docs/optimization/wave2-full-repo-review-2026-09-26.md).
// Covered findings: R5-3 / W2-13 — a completed/failed/cancelled job must render
// its real status (colour + icon + localized label), never the grey `pending`
// fallback with the raw English status token.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import BatchPage from "@/features/batch/BatchPage"
import { ThemeProvider } from "@/shared/hooks/useTheme"

const mocks = vi.hoisted(() => ({ mutateAsync: vi.fn(), jobStatus: "completed" }))

vi.mock("@/shared/api/hooks", () => ({
  downloadExport: vi.fn(),
  usePresets: () => ({ data: { presets: [] } }),
  useGenomes: () => ({ data: [] }),
  useSubmitBatch: () => ({ mutateAsync: mocks.mutateAsync, isPending: false, isError: false, error: null }),
  useBatchJob: (jobId) => ({
    data: jobId ? {
      status: mocks.jobStatus,
      progress: { percent: 100, message: "Done" },
      batch_summary: { total_rows: 1, successful_rows: 1, failed_rows: 0, total_pairs: 1 },
      result: { rows: [] },
    } : undefined,
  }),
}))

/** Submit a batch job and return the localized status badge element. */
async function renderJobBadge(status, label) {
  mocks.jobStatus = status
  render(
    <ThemeProvider>
      <LanguageProvider initialLang="zh">
        <BatchPage />
      </LanguageProvider>
    </ThemeProvider>,
  )
  fireEvent.click(screen.getByRole("button", { name: "文本输入" }))
  fireEvent.change(screen.getByRole("textbox", { name: "粘贴序列" }), { target: { value: ">seq1\nACGTACGT" } })
  fireEvent.click(screen.getByRole("button", { name: "开始批量设计" }))
  await waitFor(() => expect(mocks.mutateAsync).toHaveBeenCalled())
  return screen.findByText(label)
}

describe("W2-13 batch job status badge", () => {
  beforeEach(() => { mocks.mutateAsync.mockResolvedValue({ job_id: "batch-123456" }) })
  afterEach(() => cleanup())

  it.each([
    ["completed", "完成", "--success-soft"],
    ["failed", "失败", "--danger-soft"],
    ["cancelled", "已取消", "--warn-soft"],
  ])("renders %s with its own %s colour instead of the pending fallback", async (status, label, toneClass) => {
    const badge = await renderJobBadge(status, label)
    console.log(`W2-13 ${status} badge class:`, badge.className)
    expect(badge.className).toContain(toneClass)
    expect(badge.className).not.toContain("bg-muted")
    // The raw English token must no longer be the visible label.
    expect(screen.queryByText(status)).toBeNull()
  })
})
