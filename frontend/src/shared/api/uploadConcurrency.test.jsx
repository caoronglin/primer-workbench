// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { apiClient } from "./client"
import {
  GENOME_UPLOAD_CONCURRENCY,
  GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS,
  uploadGenomeInChunks,
} from "./hooks"

function chunkIndexFromUrl(url) {
  return Number(new URL(url, "http://localhost").searchParams.get("chunk_index"))
}

function mockUpload(chunkSize, delayMs) {
  vi.spyOn(apiClient, "postForm").mockResolvedValue({ upload_id: "upload-1", chunk_size: chunkSize })
  const state = { active: 0, maxActive: 0, chunkIndexes: [], completeCalls: [] }
  vi.spyOn(apiClient, "post").mockImplementation(async (url) => {
    if (url.endsWith("/complete")) {
      state.completeCalls.push(url)
      return { job_id: "job-1", upload_id: "upload-1", phase: "finalizing" }
    }
    const index = chunkIndexFromUrl(url)
    state.active += 1
    state.maxActive = Math.max(state.maxActive, state.active)
    await new Promise((resolve) => setTimeout(resolve, delayMs))
    state.chunkIndexes.push(index)
    state.active -= 1
    return { ok: true }
  })
  return state
}

afterEach(() => vi.restoreAllMocks())

describe("chunked upload bounded concurrency", () => {
  it("uploads a large chunk set with bounded in-flight chunks instead of one round-trip per chunk", async () => {
    const chunkSize = 4
    const body = ">chr1\n" + "ACGT".repeat(14) + "\n" // 60 bytes => 15 chunks
    const file = new File([body], "reference.fa", { type: "text/plain" })
    const chunkCount = Math.ceil(file.size / chunkSize)
    expect(chunkCount).toBeGreaterThan(GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS)
    const state = mockUpload(chunkSize, 10)
    const events = []

    const result = await uploadGenomeInChunks({ file, uploadProgress: (event) => events.push(event) })

    expect(result).toMatchObject({ job_id: "job-1", upload_id: "upload-1", phase: "finalizing" })
    expect(state.chunkIndexes.slice().sort((a, b) => a - b)).toEqual(
      Array.from({ length: chunkCount }, (_unused, index) => index),
    )
    expect(state.maxActive).toBeGreaterThan(1)
    expect(state.maxActive).toBeLessThanOrEqual(GENOME_UPLOAD_CONCURRENCY)
    expect(state.completeCalls).toHaveLength(1)
    expect(events.at(-1)).toMatchObject({ loaded: file.size, total: file.size, percent: 100, phase: "finalizing" })
  })

  it("keeps small uploads sequential", async () => {
    const chunkSize = 6
    const file = new File([">c\nACGTACGT"], "small.fa", { type: "text/plain" }) // 2 chunks
    const state = mockUpload(chunkSize, 5)
    await uploadGenomeInChunks({ file })
    expect(state.maxActive).toBe(1)
    expect(state.chunkIndexes).toEqual([0, 1])
  })
})
