// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider } from "@/shared/lib/i18n"
import { apiClient } from "@/shared/api/client"
import { NAV_ITEMS } from "@/app/navigation"
import OutwardDesignPage from "./OutwardDesignPage"
const state = vi.hoisted(() => ({ job: {}, cancel: vi.fn(), cancelReset: vi.fn(), cancelError: null }))
vi.mock("@/shared/api/hooks", () => ({ useJob: () => state.job, useGenomes: () => ({ data: [] }), useGenome: () => ({}) }))
vi.mock("@/features/jobs/useJobHistory", () => ({ useCancelJob: () => ({ mutate: state.cancel, reset: state.cancelReset, error: state.cancelError, isPending: false }), isTerminalJobStatus: (s) => ["completed", "failed", "cancelled", "interrupted"].includes(s) }))
function page(sequence = "ACGT".repeat(100), language = "en", client = new QueryClient()) {
  return <QueryClientProvider client={client}><LanguageProvider initialLang={language}><OutwardDesignPage initialSequence={sequence} /></LanguageProvider></QueryClientProvider>
}
function mount(sequence = "ACGT".repeat(100), language = "en") {
  return render(page(sequence, language))
}
beforeEach(() => {
  state.job = {}
  state.cancel.mockReset()
  state.cancelReset.mockReset()
  state.cancelReset.mockImplementation(() => { state.cancelError = null })
  state.cancelError = null
  vi.spyOn(apiClient, "post").mockResolvedValue({ job_id: "j1" })
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })
it("places the independent workspace after the advanced design group", () => { expect(NAV_ITEMS.findIndex((x) => x.id === "outward")).toBe(NAV_ITEMS.findIndex((x) => x.id === "advanced") + 1) })
it("submits a circular deletion and permits cancellation", async () => {
  mount(); fireEvent.click(screen.getByLabelText("I confirm this is circular DNA")); fireEvent.click(screen.getByRole("button", { name: "Design primers" }))
  await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith("/api/v1/cloning/outward-design/jobs", expect.objectContaining({ operation: "delete", start: 0, end: 100, forward_window: 60, reverse_window: 60 }), { signal: expect.any(AbortSignal) }))
  expect(state.cancelReset).toHaveBeenCalled()
  fireEvent.click(await screen.findByRole("button", { name: "Cancel" })); expect(state.cancel).toHaveBeenCalledWith("j1")
})
it("does not combine separate FASTA molecules", async () => {
  mount(">a\nACGT\n>b\nTTAA"); fireEvent.click(screen.getByLabelText("I confirm this is circular DNA")); fireEvent.click(screen.getByRole("button", { name: "Design primers" }))
  expect((await screen.findByRole("alert")).textContent).toContain("multiple FASTA records"); expect(apiClient.post).not.toHaveBeenCalled()
})
it("keeps failed task evidence separate from results", () => {
  state.job = { data: { status: "failed", error: "Engine unavailable", result: { pairs: [] } } }; mount()
  expect(screen.getByRole("alert").textContent).toContain("Engine unavailable"); expect(screen.queryByText(/Retained backbone:/)).toBeNull()
})

it("treats a failed status poll as non-running and offers a retry", async () => {
  const client = new QueryClient()
  const sequence = "ACGT".repeat(100)
  const view = render(page(sequence, "en", client))
  fireEvent.click(screen.getByLabelText("I confirm this is circular DNA"))
  fireEvent.click(screen.getByRole("button", { name: "Design primers" }))
  await screen.findByRole("button", { name: "Cancel" })

  const refetch = vi.fn()
  state.job = { data: undefined, isError: true, error: new Error("404 Not Found"), refetch }
  view.rerender(page(sequence, "en", client))

  // A failing poll is not a running job: the form must unlock again.
  expect(screen.getByLabelText("Circular DNA sequence").closest("fieldset").disabled).toBe(false)
  expect(screen.getByRole("button", { name: "Design primers" }).closest("fieldset").disabled).toBe(false)
  const alert = screen.getByRole("alert")
  expect(alert.textContent).toContain("Could not fetch the task status")
  // The transport error must not masquerade as a finished or failed design.
  expect(screen.queryByText(/Retained backbone:/)).toBeNull()
  expect(screen.queryByText(/Engine/)).toBeNull()

  fireEvent.click(screen.getByRole("button", { name: "Retry status" }))
  expect(refetch).toHaveBeenCalledTimes(1)
})

