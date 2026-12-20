// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { ApiError, apiClient } from "./client"
import {
  useAnalyzeSequence,
  useDesignPrimers,
  useEngineInfo,
  useFilterSequence,
  useGenomeFeatures,
  useGenome,
  useGenomes,
  useSaveSynthesisTemplate,
  useReferenceResources,
  useJob,
  usePresets,
  useReverseComplement,
  useThermoCheck,
  uploadGenomeInChunks,
  useUploadGenomeSupportingFiles,
  normalizeGenomeUploadResult,
  genomeJobErrorKey,
  genomeJobErrorMessage,
  getExportUrl,
} from "./hooks"

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  })
}

function createWrapper(queryClient) {
  return function QueryWrapper({ children }) {
    return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  }
}

describe("shared API hooks", () => {
  it("invalidates a prewarmed library only after synthesis save succeeds", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
    client.setQueryData(["genomes"], [{ genome_id: "old" }])
    client.setQueryData(["presets"], [{ name: "unchanged" }])
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ genome_id: "new", name: "derived" })
    const { result, unmount } = renderHook(() => useSaveSynthesisTemplate(), { wrapper: createWrapper(client) })
    await act(async () => { await result.current.mutateAsync({ jobId: "job-1", name: "derived" }) })
    expect(post).toHaveBeenCalledWith("/api/v1/synthesis/jobs/job-1/save-template", { name: "derived" })
    expect(client.getQueryState(["genomes"]).isInvalidated).toBe(true)
    expect(client.getQueryState(["presets"]).isInvalidated).toBe(false)
    unmount()
    client.clear()
  })

  it("preserves a prewarmed library when synthesis save fails", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
    const old = [{ genome_id: "old" }]
    client.setQueryData(["genomes"], old)
    vi.spyOn(apiClient, "post").mockRejectedValue(new Error("save failed"))
    const { result, unmount } = renderHook(() => useSaveSynthesisTemplate(), { wrapper: createWrapper(client) })
    await act(async () => { await expect(result.current.mutateAsync({ jobId: "job-1", name: "derived" })).rejects.toThrow("save failed") })
    expect(client.getQueryState(["genomes"]).isInvalidated).toBe(false)
    expect(client.getQueryData(["genomes"])).toEqual(old)
    unmount()
    client.clear()
  })

  afterEach(() => vi.restoreAllMocks())

  it("keeps staged genome chunks when a chunk fails without a user abort", async () => {
    const postForm = vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: "upload-1", chunk_size: 6 })
    const post = vi.spyOn(apiClient, "post")
      .mockResolvedValueOnce({ chunks: [0] })
      .mockRejectedValueOnce(new Error("chunk failed"))
    const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
    const file = new File([">chr1\nACGT"], "reference.fa", { type: "text/plain" })

    await expect(uploadGenomeInChunks({ file })).rejects.toThrow("chunk failed")

    expect(postForm).toHaveBeenCalledOnce()
    expect(post).toHaveBeenCalledTimes(2)
    // Only an explicit user abort may DELETE the upload session; a transient
    // failure keeps every staged chunk. Cancellation cleanup is covered by
    // uploadRetry.review.test.jsx.
    expect(remove).not.toHaveBeenCalled()
  })

  it("releases staged genome chunks when the user aborts the upload", async () => {
    const controller = new AbortController()
    vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: "upload-1", chunk_size: 6 })
    vi.spyOn(apiClient, "post").mockRejectedValueOnce(Object.assign(new Error("Aborted"), { name: "AbortError" }))
    const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
    const file = new File([">chr1\nACGT"], "reference.fa", { type: "text/plain" })

    controller.abort()
    await expect(uploadGenomeInChunks({ file, signal: controller.signal })).rejects.toMatchObject({ name: "AbortError" })

    expect(remove).toHaveBeenCalledOnce()
    expect(remove).toHaveBeenCalledWith("/api/v1/uploads/upload-1")
  })

  it("requests one paginated library page and returns the server total", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ genomes: [{ genome_id: "g1" }], total: 123, limit: 50, offset: 100 })
    const client = createQueryClient()
    const { result } = renderHook(
      () => useGenomes({ limit: 50, offset: 100, q: "maize", source: "reference" }),
      { wrapper: createWrapper(client) },
    )
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(get).toHaveBeenCalledWith(
      "/api/v1/genomes?limit=50&offset=100&q=maize&source=reference",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    )
    expect(result.current.data).toEqual({ genomes: [{ genome_id: "g1" }], total: 123 })
    client.clear()
  })

  it.each([
    ["genomes", useGenomes, "/api/v1/genomes?view=summary"],
    ["resources", useReferenceResources, "/api/v1/genome/resources"],
  ])("cancels the %s library request when its observer unmounts", async (_name, hook, url) => {
    const get = vi.spyOn(apiClient, "get").mockImplementation(() => new Promise(() => {}))
    const queryClient = createQueryClient()
    const { unmount } = renderHook(hook, { wrapper: createWrapper(queryClient) })
    await waitFor(() => expect(get).toHaveBeenCalledWith(url, expect.objectContaining({ signal: expect.any(AbortSignal) })))
    const signal = get.mock.calls[0][1].signal
    expect(signal.aborted).toBe(false)
    unmount()
    expect(signal.aborted).toBe(true)
    queryClient.clear()
  })

  it("cancels the old detail request when the selected genome changes", async () => {
    const get = vi.spyOn(apiClient, "get").mockImplementation(() => new Promise(() => {}))
    const queryClient = createQueryClient()
    const { rerender, unmount } = renderHook(({ id }) => useGenome(id), {
      initialProps: { id: "g0" }, wrapper: createWrapper(queryClient),
    })
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1))
    const oldSignal = get.mock.calls[0][1].signal
    rerender({ id: "g5" })
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2))
    expect(oldSignal.aborted).toBe(true)
    expect(get.mock.calls[1][0]).toBe("/api/v1/genomes/g5")
    expect(get.mock.calls[1][1].signal.aborted).toBe(false)
    unmount()
    expect(get.mock.calls[1][1].signal.aborted).toBe(true)
    queryClient.clear()
  })

  it("uses canonical v1 paths for engine and preset queries", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({})
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { unmount } = renderHook(() => {
      useEngineInfo()
      usePresets()
    }, { wrapper })

    await waitFor(() => expect(get).toHaveBeenCalledTimes(2))
    expect(get).toHaveBeenCalledWith("/api/v1/engine")
    expect(get).toHaveBeenCalledWith("/api/v1/presets")

    unmount()
    queryClient.clear()
  })

  it("uses canonical v1 paths for sequence, design, and thermo mutations", async () => {
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({})
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { result, unmount } = renderHook(() => ({
      analyze: useAnalyzeSequence(),
      filter: useFilterSequence(),
      reverseComplement: useReverseComplement(),
      design: useDesignPrimers(),
      thermo: useThermoCheck(),
    }), { wrapper })
    const designPayload = { sequence: "ACGTACGT", num_return: 2 }
    const thermoPayload = { sequence: "ACGTACGT" }

    await act(async () => {
      await result.current.analyze.mutateAsync({ sequence: "ACGT", windowSize: 10 })
      await result.current.filter.mutateAsync("ACGT-X")
      await result.current.reverseComplement.mutateAsync("ACGT")
      await result.current.design.mutateAsync(designPayload)
      await result.current.thermo.mutateAsync(thermoPayload)
    })

    expect(post).toHaveBeenNthCalledWith(1, "/api/v1/sequence/analyze", { sequence: "ACGT", window_size: 10 })
    expect(post).toHaveBeenNthCalledWith(2, "/api/v1/sequence/filter", { sequence: "ACGT-X" })
    expect(post).toHaveBeenNthCalledWith(3, "/api/v1/sequence/reverse-complement", { sequence: "ACGT" })
    expect(post).toHaveBeenNthCalledWith(4, "/api/v1/design", designPayload)
    expect(post).toHaveBeenNthCalledWith(5, "/api/v1/thermo", thermoPayload)

    unmount()
    queryClient.clear()
  })

  it("requests annotations for the selected chromosome", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ items: [], total: 0 })
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { unmount } = renderHook(() => useGenomeFeatures("genome-1", { page: 1, pageSize: 100, featureType: "cds", seqid: "chr7", start: 4500, end: 5500 }), { wrapper })

    await waitFor(() => expect(get).toHaveBeenCalledWith("/api/v1/genomes/genome-1/features?page=1&page_size=100&type=cds&seqid=chr7&start=4500&end=5500", expect.objectContaining({ signal: expect.any(AbortSignal) })))

    unmount()
    queryClient.clear()
  })

  it("requests parent closure for annotation context", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ items: [], total: 0 })
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { unmount } = renderHook(() => useGenomeFeatures("genome-1", {
      page: 1, pageSize: 500, seqid: "chr1", start: 1000, end: 2000, track: "reference", includeAncestors: true,
    }), { wrapper })

    await waitFor(() => expect(get).toHaveBeenCalledWith("/api/v1/genomes/genome-1/features?page=1&page_size=500&seqid=chr1&start=1000&end=2000&track=reference&include_ancestors=true", expect.objectContaining({ signal: expect.any(AbortSignal) })))

    unmount()
    queryClient.clear()
  })

  it("uploads repeat annotations in a separate multipart field", async () => {
    const postForm = vi.spyOn(apiClient, "postForm").mockResolvedValue({})
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { result, unmount } = renderHook(() => useUploadGenomeSupportingFiles(), { wrapper })
    const repeatAnnotation = new File(["chr1\t0\t100\tTE1\n"], "te.bed", { type: "text/plain" })

    await act(async () => {
      await result.current.mutateAsync({ genomeId: "genome-1", repeatAnnotation, repeatAnnotationType: "bed" })
    })

    expect(postForm).toHaveBeenCalledOnce()
    const [url, body] = postForm.mock.calls[0]
    expect(url).toBe("/api/v1/genomes/genome-1/supporting-files")
    expect(body.get("repeat_annotation")).toBe(repeatAnnotation)
    expect(body.get("repeat_annotation_type")).toBe("bed")
    expect(body.get("annotation")).toBeNull()

    unmount()
    queryClient.clear()
  })

  it("requests the independent repeat annotation track", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ items: [], total: 0 })
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { unmount } = renderHook(() => useGenomeFeatures("genome-1", {
      page: 1, pageSize: 500, seqid: "chr1", start: 1000, end: 2000, track: "repeat",
    }), { wrapper })

    await waitFor(() => expect(get).toHaveBeenCalledWith("/api/v1/genomes/genome-1/features?page=1&page_size=500&seqid=chr1&start=1000&end=2000&track=repeat", expect.objectContaining({ signal: expect.any(AbortSignal) })))

    unmount()
    queryClient.clear()
  })

  it.each(["completed", "succeeded", "failed", "cancelled", "interrupted"])(
    "stops polling for terminal job status %s",
    async (status) => {
      const get = vi.spyOn(apiClient, "get").mockResolvedValue({ status })
      const queryClient = createQueryClient()
      const wrapper = createWrapper(queryClient)
      const { result, unmount } = renderHook(() => useJob("terminal-job"), { wrapper })

      await waitFor(() => expect(result.current.data?.status).toBe(status))
      const query = queryClient.getQueryCache().find({ queryKey: ["jobs", "terminal-job"] })
      expect(query?.options.refetchInterval(query)).toBe(false)
      expect(get).toHaveBeenCalledTimes(1)

      unmount()
      queryClient.clear()
    },
  )

  it("aborts the previous job request when the job id changes and on unmount", async () => {
    const signals = []
    vi.spyOn(apiClient, "get").mockImplementation((_url, options = {}) => {
      signals.push(options.signal)
      return new Promise(() => {})
    })
    const queryClient = createQueryClient()
    const wrapper = createWrapper(queryClient)
    const { rerender, unmount } = renderHook(
      ({ jobId }) => useJob(jobId),
      { initialProps: { jobId: "job-1" }, wrapper },
    )

    await waitFor(() => expect(signals).toHaveLength(1))
    expect(signals[0]).toBeInstanceOf(AbortSignal)

    rerender({ jobId: "job-2" })
    await waitFor(() => expect(signals).toHaveLength(2))
    expect(signals[0].aborted).toBe(true)

    unmount()
    expect(signals[1].aborted).toBe(true)
    queryClient.clear()
  })

  it("keeps the staged chunks when /complete itself fails", async () => {
    // Only an explicit user abort may release the staged upload. A server-side
    // failure while finalizing (5xx) or a semantic rejection must keep them so
    // the upload can be retried.
    vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: "upload-1", chunk_size: 64 })
    vi.spyOn(apiClient, "post").mockImplementation(async (url) => {
      if (url.endsWith("/complete")) throw new ApiError("upstream boom", 503)
      return { ok: true }
    })
    const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
    const file = new File([">chr1\nACGT"], "reference.fa", { type: "text/plain" })

    await expect(uploadGenomeInChunks({ file })).rejects.toThrow("upstream boom")

    expect(remove).not.toHaveBeenCalled()
  })
})

