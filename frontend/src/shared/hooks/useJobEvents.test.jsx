// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useJobEvents } from './useJobEvents'

class FakeEventSource {
  static instances = []
  static CONNECTING = 0
  static OPEN = 1
  static CLOSED = 2
  constructor(url, options = {}) { this.url = url; this.options = options; this.withCredentials = options.withCredentials; this.readyState = 1; this.listeners = {}; FakeEventSource.instances.push(this) }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn) }
  emit(type, data) { for (const fn of this.listeners[type] || []) fn({ data: JSON.stringify(data) }) }
  close() { this.readyState = 2; this.closed = true }
}

describe('useJobEvents SSE protocol', () => {
  beforeEach(() => { FakeEventSource.instances = []; vi.stubGlobal('EventSource', FakeEventSource) })
  afterEach(() => { delete window.__PRIMER_API_BASE__; vi.unstubAllGlobals() })
  it('uses runtime base and consumes named terminal events', () => {
    window.__PRIMER_API_BASE__ = 'http://127.0.0.1:4321/'
    const { result } = renderHook(() => useJobEvents('job-1'))
    const es = FakeEventSource.instances[0]
    expect(es.url).toBe('http://127.0.0.1:4321/api/v1/jobs/job-1/events')
    act(() => es.emit('failed', { status: 'failed', error: 'boom' }))
    expect(result.current.status).toBe('failed')
    expect(result.current.error).toBe('boom')
    expect(es.closed).toBe(true)
  })
  it('does not overwrite completed with a later EventSource error', () => {
    const { result } = renderHook(() => useJobEvents('job-completed'))
    const es = FakeEventSource.instances[0]

    act(() => {
      es.emit('completed', { status: 'completed' })
      es.emit('error')
    })

    expect(result.current.status).toBe('completed')
    expect(result.current.error).toBe(null)
  })
  it('does not overwrite failed with a later EventSource error', () => {
    const { result } = renderHook(() => useJobEvents('job-failed'))
    const es = FakeEventSource.instances[0]

    act(() => {
      es.emit('failed', { status: 'failed', error: 'job failed' })
      es.emit('error')
    })

    expect(result.current.status).toBe('failed')
    expect(result.current.error).toBe('job failed')
  })
  it('marks an unexpected close before a terminal event as an error', () => {
    const { result } = renderHook(() => useJobEvents('job-disconnected'))
    const es = FakeEventSource.instances[0]

    act(() => {
      es.readyState = EventSource.CLOSED
      es.emit('error')
    })

    expect(result.current.status).toBe('error')
    expect(result.current.error).toBe('Event stream closed unexpectedly')
    expect(result.current.connected).toBe(false)
  })
  it('keeps the current status while EventSource reconnects', () => {
    const { result } = renderHook(() => useJobEvents('job-reconnecting'))
    const es = FakeEventSource.instances[0]

    act(() => es.onopen())
    act(() => {
      es.readyState = EventSource.CONNECTING
      es.emit('error')
    })

    expect(result.current.status).toBe('running')
    expect(result.current.error).toBe(null)
    expect(result.current.connected).toBe(false)
    expect(result.current.events.at(-1)).toMatchObject({
      type: 'error',
      data: 'Connection interrupted; reconnecting',
    })
  })
  it('keeps explicit server error events as errors', () => {
    const { result } = renderHook(() => useJobEvents('job-server-error'))
    const es = FakeEventSource.instances[0]

    act(() => {
      es.emit('error', { message: 'server rejected the stream' })
      es.readyState = EventSource.CLOSED
      es.emit('error')
    })

    expect(result.current.status).toBe('error')
    expect(result.current.error).toBe('server rejected the stream')
  })
  it('resets the terminal guard when switching to a new job', () => {
    const { result, rerender } = renderHook(
      ({ jobId }) => useJobEvents(jobId),
      { initialProps: { jobId: 'job-first' } },
    )
    const firstEs = FakeEventSource.instances[0]
    act(() => firstEs.emit('completed', { status: 'completed' }))
    expect(result.current.status).toBe('completed')

    rerender({ jobId: 'job-second' })
    const secondEs = FakeEventSource.instances[1]
    act(() => {
      secondEs.readyState = EventSource.CLOSED
      secondEs.emit('error')
    })

    expect(result.current.status).toBe('error')
    expect(result.current.error).toBe('Event stream closed unexpectedly')
  })
  it('includes credentials for a cross-origin runtime API base', () => {
    window.__PRIMER_API_BASE__ = 'http://127.0.0.1:4321/'
    const { unmount } = renderHook(() => useJobEvents('job-cross-origin'))
    const es = FakeEventSource.instances[0]
    expect(new URL(es.url).origin).not.toBe(window.location.origin)
    expect(es.options).toEqual({ withCredentials: true })
    expect(es.withCredentials).toBe(true)
    unmount()
  })
  it('handles progress payload directly and interrupted terminal event', () => {
    const { result } = renderHook(() => useJobEvents('job-2', { baseUrl: 'http://api/' }))
    const es = FakeEventSource.instances[0]
    act(() => es.emit('progress', { percent: 50, message: 'half' }))
    expect(result.current.progress).toEqual({ percent: 50, message: 'half' })
    act(() => es.emit('interrupted', { status: 'interrupted' }))
    expect(result.current.status).toBe('interrupted')
    expect(es.closed).toBe(true)
  })
})
