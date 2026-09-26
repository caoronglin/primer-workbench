import { AlertCircle, CheckCircle2, Info, XCircle, X } from "lucide-react"
import { cn } from "@/lib/utils"
import { useT } from "@/shared/lib/i18n"

const VARIANTS = {
  success: {
    bg: "bg-success/10 border-success/30 text-success",
    icon: CheckCircle2,
  },
  error: {
    bg: "bg-destructive/10 border-destructive/30 text-destructive",
    icon: XCircle,
  },
  warning: {
    bg: "bg-warning/10 border-warning/30 text-warning",
    icon: AlertCircle,
  },
  info: {
    bg: "bg-primary/10 border-primary/30 text-primary",
    icon: Info,
  },
}

/**
 * Status / alert message bar with a dismiss button.
 */
export default function StatusMessage({
  type = "info",
  title,
  children,
  onDismiss,
  className,
}) {
  const t = useT()
  const variant = VARIANTS[type] || VARIANTS.info
  const Icon = variant.icon

  return (
    <div
      role={type === "error" ? "alert" : "status"}
      className={cn(
        "flex items-start gap-3 rounded-md border px-3 py-2.5 text-sm",
        variant.bg,
        className,
      )}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="flex-1 min-w-0">
        {title && <div className="font-semibold">{title}</div>}
        {children && <div className="text-foreground/90">{children}</div>}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="-m-1 rounded p-1 opacity-70 hover:opacity-100"
          aria-label={t("common.dismiss")}
        >
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  )
}
