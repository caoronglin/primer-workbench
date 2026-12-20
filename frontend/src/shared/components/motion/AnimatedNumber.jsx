import { useEffect, useRef, useState } from "react"
import { usePrefersReducedMotion } from "@/shared/hooks/useMediaQuery"
import { DURATION, EASE_OUT } from "@/shared/lib/timing"

const easeOut = (t) => 1 - (1 - t) ** 3

/**
 * A number that travels to its new value.
 *
 * A metric that changes in place (GC%, product length, pair count) is easy to
 * miss when it simply swaps digits. Counting it over 300ms keeps the eye on the
 * same spot. Two hard rules:
 *  - the real value is in the DOM as soon as it is known, so a screen reader and
 *    a test read `42`, never an in-between frame;
 *  - under `prefers-reduced-motion` it snaps.
 */
export function AnimatedNumber({ value, decimals = 0, duration = DURATION.slow, format, className, ...props }) {
  const reduced = usePrefersReducedMotion()
  const numeric = typeof value === "number" && Number.isFinite(value) ? value : null
  const [display, setDisplay] = useState(numeric)
  const from = useRef(numeric)
  const frame = useRef(null)

  useEffect(() => {
    if (numeric == null) {
      from.current = null
      setDisplay(null)
      return
    }
    if (from.current == null || reduced || numeric === from.current) {
      from.current = numeric
      setDisplay(numeric)
      return
    }
    const start = performance.now()
    const origin = from.current
    const delta = numeric - origin
    const tick = (now) => {
      const progress = Math.min(1, (now - start) / duration)
      setDisplay(origin + delta * easeOut(progress))
      if (progress < 1) frame.current = requestAnimationFrame(tick)
      else from.current = numeric
    }
    frame.current = requestAnimationFrame(tick)
    return () => {
      if (frame.current) cancelAnimationFrame(frame.current)
      from.current = numeric
    }
  }, [numeric, duration, reduced])

  const shown = display ?? numeric
  const text = shown == null
    ? "--"
    : format
      ? format(shown)
      : shown.toFixed(decimals)

  return (
    <span className={className} style={{ transitionTimingFunction: `cubic-bezier(${EASE_OUT.join(",")})` }} {...props}>
      {text}
    </span>
  )
}

export default AnimatedNumber
