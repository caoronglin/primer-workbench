import { cn } from "@/lib/utils"
import { useI18n } from "@/shared/lib/i18n"

/**
 * Placeholder skeleton shown during React.lazy Suspense.
 */
export default function LoadingShell({ label, className }) {
  const { t } = useI18n()
  return (
    <div className={cn("flex h-full flex-col items-center justify-center gap-4 p-8", className)}>
      <div className="flex items-center gap-3">
        <span className="inline-block h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        <span className="text-sm text-muted-foreground">{label || t("loading")}</span>
      </div>
      <div className="w-full max-w-xl space-y-3">
        <div className="h-9 w-full animate-pulse rounded-md bg-muted" />
        <div className="h-32 w-full animate-pulse rounded-md bg-muted" />
        <div className="h-9 w-2/3 animate-pulse rounded-md bg-muted" />
      </div>
    </div>
  )
}
