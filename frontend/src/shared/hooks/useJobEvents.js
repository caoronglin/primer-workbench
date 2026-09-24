import { useEffect, useRef, useState } from "react"

/**
 * Hook that connects to a job's Server-Sent Events (SSE) endpoint.
 *
 * @param {string|null|undefined} jobId - Job ID; null/undefined disables the connection
 * @param {object} [opts]
 * @param {string} [opts.baseUrl=""] - API base URL
 * @returns {{
 *   progress: object|null,        // last progress event payload
 *   status: "idle"|"connecting"|"running"|"completed"|"failed"|"cancelled"|"interrupted"|"error",
 *   error: string|null,
 *   connected: boolean,
 *   events: Array<{type: string, data: any}>,
 * }}
 */
export function useJobEvents(jobId, opts = {}) {
  const { baseUrl = "" } = opts
  const [progress, setProgress] = useState(null)
  const [status, setStatus] = useState("idle")
  const [error, setError] = useState(null)
  const [connected, setConnected] = useState(false)
  const [events, setEvents] = useState([])
  const esRef = useRef(null)

  useEffect(() => {
    if (!jobId) {
      setStatus("idle")
      setConnected(false)
      return
    }

    setStatus("connecting")
    setError(null)
    setEvents([])

    const runtimeBase = baseUrl || (typeof window !== "undefined" ? (window.__PRIMER_API_BASE__ || "") : "")
    const url = `${runtimeBase.replace(/\/$/, "")}/api/v1/jobs/${encodeURIComponent(jobId)}/events`
    const es = new EventSource(url, { withCredentials: true })
    esRef.current = es
    // Keep the final state scoped to this EventSource so callbacks from a
    // completed connection cannot overwrite it, and a new job starts clean.
    let streamSettled = false
    let active = true

    const pushEvent = (type, data) => {
      setEvents((prev) => [...prev.slice(-99), { type, data, ts: Date.now() }])
    }

    es.onopen = () => {
      if (!active || streamSettled) return
      setConnected(true)
      setStatus("running")
    }

    es.addEventListener("progress", (e) => {
      try {
        const payload = JSON.parse(e.data)
        setProgress(payload)
        pushEvent("progress", payload)
      } catch {
        pushEvent("progress", e.data)
      }
    })

    es.addEventListener("status", (e) => {
      if (!active || streamSettled) return
      try {
        const payload = JSON.parse(e.data)
        const nextStatus = payload.status || "running"
        setStatus(nextStatus)
        pushEvent("status", payload)
        if (["completed", "failed", "cancelled", "interrupted"].includes(nextStatus)) {
          streamSettled = true
          es.close()
          setConnected(false)
        }
      } catch {
        pushEvent("status", e.data)
      }
    })

    const handleTerminal = (type, e) => {
      if (!active || streamSettled) return
      streamSettled = true
      let payload
      try {
        payload = JSON.parse(e.data)
      } catch {
        payload = e.data
      }
      setStatus(type)
      if (type === "failed") {
        const message = typeof payload === "string" ? payload : payload?.error
        if (message) setError(message)
      }
      pushEvent(type, payload)
      es.close()
      setConnected(false)
    }

    // The server emits terminal states as named events (not message/error).
    es.addEventListener("completed", (e) => handleTerminal("completed", e))
    es.addEventListener("failed", (e) => handleTerminal("failed", e))
    es.addEventListener("cancelled", (e) => handleTerminal("cancelled", e))
    es.addEventListener("interrupted", (e) => handleTerminal("interrupted", e))

    // Keep EventSource errors in one handler to avoid duplicate state updates
    // and stale status captured by a separate property handler.
    es.addEventListener("error", (e) => {
      if (!active || streamSettled) return
      if (e.data) {
        streamSettled = true
        try {
          const msg = JSON.parse(e.data)
          setError(typeof msg === "string" ? msg : msg.message || "Stream error")
          setStatus("error")
          pushEvent("error", msg)
        } catch {
          setError("Stream error")
          setStatus("error")
          pushEvent("error", e.data)
        }
        return
      }

      if (es.readyState === EventSource.CLOSED) {
        streamSettled = true
        setStatus("error")
        setError("Event stream closed unexpectedly")
        setConnected(false)
        pushEvent("error", "Connection closed")
      } else if (es.readyState === EventSource.CONNECTING) {
        // EventSource is retrying; keep the last job status while disconnected.
        setConnected(false)
        pushEvent("error", "Connection interrupted; reconnecting")
      }
    })

    return () => {
      active = false
      es.close()
      esRef.current = null
      setConnected(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, baseUrl])

  return { progress, status, error, connected, events }
}

export default useJobEvents
