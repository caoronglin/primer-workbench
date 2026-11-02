// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider } from "@/shared/lib/i18n"
import { apiClient } from "@/shared/api/client"
import GeneCdsExtractor from "./GeneCdsExtractor"

const state = vi.hoisted(() => ({ job: {}, cancel: vi.fn(), cancelReset: vi.fn(), cancelError: null }))
vi.mock("@/shared/api/hooks", () => ({ useJob: () => state.job }))
vi.mock("@/features/jobs/useJobHistory", () => ({ useCancelJob: () => ({ mutate: state.cancel, reset: state.cancelReset, error: state.cancelError, isPending: false }) }))

function ui(props = {}, language = "en") {
  const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return <QueryClientProvider client={queryClient}><LanguageProvider initialLang={language}>
    <GeneCdsExtractor genomeId="reference" hasAnnotation {...props} />
  </LanguageProvider></QueryClientProvider>
}

function mount(props = {}, language = "en") {
  return render(ui(props, language))
}

beforeEach(() => {
  state.job = {}
  state.cancel.mockReset()
  state.cancelReset.mockReset()
  state.cancelReset.mockImplementation(() => { state.cancelError = null })
  state.cancelError = null
  vi.spyOn(apiClient, "post").mockResolvedValue({ job_id: "j1", status: "queued" })
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:cds"), revokeObjectURL: vi.fn() }))
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe("Gene ID CDS extraction", () => {
  it("submits the exact gene ID and defaults to longest CDS, then permits cancellation", async () => {
    mount()
    fireEvent.change(screen.getByLabelText("Gene ID (exact match)"), { target: { value: "g1" } })
    fireEvent.click(screen.getByRole("button", { name: "Extract CDS" }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith(
      "/api/v1/genomes/reference/cds/extract", { gene_id: "g1" }, { signal: expect.any(AbortSignal) },
    ))
    await screen.findByRole("status")
    expect(state.cancelReset).toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }))
    expect(state.cancel).toHaveBeenCalledWith("j1")
  })

  it("treats a failed status poll as non-running and offers a retry", async () => {
    const view = mount()
    fireEvent.change(screen.getByLabelText("Gene ID (exact match)"), { target: { value: "g1" } })
    fireEvent.click(screen.getByRole("button", { name: "Extract CDS" }))
    await screen.findByRole("button", { name: "Cancel" })

    const refetch = vi.fn()
    state.job = { data: undefined, isError: true, error: new Error("404 Not Found"), refetch }
    view.rerender(ui())

    expect(screen.getByLabelText("Gene ID (exact match)").disabled).toBe(false)
    expect(screen.getByRole("button", { name: "Extract CDS" }).disabled).toBe(false)
    expect(screen.getByRole("alert").textContent).toContain("Could not fetch the task status")
    // An unreachable poll must not fabricate a completed or failed result.
    expect(screen.queryByLabelText("Extracted CDS FASTA")).toBeNull()
    expect(screen.queryByText(/No matching CDS/)).toBeNull()

    fireEvent.click(screen.getByRole("button", { name: "Retry status" }))
    expect(refetch).toHaveBeenCalledTimes(1)
  })

  it("translates the poll failure message into Chinese", () => {
    state.job = { data: undefined, isError: true, error: new Error("404 Not Found"), refetch: vi.fn() }
    mount({}, "zh")
    expect(screen.getByRole("alert").textContent).toContain("无法获取任务状态")
  })

  it("clears a stale cancel error when a new extraction starts", () => {
    state.cancelError = new Error("Cancel failed")
    mount()
    expect(screen.getByRole("alert").textContent).toContain("Cancel failed")

    fireEvent.change(screen.getByLabelText("Gene ID (exact match)"), { target: { value: "g1" } })
    expect(state.cancelReset).toHaveBeenCalled()
    expect(screen.queryByText("Cancel failed")).toBeNull()
  })

  it("can explicitly choose a transcript", async () => {
    mount()
    expect(screen.queryByRole("textbox", { name: "Transcript ID (optional)" })).toBeNull()
    fireEvent.click(screen.getByText("Transcript: Longest CDS by default"))
    await screen.findByLabelText("Transcript ID (optional)")
    fireEvent.change(screen.getByLabelText("Gene ID (exact match)"), { target: { value: "g1" } })
    fireEvent.change(await screen.findByLabelText("Transcript ID (optional)"), { target: { value: "t2" } })
    fireEvent.click(screen.getByRole("button", { name: "Extract CDS" }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith(expect.any(String),
      { gene_id: "g1", transcript_id: "t2" }, expect.any(Object)))
  })

  it("requires annotation and has Chinese labels", () => {
    mount({ hasAnnotation: false }, "zh")
    expect(screen.getByRole("button", { name: "提取 CDS" }).disabled).toBe(true)
    expect(screen.getByText("请先为当前参考上传包含 CDS 的 GFF3/GTF 注释。")).toBeTruthy()
  })

  it("renders FASTA, transcript metadata and a downloadable file on completion", async () => {
    state.job = { data: { status: "completed", result: {
      transcript_id: "t1", transcript_count: 2, length: 3, strand: "-", seqid: "chr1",
      selection: "longest_cds", fasta: ">t1\nATG\n", segments: [{ start: 1, end: 3, phase: 0 }],
    } } }
    const view = mount()
    expect(screen.getByLabelText("Extracted CDS FASTA").value).toBe(">t1\nATG\n")
    expect(screen.getByLabelText("Extracted CDS FASTA").wrap).toBe("off")
    expect(screen.getByText(/compared 2 coding transcripts/)).toBeTruthy()
    expect(screen.queryByText(/CDS segments \(1-based/)).toBeNull()
    fireEvent.click(screen.getByText("Segments and extraction details"))
    expect(await screen.findByText(/phase 0/)).toBeTruthy()
    await waitFor(() => expect(screen.getByRole("link", { name: "Download" }).download).toBe("t1.cds.fasta"))
    view.unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:cds")
  })

  it("keeps failed jobs distinct from sequence results", () => {
    state.job = { data: { status: "failed", error: "No matching CDS" } }
    mount()
    expect(screen.getByRole("alert").textContent).toContain("No matching CDS")
    expect(screen.queryByLabelText("Extracted CDS FASTA")).toBeNull()
  })

  it("aborts an outstanding submission on unmount", async () => {
    apiClient.post.mockImplementation(() => new Promise(() => {}))
    const view = mount()
    fireEvent.change(screen.getByLabelText("Gene ID (exact match)"), { target: { value: "g1" } })
    fireEvent.click(screen.getByRole("button", { name: "Extract CDS" }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalled())
    const signal = apiClient.post.mock.calls[0][2].signal
    view.unmount()
    expect(signal.aborted).toBe(true)
  })
})
