// @vitest-environment jsdom
// Regression tests for the destructive chunked-genome-upload cleanup.
//
// Before this fix `uploadGenomeInChunks` deleted the whole upload session on
// ANY failure, so one transient 500 / network blip discarded every staged
// chunk (the server rmtree's the upload directory) and a 4 GiB upload had to
// start over. The contract now is:
//   * abort (AbortError / signal.aborted)  -> explicit user cancel -> DELETE
//   * transient failure (network / 5xx / 429) -> retry a bounded number of
//     times, then fail WITHOUT deleting so the staged chunks survive
//   * semantic 4xx (400/413/422) -> fail immediately WITHOUT deleting
//   * /complete -> report an indeterminate "validating/indexing" stage first
import { afterEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { ApiError, apiClient } from "./client"
import { CHUNK_UPLOAD_MAX_ATTEMPTS, uploadGenomeInChunks } from "./hooks"
import { LanguageProvider, STRINGS } from "@/shared/lib/i18n"
import GenomeWorkspace from "@/features/genome/GenomeWorkspace"

// The workspace is rendered with every genome query stubbed; only
// `useUploadGenome` is driven so the real progress-panel wiring is exercised.
// `hk.indexJob` drives the tracked finalize+index job (`useJob`).
const hk = vi.hoisted(() => ({ uploadMutation: null, indexJob: null }))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null, refetch: vi.fn() })
  const mutation = () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false, isError: false, error: null })
  return {
    ...actual,
    useUploadGenome: () => hk.uploadMutation || mutation(),
    useGenome: () => query(null),
    useGenomes: () => query([]),
    useReferenceResources: () => query([]),
    useInstallReferenceResource: mutation,
    useLocalDataCatalog: mutation,
    useUploadGenomeSupportingFiles: mutation,
    useRenameGenome: mutation,
    useJob: () => query(hk.indexJob),
  }
})

vi.mock("@/features/jobs/useJobHistory", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useCancelJob: () => ({ mutate: vi.fn(), isPending: false }) }
})

function newQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
}

// One element tree so a test can re-render with a changed job snapshot while
// keeping the workspace's own state (the query client is reused on purpose).
function workspaceTree(queryClient = newQueryClient()) {
  return (
    <QueryClientProvider client={queryClient}>
      <LanguageProvider initialLang="en">
        <GenomeWorkspace />
      </LanguageProvider>
    </QueryClientProvider>
  )
}

function renderWorkspace() {
  return render(workspaceTree())
}

/** The genome `<input type="file">` of the reference upload panel. */
function genomeInput(container) {
  const input = [...container.querySelectorAll('input[type="file"]')]
    .find((candidate) => (candidate.getAttribute("accept") || "").includes(".fasta"))
  expect(input).toBeTruthy()
  return input
}

const ASYNC_FINALIZE_JOB = { job_id: "job-1", status: "pending", upload_id: "upload-1", phase: "finalizing" }

const UPLOAD_ID = "upload-1"
const CHUNK_SIZE = 6
// 11 bytes with a 6 byte chunk size => exactly two chunks (0 and 1).
const FILE_BODY = ">c\nACGTACGT"

function genomeFile() {
  return new File([FILE_BODY], "reference.fa", { type: "text/plain" })
}

function chunkIndexFromUrl(url) {
  return Number(new URL(url, "http://localhost").searchParams.get("chunk_index"))
}

/**
 * Mock the three apiClient entry points used by the chunked upload.
 * `chunkHandler({ chunkIndex, attempt })` decides the outcome of each chunk
 * POST attempt (attempt is 1-based per chunk index).
 */
function mockUploadApi(chunkHandler = () => ({})) {
  const postForm = vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: UPLOAD_ID, chunk_size: CHUNK_SIZE })
  const chunkCalls = []
  const completeCalls = []
  const post = vi.spyOn(apiClient, "post").mockImplementation(async (url) => {
    if (url.endsWith("/complete")) {
      completeCalls.push(url)
      // The asynchronous contract: /complete answers 202 with the finalize+index
      // job, and the genome id only exists once that job reports completed.
      return { job_id: "job-1", status: "pending", upload_id: UPLOAD_ID, phase: "finalizing" }
    }
    const chunkIndex = chunkIndexFromUrl(url)
    chunkCalls.push(chunkIndex)
    const attempt = chunkCalls.filter((index) => index === chunkIndex).length
    return chunkHandler({ chunkIndex, attempt })
  })
  const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
  return { postForm, post, remove, chunkCalls, completeCalls }
}

