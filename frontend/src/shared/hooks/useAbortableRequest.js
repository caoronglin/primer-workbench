import { useCallback, useEffect, useRef } from "react"

/**
 * Hook that returns a ref holding an AbortController plus helpers.
 * Calling `abort()` aborts the current controller and creates a fresh one.
 * The controller is auto-aborted on unmount.
 *
 * @returns {{
 *   ref: React.MutableRefObject<AbortController>,
 *   abort: () => void,
 *   signal: AbortSignal,
 * }}
 */
export function useAbortableRequest() {
  const controllerRef = useRef(new AbortController())

  const abort = useCallback(() => {
    if (!controllerRef.current.signal.aborted) {
      controllerRef.current.abort()
    }
    controllerRef.current = new AbortController()
  }, [])

  useEffect(() => {
    return () => {
      controllerRef.current.abort()
    }
  }, [])

  return {
    ref: controllerRef,
    abort,
    get signal() {
      return controllerRef.current.signal
    },
  }
}

export default useAbortableRequest
