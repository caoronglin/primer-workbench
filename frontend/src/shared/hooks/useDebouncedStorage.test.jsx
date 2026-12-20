// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { useDebouncedStorage } from "./useDebouncedStorage"

describe("useDebouncedStorage", () => {
  afterEach(() => vi.useRealTimers())

  it("persists high-frequency values without mirroring them into React state", () => {
    vi.useFakeTimers()
    const storage = {
      getItem: vi.fn(() => null),
      setItem: vi.fn(),
      removeItem: vi.fn(),
    }
    const { result, unmount } = renderHook(() => useDebouncedStorage("draft", { value: 0 }, { storage, debounce: 50 }))

    act(() => {
      result.current[2].persist({ value: 1 })
    })
    expect(result.current[0]).toEqual({ value: 0 })

    act(() => {
      vi.advanceTimersByTime(50)
    })
    expect(storage.setItem).toHaveBeenLastCalledWith("draft", JSON.stringify({ value: 1 }))
    unmount()
  })
})
