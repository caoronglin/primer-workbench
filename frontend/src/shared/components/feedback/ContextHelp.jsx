import { useEffect, useId, useRef, useState } from "react"
import { createPortal } from "react-dom"
import { CircleHelp, X } from "lucide-react"
import { useT } from "@/shared/lib/i18n"

const dismissed = new Set()

/** Local, dismissible guidance. Errors and scientific evidence stay inline. */
export default function ContextHelp({ helpId, title, children, firstVisit = true }) {
  const t = useT()
  const id = useId()
  const anchor = useRef(null)
  const panel = useRef(null)
  const [open, setOpen] = useState(false)
  const [position, setPosition] = useState({ top: 12, left: 12 })
  const key = `primer3-help-v1:${helpId}`
  function close(returnFocus = false) {
    dismissed.add(key)
    try { localStorage.setItem(key, "dismissed") } catch { /* Session memory remains available. */ }
    setOpen(false)
    if (returnFocus) anchor.current?.focus()
  }
  useEffect(() => {
    if (!firstVisit || !window.IntersectionObserver || dismissed.has(key)) return
    try { if (localStorage.getItem(key) === "dismissed") return } catch { /* Use session memory. */ }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setOpen(true); observer.disconnect() }
    })
    observer.observe(anchor.current)
    return () => observer.disconnect()
  }, [key, firstVisit])
  useEffect(() => {
    if (!open) return
    function place() {
      const rect = anchor.current?.getBoundingClientRect()
      if (!rect) return
      const width = Math.min(320, window.innerWidth - 24)
      const height = panel.current?.offsetHeight || 180
      setPosition({
        left: Math.max(12, Math.min(rect.left, window.innerWidth - width - 12)),
        top: Math.max(12, Math.min(rect.bottom + 8, window.innerHeight - height - 12)),
      })
    }
    function outside(event) {
      if (!anchor.current?.contains(event.target) && !panel.current?.contains(event.target)) close()
    }
    function escape(event) { if (event.key === "Escape") close(true) }
    place()
    window.addEventListener("resize", place)
    window.addEventListener("scroll", place, true)
    document.addEventListener("pointerdown", outside)
    document.addEventListener("keydown", escape)
    return () => {
      window.removeEventListener("resize", place)
      window.removeEventListener("scroll", place, true)
      document.removeEventListener("pointerdown", outside)
      document.removeEventListener("keydown", escape)
    }
    // close uses the current storage key and stable refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, key])
  return <>
    <button ref={anchor} type="button" aria-label={`${t("help.open")}: ${title}`} aria-expanded={open}
      aria-controls={open ? id : undefined} onClick={() => open ? close(true) : setOpen(true)}
      className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
      <CircleHelp className="h-4 w-4" aria-hidden="true" />
    </button>
    {open && createPortal(<div ref={panel} id={id} role="dialog" aria-labelledby={`${id}-title`}
      style={{ ...position, width: "min(320px, calc(100vw - 24px))", maxHeight: "calc(100dvh - 24px)" }}
      className="fixed z-50 overflow-y-auto rounded-xl border bg-popover p-4 text-sm text-popover-foreground shadow-lg">
      <div className="mb-2 flex items-center justify-between gap-2">
        <strong id={`${id}-title`}>{title}</strong>
        <button type="button" aria-label={t("help.close")} onClick={() => close(true)} className="flex h-11 w-11 items-center justify-center rounded hover:bg-accent"><X className="h-4 w-4" /></button>
      </div>
      <div className="space-y-2 leading-relaxed">{children}</div>
    </div>, document.body)}
  </>
}
