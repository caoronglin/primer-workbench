// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { apiClient } from "./client"
import {
  useAnalyzeSequence,
  useDesignPrimers,
  useEngineInfo,
  useFilterSequence,
  useGenomeFeatures,
  useJob,
  usePresets,
  useReverseComplement,
  useThermoCheck,
  uploadGenomeInChunks,
  useUploadGenomeSupportingFiles,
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
  afterEach(() => vi.restoreAllMocks())

  it("cleans up staged genome chunks when an upload fails", async () => {
    const postForm = vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: "upload-1", chunk_size: 6 })
    const post = vi.spyOn(apiClient, "post")
      .mockResolvedValueOnce({ chunks: [0] })
      .mockRejectedValueOnce(new Error("chunk failed"))
    const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ deleted: true })
    const file = new File([">chr1\nACGT"], "reference.fa", { type: "text/plain" })

    await expect(uploadGenomeInChunks({ file })).rejects.toThrow("chunk failed")

    expect(postForm).toHaveBeenCalledOnce()
    expect(post).toHaveBeenCalledTimes(2)
    expect(remove).toHaveBeenCalledWith("/api/v1/uploads/upload-1")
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
})
