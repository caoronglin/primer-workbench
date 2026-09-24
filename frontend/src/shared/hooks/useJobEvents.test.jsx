// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useJobEvents } from './useJobEvents'

class FakeEventSource {
  static instances = []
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