describe("uploadGenomeInChunks retry and cleanup policy", () => {
  afterEach(() => vi.restoreAllMocks())

  it("retries one transient 500 chunk, keeps staged chunks, and reaches 100%", async () => {
    vi.spyOn(Math, "random").mockReturnValue(0)
    const { post, remove, chunkCalls, completeCalls } = mockUploadApi(({ chunkIndex, attempt }) => {
      if (chunkIndex === 1 && attempt === 1) throw new ApiError("upstream boom", 500)
      return { ok: true }
    })
    const events = []

    const result = await uploadGenomeInChunks({ file: genomeFile(), uploadProgress: (event) => events.push(event) })

    // /complete is asynchronous: it hands back the finalize+index job, and it
    // provably cannot hand back a genome id because none is published yet.
    expect(result).toMatchObject({
      job_id: "job-1",
      upload_id: UPLOAD_ID,
      phase: "finalizing",
      recovered: false,
      genome_id: null,
    })
    // chunk 0, chunk 1 (500), chunk 1 (retry), /complete
    expect(post).toHaveBeenCalledTimes(4)
    expect(chunkCalls).toEqual([0, 1, 1])
    expect(completeCalls).toHaveLength(1)
    expect(remove).not.toHaveBeenCalled()
    // The retry must not reset progress to 0: chunk 0's 6/11 bytes are kept (55%).
    const retryEventIndex = events.findIndex((event) => event.retrying)
    expect(events[retryEventIndex]).toMatchObject({
      percent: 55,
      attempt: 2,
      maxAttempts: CHUNK_UPLOAD_MAX_ATTEMPTS,
      chunkIndex: 2,
      chunkCount: 2,
    })
    // The progress object is merged into previous UI state, so the retry hint
    // must be cleared once the retry succeeds instead of sticking on screen.
    expect(events.slice(retryEventIndex + 1).every((event) => event.retrying === false)).toBe(true)
    expect(events.at(-1)).toMatchObject({ percent: 100, loaded: 11, total: 11, phase: "finalizing" })
  })

  it("keeps staged chunks and reports a retryable failure when a chunk keeps failing", async () => {
    vi.spyOn(Math, "random").mockReturnValue(0)
    const { remove, chunkCalls, completeCalls } = mockUploadApi(({ chunkIndex }) => {
      if (chunkIndex === 1) throw new ApiError("upstream boom", 500)
      return { ok: true }
    })

    // Match the facts a user needs -- which chunk, and why -- rather than the
    // exact wording, which is asserted separately below.
    await expect(uploadGenomeInChunks({ file: genomeFile() })).rejects.toThrow(
      /chunk 2 of 2 failed.*upstream boom/i,
    )

    // Only the retryable chunk is retried, and never more than the budget.
    expect(chunkCalls).toEqual([0, 1, 1, 1])
    expect(completeCalls).toHaveLength(0)
    expect(remove).not.toHaveBeenCalled()
  })

  it("does not promise a free retry, because a new upload allocates a new id", async () => {
    vi.spyOn(Math, "random").mockReturnValue(0)
    mockUploadApi(({ chunkIndex }) => {
      if (chunkIndex === 1) throw new ApiError("upstream boom", 500)
      return { ok: true }
    })

    const error = await uploadGenomeInChunks({ file: genomeFile() }).catch((e) => e)

    // Retries inside one upload do reuse the id and byte range, so the copy may
    // say chunks are kept. It must not say restarting is free: a fresh
    // `POST /api/v1/uploads` mints a new id and nothing is resumed.
    expect(error.message).not.toMatch(/without transferring them again/i)
  })

  it("keeps the localized English copy truthful too", () => {
    const en = STRINGS["upload.chunkFailed"]?.en ?? ""

    expect(en).not.toMatch(/without transferring them again/i)
  })

  it("deletes the upload session exactly once when the user aborts", async () => {
    const controller = new AbortController()
    const { remove } = mockUploadApi(() => {
      controller.abort()
      const error = new Error("Aborted")
      error.name = "AbortError"
      throw error
    })

    let caught = null
    try {
      await uploadGenomeInChunks({ file: genomeFile(), signal: controller.signal })
    } catch (error) {
      caught = error
    }

    expect(caught?.name).toBe("AbortError")
    expect(remove).toHaveBeenCalledTimes(1)
    expect(remove).toHaveBeenCalledWith(`/api/v1/uploads/${UPLOAD_ID}`)
  })

  it("does not retry a semantic 4xx rejection and does not delete staged chunks", async () => {
    const { remove, chunkCalls, completeCalls } = mockUploadApi(({ chunkIndex }) => {
      if (chunkIndex === 1) throw new ApiError("payload too large", 422)
      return { ok: true }
    })
    const messages = {
      chunkFailed: (index, count, detail) => `分片 ${index}/${count} 上传失败：${detail}；已上传的分片不会丢失。`,
    }

    await expect(uploadGenomeInChunks({ file: genomeFile(), messages })).rejects.toThrow(
      /分片 2\/2 上传失败：payload too large；已上传的分片不会丢失。/,
    )

    // A single attempt for the failing chunk: no retry for 422.
    expect(chunkCalls).toEqual([0, 1])
    expect(completeCalls).toHaveLength(0)
    expect(remove).not.toHaveBeenCalled()
  })

  it("reports the finalizing stage while /complete is still running", async () => {
    const events = []
    vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: UPLOAD_ID, chunk_size: CHUNK_SIZE })
    vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
    let sawFinalizingBeforeComplete = false
    vi.spyOn(apiClient, "post").mockImplementation(async (url) => {
      if (url.endsWith("/complete")) {
        sawFinalizingBeforeComplete = events.some((event) => event.phase === "finalizing")
        // A repeated /complete for an upload an earlier request already
        // finalized answers 200 with the finished genome instead of a job.
        return { genome_id: "genome-1", upload_id: UPLOAD_ID, phase: "finalized", recovered: true }
      }
      return {}
    })

    const result = await uploadGenomeInChunks({ file: genomeFile(), uploadProgress: (event) => events.push(event) })

    expect(result).toMatchObject({ genome_id: "genome-1", phase: "finalized", recovered: true, job_id: null })
    expect(sawFinalizingBeforeComplete).toBe(true)
    expect(events.at(-1)).toMatchObject({ phase: "finalizing", percent: 100, loaded: 11, total: 11 })
  })

  it("ships the new upload/finalize copy in both languages", () => {
    for (const key of [
      "upload.chunkRetrying",
      "upload.chunkFailed",
      "genome.finalizing",
      "genome.indexing",
      "genome.jobBackgroundHint",
      "genome.finalizeInvalidFasta",
      "genome.finalizeChunksMissing",
      "genome.finalizeSizeExceeded",
      "genome.finalizeSizeMismatch",
      "genome.finalizeHashMismatch",
      "genome.finalizeUploadGone",
    ]) {
      expect(STRINGS[key]?.zh, `${key}.zh`).toBeTruthy()
      expect(STRINGS[key]?.en, `${key}.en`).toBeTruthy()
      expect(STRINGS[key].zh).not.toBe(STRINGS[key].en)
    }
  })
})

