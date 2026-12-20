import { useSyncExternalStore } from "react"

/**
 * Subscribe to a CSS media query.
 *
 * Used for behaviour that has to match a layout decision the stylesheet already
 * made: when `prefers-reduced-motion` is set, JS-driven animation must be
 * switched off too, otherwise the CSS override in theme.css only silences half
 * of it. Falls back to `false` in a DOM-less or matchMedia-less environment.
 */
export function useMediaQuery(query) {
  return useSyncExternalStore(
    (onChange) => {
      if (typeof window === "undefined" || typeof window.matchMedia !== "function") return () => {}
      const list = window.matchMedia(query)
      // Older engines expose the MediaQueryList listener API as
      // addListener/removeListener; jsdom ships both today, so read whichever
      // pair exists rather than losing the unsubscribe.
      if (typeof list.addEventListener === "function") {
        list.addEventListener("change", onChange)
        return () => list.removeEventListener("change", onChange)
      }
      list.addListener?.(onChange)
      return () => list.removeListener?.(onChange)
    },
    () => (typeof window === "undefined" || typeof window.matchMedia !== "function" ? false : window.matchMedia(query).matches),
    () => false,
  )
}

export function usePrefersReducedMotion() {
  return useMediaQuery("(prefers-reduced-motion: reduce)")
}
