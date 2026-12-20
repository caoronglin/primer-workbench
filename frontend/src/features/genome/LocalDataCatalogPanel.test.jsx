// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider } from "@/shared/lib/i18n"
import { apiClient } from "@/shared/api/client"
import LocalDataCatalogPanel from "./LocalDataCatalogPanel"

function mount() {
  return render(<QueryClientProvider client={new QueryClient()}><LanguageProvider initialLang="zh">
    <LocalDataCatalogPanel />
  </LanguageProvider></QueryClientProvider>)
}
beforeEach(() => {
  vi.spyOn(apiClient, "post").mockResolvedValue({ root: "/allowed", counts: { genome: 1 }, files: [{ relative_path: "ref.fa", kind: "genome" }] })
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

async function openPanel() {
  fireEvent.click(screen.getByText("本地数据目录"))
  return screen.findByLabelText("本地数据目录路径")
}

describe("compact local data catalogue", () => {
  it("loads controls on demand and scans only after explicit submission", async () => {
    mount()
    expect(screen.queryByRole("textbox")).toBeNull()
    expect(apiClient.post).not.toHaveBeenCalled()
    fireEvent.change(await openPanel(), { target: { value: "/allowed" } })
    fireEvent.click(screen.getByRole("button", { name: "读取目录" }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith("/api/v1/local-data/catalog",
      { directory: "/allowed" }, { signal: expect.any(AbortSignal) }))
    expect(await screen.findByText("ref.fa")).toBeTruthy()
  })
  it("sends an empty directory as an empty string, never a literal null", async () => {
    // The request schema is `str | None`; an explicit null is rejected by
    // pydantic with 422, so the pre-filled path scan used to always fail.
    mount()
    await openPanel()
    fireEvent.click(screen.getByRole("button", { name: "读取目录" }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith("/api/v1/local-data/catalog",
      { directory: "" }, { signal: expect.any(AbortSignal) }))
    expect(await screen.findByText("ref.fa")).toBeTruthy()
  })

  it("reports scan failures next to the input", async () => {
    apiClient.post.mockRejectedValue(new Error("outside the configured root"))
    mount()
    await openPanel()
    fireEvent.click(screen.getByRole("button", { name: "读取目录" }))
    expect((await screen.findByRole("alert")).textContent).toContain("outside the configured root")
  })
  it("aborts an outstanding request on unmount", async () => {
    apiClient.post.mockImplementation(() => new Promise(() => {}))
    const view = mount()
    await openPanel()
    fireEvent.click(screen.getByRole("button", { name: "读取目录" }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalled())
    const signal = apiClient.post.mock.calls[0][2].signal
    view.unmount()
    expect(signal.aborted).toBe(true)
  })
})
