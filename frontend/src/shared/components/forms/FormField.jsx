import { useId } from "react"
import ContextHelp from "@/shared/components/feedback/ContextHelp"
import { cn } from "@/lib/utils"
import { Label } from "@/components/ui/label"

/**
 * Labeled form field wrapper — keeps layout consistent across pages.
 *
 * a11y: pass `htmlFor` (the control's `id`) so the visible label is
 * programmatically associated with the child control. `labelId` (optional)
 * gives the label element itself an id.
 */
export default function FormField({
  label,
  htmlFor,
  labelId,
  hint,
  hintPopover = false,
  error,
  required,
  children,
  className,
}) {
  const helpId = useId()
  const longHint = hintPopover && Boolean(hint)
  return (
    <div className={cn("grid gap-1.5", className)}>
      {label && (
        <div className="flex items-center gap-1"><Label
          id={labelId}
          htmlFor={htmlFor}
          className={cn(
            "text-sm font-medium text-foreground",
            required && 'after:ml-0.5 after:text-destructive after:content-["*"]',
          )}
        >
          {label}
        </Label>
        {longHint && !error && <ContextHelp helpId={htmlFor || helpId} title={label} firstVisit={false}>{hint}</ContextHelp>}
        </div>
      )}
      {children}
      {hint && !longHint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  )
}
