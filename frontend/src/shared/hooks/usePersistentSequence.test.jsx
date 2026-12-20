// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { del, get, set } from "idb-keyval"
import { usePersistentSequence } from "./usePersistentSequence"

vi.mock("idb-keyval", () => ({
  del: vi.fn(),
  get: vi.fn(),
  set: vi.fn(),
}))

const CACHE_KEY = "primer3-workspace-sequence-v1"

afterEach(() => {
  cleanup()
})

function deferred() {
  let resolve
  const promise = new Promise((resolvePromise) => {
    resolve = resolvePromise
  })
  return { promise, resolve }
}

describe("usePersistentSequence", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    get.mockResolvedValue(undefined)
    set.mockResolvedValue(undefined)
    del.mockResolvedValue(undefined)
  })

  it("restores the cached sequence and name when no local edit occurred", async () => {
    get.mockResolvedValue({ sequence: ">cached\nACGT", name: "cached.fa" })

    const { result } = renderHook(() => usePersistentSequence())

    await waitFor(() => expect(result.current[2].ready).toBe(true))
    expect(result.current[0]).toBe(">cached\nACGT")
    expect(result.current[2].name).toBe("cached.fa")
  })

  it("keeps a user edit made before the IndexedDB read resolves", async () => {
    const pendingRead = deferred()
    get.mockReturnValue(pendingRead.promise)

    const { result } = renderHook(() => usePersistentSequence())
    act(() => result.current[1](">new\nTGCA", { name: "new.fa" }))

    await act(async () => {
      pendingRead.resolve({ sequence: ">old\nACGT", name: "old.fa" })
      await pendingRead.promise
    })
    await waitFor(() => expect(result.current[2].ready).toBe(true))

    expect(result.current[0]).toBe(">new\nTGCA")
    expect(result.current[2].name).toBe("new.fa")
  })

  it("does not restore cached data after clear runs during hydration", async () => {
    const pendingRead = deferred()
    get.mockReturnValue(pendingRead.promise)

    const { result } = renderHook(() => usePersistentSequence("initial", "initial.fa"))
    act(() => result.current[2].clear())

    await act(async () => {
      pendingRead.resolve({ sequence: ">old\nACGT", name: "old.fa" })
      await pendingRead.promise
    })
    await waitFor(() => expect(result.current[2].ready).toBe(true))

    expect(result.current[0]).toBe("")
    expect(result.current[2].name).toBe("")
    expect(del).toHaveBeenCalledWith(CACHE_KEY)
  })

  it("enters ready state when the IndexedDB read fails", async () => {
    get.mockRejectedValue(new Error("IndexedDB unavailable"))

    const { result } = renderHook(() => usePersistentSequence("initial", "initial.fa"))

    await waitFor(() => expect(result.current[2].ready).toBe(true))
    expect(result.current[0]).toBe("initial")
    expect(result.current[2].name).toBe("initial.fa")
  })

  it("clears a file name when the sequence content changes without a new name", async () => {
    const { result } = renderHook(() => usePersistentSequence())
    await waitFor(() => expect(result.current[2].ready).toBe(true))

    act(() => result.current[1](">uploaded\nACGT", { name: "uploaded.fa" }))
    expect(result.current[2].name).toBe("uploaded.fa")

    // The user edited the sequence in place. The old filename no longer
    // describes the current content, so keeping it would lie about provenance.
    act(() => result.current[1](">uploaded\nACGA"))
    expect(result.current[2].name).toBe("")
  })

  it("keeps a file name when an unnamed update repeats the same value", async () => {
    const { result } = renderHook(() => usePersistentSequence())
    await waitFor(() => expect(result.current[2].ready).toBe(true))

    act(() => result.current[1](">uploaded\nACGT", { name: "uploaded.fa" }))
    act(() => result.current[1](">uploaded\nACGT"))

    expect(result.current[2].name).toBe("uploaded.fa")
  })

  it("persists the latest sequence and name", async () => {
    const { result } = renderHook(() => usePersistentSequence())
    await waitFor(() => expect(result.current[2].ready).toBe(true))

    act(() => result.current[1](">latest\nGATTACA", { name: "latest.fa" }))
    await act(async () => {
      await result.current[2].persist()
    })

    expect(set).toHaveBeenLastCalledWith(CACHE_KEY, expect.objectContaining({
      sequence: ">latest\nGATTACA",
      name: "latest.fa",
    }))
  })
})