describe("GenomeWorkspace upload stage wiring", () => {
  afterEach(() => {
    cleanup()
    hk.uploadMutation = null
    hk.indexJob = null
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  it("surfaces an indeterminate validating/indexing stage instead of looking stuck", async () => {
    const captured = {}
    hk.uploadMutation = {
      isPending: true,
      mutateAsync: vi.fn(({ uploadProgress }) => {
        captured.uploadProgress = uploadProgress
        return new Promise(() => {})
      }),
    }
    const { container } = renderWorkspace()

    fireEvent.change(genomeInput(container), { target: { files: [new File([FILE_BODY], "reference.fa", { type: "text/plain" })] } })
    await waitFor(() => expect(captured.uploadProgress).toBeTruthy())

    act(() => captured.uploadProgress({ loaded: 11, total: 11, percent: 100, phase: "finalizing" }))

    expect(screen.getByText(STRINGS["genome.finalizing"].en)).toBeTruthy()
    // Indeterminate: no fabricated percentage while the server validates.
    const bars = screen.getAllByRole("progressbar")
    expect(bars.some((bar) => bar.getAttribute("aria-valuenow") == null)).toBe(true)
  })

  it("tracks the 202 finalize job and adopts the genome id its result reports", async () => {
    const queryClient = newQueryClient()
    hk.uploadMutation = {
      isPending: false,
      mutateAsync: vi.fn().mockResolvedValue({ ...ASYNC_FINALIZE_JOB, genome_id: null, recovered: false }),
    }
    const view = render(workspaceTree(queryClient))

    fireEvent.change(genomeInput(view.container), { target: { files: [new File([FILE_BODY], "reference.fa", { type: "text/plain" })] } })

    // 202: the job exists, so the panel reports the server-side validate/store
    // stage even though the genome id is still unknown.
    await waitFor(() => expect(screen.getByText(STRINGS["genome.finalizing"].en)).toBeTruthy())
    expect(screen.getByText(STRINGS["genome.jobBackgroundHint"].en)).toBeTruthy()

    // The tracked job moves on to indexing: the stage label follows it and the
    // bar becomes determinate at the job's own reported percent.
    act(() => { hk.indexJob = { status: "running", progress: { percent: 60, stage: "indexing", message: "Upload finalized; indexing genome..." } } })
    view.rerender(workspaceTree(queryClient))

    await waitFor(() => expect(screen.getByText(STRINGS["genome.indexing"].en)).toBeTruthy())
    expect(screen.getAllByRole("progressbar").some((bar) => bar.getAttribute("aria-valuenow") === "60")).toBe(true)

    // Terminal state: the genome id is only published here, so the workspace
    // must take it from the job result (the upload response could not carry it).
    act(() => { hk.indexJob = { status: "completed", progress: { percent: 100, stage: "indexing" }, result: { genome_id: "genome-from-job" } } })
    view.rerender(workspaceTree(queryClient))

    await waitFor(() => expect(screen.getByText(STRINGS["genome.indexedReady"].en)).toBeTruthy())
    expect(window.localStorage.getItem("primer3-current-genome")).toBe("genome-from-job")
    expect(screen.queryByText(STRINGS["genome.finalizing"].en)).toBeNull()
    expect(screen.queryByText(STRINGS["genome.indexing"].en)).toBeNull()
  })

  it("reports a failed finalize job with readable copy and keeps the staged upload", async () => {
    const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
    const queryClient = newQueryClient()
    hk.uploadMutation = {
      isPending: false,
      mutateAsync: vi.fn().mockResolvedValue({ ...ASYNC_FINALIZE_JOB, genome_id: null, recovered: false }),
    }
    const view = render(workspaceTree(queryClient))

    fireEvent.change(genomeInput(view.container), { target: { files: [new File([FILE_BODY], "reference.fa", { type: "text/plain" })] } })
    await waitFor(() => expect(screen.getByText(STRINGS["genome.finalizing"].en)).toBeTruthy())

    act(() => {
      hk.indexJob = { status: "failed", error: "validation_error: invalid nucleotide '?' at line 4", progress: { percent: 10, stage: "finalizing" } }
    })
    view.rerender(workspaceTree(queryClient))

    // The error_code is mapped to friendly copy and the server's own detail is
    // preserved, so the user can see which nucleotide failed.
    await waitFor(() => expect(screen.getByText(new RegExp(STRINGS["genome.finalizeInvalidFasta"].en))).toBeTruthy())
    expect(screen.getByText(/invalid nucleotide '\?' at line 4/)).toBeTruthy()
    // Retryable: a failed finalize must not release the staged chunks, only an
    // explicit user cancellation does that.
    expect(remove).not.toHaveBeenCalled()
    expect(screen.queryByText(STRINGS["genome.finalizing"].en)).toBeNull()
  })

  it("adopts the genome of a recovered 200 without tracking any job", async () => {
    const queryClient = newQueryClient()
    hk.uploadMutation = {
      isPending: false,
      mutateAsync: vi.fn().mockResolvedValue({
        genome_id: "genome-already-done",
        upload_id: UPLOAD_ID,
        phase: "finalized",
        recovered: true,
        job_id: null,
      }),
    }
    const view = render(workspaceTree(queryClient))

    fireEvent.change(genomeInput(view.container), { target: { files: [new File([FILE_BODY], "reference.fa", { type: "text/plain" })] } })

    await waitFor(() => expect(screen.getByText(STRINGS["genome.indexedReady"].en)).toBeTruthy())
    expect(window.localStorage.getItem("primer3-current-genome")).toBe("genome-already-done")
    // No job to poll: the finalize stage must never appear.
    expect(screen.queryByText(STRINGS["genome.finalizing"].en)).toBeNull()
    expect(screen.queryByText(STRINGS["genome.jobBackgroundHint"].en)).toBeNull()
  })

  it("keeps the retry hint visible while a chunk is being retried", async () => {
    const captured = {}
    hk.uploadMutation = {
      isPending: true,
      mutateAsync: vi.fn(({ uploadProgress }) => {
        captured.uploadProgress = uploadProgress
        return new Promise(() => {})
      }),
    }
    const { container } = renderWorkspace()
    fireEvent.change(genomeInput(container), { target: { files: [new File([FILE_BODY], "reference.fa", { type: "text/plain" })] } })
    await waitFor(() => expect(captured.uploadProgress).toBeTruthy())

    act(() => captured.uploadProgress({ loaded: 6, total: 11, percent: 55, retrying: true, attempt: 2, maxAttempts: 3, chunkIndex: 2, chunkCount: 2 }))

    expect(screen.getByText("Chunk 2/2 failed; retrying (attempt 2/3)…")).toBeTruthy()
  })
})
