import { cn } from "@/lib/utils"
import { Label } from "@/components/ui/label"

/**
 * Labeled form field wrapper — keeps layout consistent across pages.
 */
export default function FormField({
  label,
  htmlFor,
  labelId,
  hint,
  error,
  required,
  children,
  className,
}) {
  return (
    <div className={cn("grid gap-1.5", className)}>
      {label && (
        <Label
          id={labelId}
          htmlFor={htmlFor}
          className={cn(
            "text-sm font-medium text-foreground",
            required && 'after:ml-0.5 after:text-destructive after:content-["*"]',
          )}
        >
          {label}
        </Label>
      )}
      {children}
      {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  )
}