describe("async /complete response contract", () => {
  it("normalizes a 202 finalize job: no genome id, one job to track", () => {
    expect(normalizeGenomeUploadResult({
      job_id: "job-7", status: "pending", upload_id: "upload-7", phase: "finalizing",
    })).toMatchObject({
      upload_id: "upload-7",
      genome_id: null,
      job_id: "job-7",
      phase: "finalizing",
      recovered: false,
      // Legacy readers of the synchronous ``index_job`` field keep working.
      index_job: { job_id: "job-7", status: "pending" },
    })
  })

  it("normalizes a recovered 200: finished genome and no job", () => {
    expect(normalizeGenomeUploadResult({
      genome_id: "genome-7", upload_id: "upload-7", phase: "finalized", recovered: true,
    })).toMatchObject({
      upload_id: "upload-7",
      genome_id: "genome-7",
      job_id: null,
      phase: "finalized",
      recovered: true,
    })
  })

  it("normalizes the small-file response into the same shape", () => {
    // ``POST /genomes`` is still synchronous: it returns the genome AND its
    // index job, so both fields must survive normalization.
    const normalized = normalizeGenomeUploadResult({
      genome_id: "genome-8",
      upload: { file_hash: "genome-8", upload_id: "upload-8" },
      index_job: { job_id: "job-8", status: "pending" },
    })

    expect(normalized).toMatchObject({ genome_id: "genome-8", upload_id: "upload-8", job_id: "job-8" })
    expect(normalized.upload.file_hash).toBe("genome-8")
    expect(normalized.index_job).toEqual({ job_id: "job-8", status: "pending" })
  })

  it("maps known finalize error codes and falls back to the server text", () => {
    expect(genomeJobErrorKey("validation_error: invalid nucleotide '?'")).toBe("genome.finalizeInvalidFasta")
    expect(genomeJobErrorKey("upload_chunks_missing")).toBeNull()
    expect(genomeJobErrorKey("upload_chunks_missing: Missing upload chunks")).toBe("genome.finalizeChunksMissing")
    expect(genomeJobErrorKey("weird_failure: kaboom")).toBeNull()
    expect(genomeJobErrorKey("")).toBeNull()

    const t = (key) => `[${key}]`
    expect(genomeJobErrorMessage("validation_error: invalid nucleotide '?'", t))
      .toBe("[genome.finalizeInvalidFasta] (invalid nucleotide '?')")
    expect(genomeJobErrorMessage("weird_failure: kaboom", t)).toBe("weird_failure: kaboom")
    expect(genomeJobErrorMessage(null, t)).toBe("[genome.indexFailed]")
  })
})

describe("export download URL", () => {
  afterEach(() => {
    delete window.__PRIMER_API_BASE__
  })

  it("uses the runtime-injected sidecar base like every other request", () => {
    // The launcher sets this after the bundle loads; ignoring it sent the
    // anchor download to the SPA origin, which has no /api/v1/exports route.
    window.__PRIMER_API_BASE__ = "http://127.0.0.1:8123/"
    expect(getExportUrl("job-1", "csv", "wide"))
      .toBe("http://127.0.0.1:8123/api/v1/exports/job-1?format=csv&layout=wide")
  })

  it("falls back to the same-origin path when no base is injected", () => {
    expect(getExportUrl("job-1")).toBe("/api/v1/exports/job-1?format=csv")
  })
})
