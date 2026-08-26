import { useEffect, useRef } from "react"
import { AlertCircle, Info, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useT } from "@/shared/lib/i18n"

export default function AlertDialog({ open, title, description, onClose, tone = "error" }) {
  const dialogRef = useRef(null)
  const t = useT()
  const Icon = tone === "info" ? Info : AlertCircle

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal()
      else dialog.setAttribute("open", "")
    }
    if (!open && (dialog.open || dialog.hasAttribute("open"))) {
      if (typeof dialog.close === "function") dialog.close()
      else dialog.removeAttribute("open")
    }
  }, [open])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return undefined
    const handleCancel = (event) => {
      event.preventDefault()
      onClose?.()
    }
    const handleClose = () => onClose?.()
    dialog.addEventListener("cancel", handleCancel)
    dialog.addEventListener("close", handleClose)
    return () => {
      dialog.removeEventListener("cancel", handleCancel)
      dialog.removeEventListener("close", handleClose)
    }
  }, [onClose])

  return (
    <dialog ref={dialogRef} className="fixed left-1/2 top-1/2 m-0 max-h-[calc(100dvh-2rem)] w-[min(92vw,440px)] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-xl border bg-card p-0 text-card-foreground shadow-2xl backdrop:bg-slate-950/35">
      <div className="border-b px-5 py-4">
        <div className="flex items-start gap-3">
          <span className={tone === "info" ? "mt-0.5 rounded-full bg-primary/10 p-2 text-primary" : "mt-0.5 rounded-full bg-destructive/10 p-2 text-destructive"}>
            <Icon className="h-5 w-5" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-semibold leading-6">{title}</h2>
            <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-muted-foreground">{description}</p>
          </div>
          <button type="button" className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={t("close")} onClick={onClose}>
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>
      <div className="flex justify-end px-5 py-3">
        <Button type="button" onClick={onClose}>{tone === "info" ? t("gotIt") : t("close")}</Button>
      </div>
    </dialog>
  )
}
