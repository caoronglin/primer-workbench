import { cn } from "@/lib/utils"
import { useI18n } from "@/shared/lib/i18n"

/**
 * Placeholder shown during React.lazy Suspense.
 *
 * It mirrors the two-column workbench (form on the left, results on the right)
 * instead of centring a spinner. A loader with the shape of the page keeps the
 * scroll position and the reading position still, so the swap to real content
 * does not jump; the shimmer comes from `.skeleton` in theme.css.
 */
export default function LoadingShell({ label, className }) {
  const { t } = useI18n()
  return (
    <div className={cn("shell-skeleton", className)} aria-busy="true">
      <span role="status" className="sr-only">{label || t("loading")}</span>
      <div className="card space-y-3 p-5" aria-hidden="true">
        <div className="skeleton h-5 w-2/5" />
        <div className="shell-skeleton__lines">
          <div className="skeleton h-3 w-4/5" />
          <div className="skeleton h-3 w-3/5" />
        </div>
        <div className="skeleton h-9 w-full" />
        <div className="skeleton h-24 w-full" />
        <div className="skeleton h-9 w-2/3" />
      </div>
      <div className="card space-y-3 p-5" aria-hidden="true">
        <div className="flex items-center justify-between gap-3">
          <div className="skeleton h-5 w-1/3" />
          <div className="skeleton h-6 w-20" />
        </div>
        <div className="skeleton h-40 w-full" />
        <div className="shell-skeleton__lines">
          <div className="skeleton h-4 w-full" />
          <div className="skeleton h-4 w-11/12" />
          <div className="skeleton h-4 w-9/12" />
        </div>
      </div>
    </div>
  )
}