it("translates the poll failure message into Chinese", () => {
  state.job = { data: undefined, isError: true, error: new Error("404 Not Found"), refetch: vi.fn() }
  mount("ACGT".repeat(100), "zh")
  expect(screen.getByRole("alert").textContent).toContain("无法获取任务状态")
})

it("clears a stale cancel error when a new run starts", async () => {
  state.cancelError = new Error("Cancel failed")
  mount()
  expect(screen.getByRole("alert").textContent).toContain("Cancel failed")

  fireEvent.click(screen.getByLabelText("I confirm this is circular DNA"))
  fireEvent.click(screen.getByRole("button", { name: "Design primers" }))

  await waitFor(() => expect(apiClient.post).toHaveBeenCalled())
  expect(state.cancelReset).toHaveBeenCalled()
  expect(screen.queryByText("Cancel failed")).toBeNull()
})

it("rejects a delete interval past the pasted circle length but allows end == length", async () => {
  const sequence = "ACGT".repeat(10) // 40 bp
  mount(sequence)
  fireEvent.change(screen.getByLabelText("End (excluded)"), { target: { value: "41" } })
  fireEvent.click(screen.getByLabelText("I confirm this is circular DNA"))
  fireEvent.click(screen.getByRole("button", { name: "Design primers" }))

  expect(await screen.findByText(/Delete interval exceeds the circular template length/)).toBeTruthy()
  expect(apiClient.post).not.toHaveBeenCalled()

  fireEvent.change(screen.getByLabelText("End (excluded)"), { target: { value: "40" } })
  fireEvent.click(screen.getByRole("button", { name: "Design primers" }))
  await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith(
    "/api/v1/cloning/outward-design/jobs",
    expect.objectContaining({ operation: "delete", start: 0, end: 40 }),
    { signal: expect.any(AbortSignal) },
  ))
})

it("updates the editor when a new sequence arrives from the shell", () => {  const client = new QueryClient()
  const onSequenceChange = vi.fn()
  const page = (sequence) => <QueryClientProvider client={client}><LanguageProvider initialLang="en"><OutwardDesignPage initialSequence={sequence} onSequenceChange={onSequenceChange} /></LanguageProvider></QueryClientProvider>
  const view = render(page("ACGT"))
  fireEvent.change(screen.getByLabelText("Circular DNA sequence"), { target: { value: "TTAA" } })
  expect(onSequenceChange).toHaveBeenCalledWith("TTAA")
  view.rerender(page("GGCC"))
  expect(screen.getByLabelText("Circular DNA sequence").value).toBe("GGCC")
})

it("honors queue backoff even after editing and only retries on a fresh submission", async () => {
  apiClient.post.mockRejectedValueOnce(Object.assign(new Error("Queue full"), { status: 429, retryAfter: 2 }))
  mount()
  vi.useFakeTimers()
  try {
    fireEvent.click(screen.getByLabelText("I confirm this is circular DNA"))
    const button = screen.getByRole("button", { name: "Design primers" })
    await act(async () => { fireEvent.click(button) })
    expect(screen.getByText("The job queue is busy. Wait 2 seconds before submitting again.")).toBeTruthy()
    expect(button.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText("Start / breakpoint"), { target: { value: "1" } })
    expect(button.disabled).toBe(true)
    await act(async () => { fireEvent.submit(button.closest("form")) })
    expect(apiClient.post).toHaveBeenCalledTimes(1)
    act(() => vi.advanceTimersByTime(2000))
    expect(button.disabled).toBe(false)
    expect(apiClient.post).toHaveBeenCalledTimes(1)
    await act(async () => { fireEvent.click(button) })
    expect(apiClient.post).toHaveBeenCalledTimes(2)
    expect(apiClient.post.mock.calls[1][1].start).toBe(1)
  } finally { cleanup(); vi.useRealTimers() }
})
