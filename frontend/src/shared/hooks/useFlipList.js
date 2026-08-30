import { useLayoutEffect, useRef } from "react"

const EASE = "cubic-bezier(0.215, 0.61, 0.355, 1)"
const DURATION = 260

export function useFlipList(keys) {
  const nodes = useRef(new Map())
  const previous = useRef(null)
  useLayoutEffect(() => {
    const next = new Map()
    nodes.current.forEach((element, key) => {
      if (element) next.set(key, element.getBoundingClientRect())
    })
    const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
    if (previous.current && !reduced) {
      nodes.current.forEach((element, key) => {
        const before = previous.current.get(key)
        const after = next.get(key)
        if (!element || !before || !after) return
        const dx = before.left - after.left
        const dy = before.top - after.top
        if (Math.abs(dx) < 1 && Math.abs(dy) < 1 || typeof element.animate !== "function") return
        element.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0, 0)" }], { duration: DURATION, easing: EASE })
      })
    }
    previous.current = next
  }, [keys])
  return (key) => (element) => {
    if (element) nodes.current.set(key, element)
    else nodes.current.delete(key)
  }
}
