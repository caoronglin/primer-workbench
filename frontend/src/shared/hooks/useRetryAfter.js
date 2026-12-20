import { useCallback, useEffect, useRef, useState } from "react"

// Keep rejected job submissions manual: a POST must never be replayed by a timer.
// Store the deadline separately from mutation state so editing/resetting a form
// cannot bypass the server's backoff period.
export function useRetryAfter() {
  const deadline = useRef(0)
  const [remainingSeconds, setRemainingSeconds] = useState(0)
  const waiting = remainingSeconds > 0

  const deferRetry = useCallback((error) => {
    if (error?.status !== 429 || typeof error.retryAfter !== "number"
      || !Number.isFinite(error.retryAfter) || error.retryAfter <= 0) return
    const retryAt = Date.now() + error.retryAfter * 1000
    if (!Number.isFinite(retryAt)) return
    deadline.current = Math.max(deadline.current, retryAt)
    setRemainingSeconds(Math.ceil((deadline.current - Date.now()) / 1000))
  }, [])

  const isBlocked = useCallback(() => Date.now() < deadline.current, [])

  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(() => {
      setRemainingSeconds(Math.max(0, Math.ceil((deadline.current - Date.now()) / 1000)))
    }, 250)
    return () => clearInterval(timer)
  }, [waiting])

  return { remainingSeconds, deferRetry, isBlocked }
}
