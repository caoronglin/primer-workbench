// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { useRetryAfter } from "./useRetryAfter"

describe("useRetryAfter", () => {
  beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-11-02T00:00:00Z")) })
  afterEach(() => { cleanup(); vi.useRealTimers() })

  it("blocks immediately, rounds up the display, and expires without resubmitting", () => {
    const { result } = renderHook(() => useRetryAfter())
    act(() => {
      result.current.deferRetry({ status: 429, retryAfter: 1.5 })
      expect(result.current.isBlocked()).toBe(true)
    })
    expect(result.current.remainingSeconds).toBe(2)
    act(() => vi.advanceTimersByTime(1000))
    expect(result.current.remainingSeconds).toBe(1)
    act(() => vi.advanceTimersByTime(500))
    expect(result.current.isBlocked()).toBe(false)
    expect(result.current.remainingSeconds).toBe(0)
    expect(vi.getTimerCount()).toBe(0)
  })

  it.each([null, {}, { status: 503, retryAfter: 5 }, ...[null, undefined, "2", -1, 0, NaN, Infinity, Number.MAX_VALUE].map((retryAfter) => ({ status: 429, retryAfter }))])("does not invent a cooldown for %j", (error) => {
    const { result } = renderHook(() => useRetryAfter())
    act(() => result.current.deferRetry(error))
    expect(result.current.isBlocked()).toBe(false)
    expect(result.current.remainingSeconds).toBe(0)
    expect(vi.getTimerCount()).toBe(0)
  })

  it("keeps the deadline across renders and never shortens an existing wait", () => {
    const { result, rerender } = renderHook(() => useRetryAfter())
    act(() => result.current.deferRetry({ status: 429, retryAfter: 5 }))
    act(() => vi.advanceTimersByTime(1000))
    rerender()
    act(() => result.current.deferRetry({ status: 429, retryAfter: 1 }))
    expect(result.current.remainingSeconds).toBe(4)
    act(() => vi.advanceTimersByTime(4000))
    expect(result.current.isBlocked()).toBe(false)
  })

  it("uses elapsed time after a suspended tab and cleans up on unmount", () => {
    const { result, unmount } = renderHook(() => useRetryAfter())
    act(() => result.current.deferRetry({ status: 429, retryAfter: 60 }))
    vi.setSystemTime(new Date("2026-11-02T00:02:00Z"))
    expect(result.current.isBlocked()).toBe(false)
    act(() => vi.advanceTimersByTime(250))
    expect(result.current.remainingSeconds).toBe(0)
    act(() => result.current.deferRetry({ status: 429, retryAfter: 30 }))
    unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
