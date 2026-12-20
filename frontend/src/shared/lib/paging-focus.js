import * as React from "react"

// Repair only focus lost by the user's own paging action. A focused button
// becoming disabled may send focus to BODY; its enabled sibling is the closest
// useful destination. An async response must not reclaim focus after the user
// has moved elsewhere (even if that destination is later blurred).
export function usePagingFocus(page) {
  const prevRef = React.useRef(null)
  const nextRef = React.useRef(null)
  const pendingRef = React.useRef(null)

  React.useEffect(() => {
    const cancelOnFocusMove = (event) => {
      if (pendingRef.current && event.target !== pendingRef.current.button) {
        pendingRef.current = null
      }
    }
    document.addEventListener("focusin", cancelOnFocusMove)
    return () => document.removeEventListener("focusin", cancelOnFocusMove)
  }, [])

  const press = React.useCallback((direction) => {
    const button = direction === "prev" ? prevRef.current : nextRef.current
    pendingRef.current = button && document.activeElement === button
      ? { button, direction, expectedPage: page + (direction === "prev" ? -1 : 1) }
      : null
  }, [page])

  React.useEffect(() => {
    const pending = pendingRef.current
    pendingRef.current = null
    if (!pending || page !== pending.expectedPage || !pending.button.disabled) return
    const active = document.activeElement
    if (active !== pending.button && active !== document.body) return
    const sibling = pending.direction === "prev" ? nextRef.current : prevRef.current
    if (sibling && !sibling.disabled) sibling.focus()
  }, [page])

  return { prevRef, nextRef, press }
}
