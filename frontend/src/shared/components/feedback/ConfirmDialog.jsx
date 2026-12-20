import { useEffect, useRef } from "react"
import { AlertTriangle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useT } from "@/shared/lib/i18n"

export default function ConfirmDialog({ open, title, description, onConfirm, onCancel, confirmVariant = "destructive" }) {
  const dialogRef = useRef(null)
  const t = useT()

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal()
      else dialog.setAttribute("open", "")
    } else if (!open && (dialog.open || dialog.hasAttribute("open"))) {
      if (typeof dialog.close === "function") dialog.close()
      else dialog.removeAttribute("open")
    }
  }, [open])

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="confirm-dialog-title"
      aria-describedby="confirm-dialog-description"
      onCancel={(event) => { event.preventDefault(); onCancel?.() }}
      className="fixed left-1/2 top-1/2 m-0 max-h-[calc(100dvh-2rem)] w-[min(92vw,420px)] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-lg border border-border bg-background p-0 text-foreground shadow-xl backdrop:bg-slate-950/25"
    >
      <div className="space-y-4 p-5">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-warning/10 text-warning"><AlertTriangle className="h-4 w-4" /></span>
          <div className="min-w-0">
            <h2 id="confirm-dialog-title" className="text-base font-semibold">{title}</h2>
            <p id="confirm-dialog-description" className="mt-1 text-sm leading-relaxed text-muted-foreground">{description}</p>
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onCancel}>{t("cancel")}</Button>
          <Button type="button" variant={confirmVariant} onClick={onConfirm}>{t("confirm")}</Button>
        </div>
      </div>
    </dialog>
  )
}
