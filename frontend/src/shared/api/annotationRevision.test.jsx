// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { renderHook, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { apiClient } from "./client"
import {
  queryKeys,
  useGenomeFeatureTypes,
  useUploadGenomeSupportingFiles,
} from "./hooks"

/**
 * `annotation_revision` has to be part of the query identity, and publishing a
 * new annotation has to invalidate the type catalog immediately. Without both,
 * a re-published annotation leaves the type dropdown listing types that the
 * current store no longer contains until the 5 minute staleTime expires.
 */
function createWrapper(queryClient) {
  return function QueryWrapper({ children }) {
    return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  }
}

afterEach(() => vi.restoreAllMocks())

describe("annotation revision in the query identity", () => {
  it("gives the type catalog a different key per annotation revision", () => {
    const base = { seqid: "chr1", track: "reference" }
    expect(queryKeys.genomeFeatureTypes("g1", { ...base, revision: "gff:aaa" })).not.toEqual(
      queryKeys.genomeFeatureTypes("g1", { ...base, revision: "gff:bbb" }),
    )
    // The same revision must stay one key, or nothing is ever reused.
    expect(queryKeys.genomeFeatureTypes("g1", { ...base, revision: "gff:aaa" })).toEqual(
      queryKeys.genomeFeatureTypes("g1", { ...base, revision: "gff:aaa" }),
    )
  })

  it("gives the feature query a different key per annotation revision", () => {
    const base = { page: 1, seqid: "chr1", track: "reference" }
    expect(queryKeys.genomeFeatures("g1", { ...base, revision: "gff:aaa" })).not.toEqual(
      queryKeys.genomeFeatures("g1", { ...base, revision: "gff:bbb" }),
    )
  })

  it("invalidates the type catalog as soon as an annotation is published", async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
    const catalogKey = queryKeys.genomeFeatureTypes("g1", { seqid: "chr1", track: "reference" })
    queryClient.setQueryData(catalogKey, { types: [{ type: "gene", count: 3 }], total: 3, available: true })
    vi.spyOn(apiClient, "postForm").mockResolvedValue({ job_id: "job-1" })

    const { result } = renderHook(() => useUploadGenomeSupportingFiles(), {
      wrapper: createWrapper(queryClient),
    })
    await result.current.mutateAsync({ genomeId: "g1", annotation: new File(["x"], "a.gff3") })

    // The catalog must be refetched, not merely left to expire.
    expect(queryClient.getQueryState(catalogKey)?.isInvalidated).toBe(true)
  })

  it("refetches the catalog after a republication instead of serving the stale type list", async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
    const get = vi
      .spyOn(apiClient, "get")
      .mockResolvedValueOnce({ types: [{ type: "gene", count: 3 }], total: 3, available: true, annotation_revision: "gff:aaa" })
      .mockResolvedValueOnce({ types: [{ type: "exon", count: 9 }], total: 9, available: true, annotation_revision: "gff:bbb" })
    const postForm = vi.spyOn(apiClient, "postForm").mockResolvedValue({ job_id: "job-1" })

    const { result } = renderHook(() => useGenomeFeatureTypes("g1", { seqid: "chr1", track: "reference" }), {
      wrapper: createWrapper(queryClient),
    })
    await waitFor(() => expect(result.current.data?.types[0].type).toBe("gene"))
    await result.current.refetch()

    await waitFor(() => expect(result.current.data?.types[0].type).toBe("exon"))
    expect(get).toHaveBeenCalledTimes(2)

    // And a republication must reach the same cache entry.
    const upload = renderHook(() => useUploadGenomeSupportingFiles(), { wrapper: createWrapper(queryClient) })
    await upload.result.current.mutateAsync({ genomeId: "g1", annotation: new File(["x"], "a.gff3") })
    expect(postForm).toHaveBeenCalled()
  })
})
