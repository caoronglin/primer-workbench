import { cn } from "@/lib/utils"

/**
 * Determinate or indeterminate progress bar with gradient fill + moving stripes.
 * @param {number} [value] 0-100. If omitted, renders indeterminate.
 * @param {string} [label] optional ARIA label
 * @param {"primary"|"success"|"warning"|"error"} [variant]
 */
export default function ProgressBar({ value, label, variant = "primary", className }) {
  const variantStyle = {
    primary: {
      background:
        "linear-gradient(90deg, var(--accent) 0%, color-mix(in srgb, var(--accent) 70%, var(--success) 30%) 100%)",
    },
    success: { background: "linear-gradient(90deg, var(--success), color-mix(in srgb, var(--success) 60%, var(--accent) 40%))" },
    warning: { background: "linear-gradient(90deg, var(--warn), color-mix(in srgb, var(--warn) 60%, #f59e0b 40%))" },
    error:   { background: "linear-gradient(90deg, var(--danger), color-mix(in srgb, var(--danger) 60%, #ef4444 40%))" },
  }[variant]

  const isIndeterminate = value == null
  const pct = isIndeterminate ? 0 : Math.max(0, Math.min(100, value))

  return (
    <div
      role="progressbar"
      aria-label={label || "Progress"}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={isIndeterminate ? undefined : pct}
      className={cn("progress-track", className)}
    >
      <div
        className={cn("progress-fill", isIndeterminate && "progress-fill--indeterminate")}
        style={{
          width: isIndeterminate ? undefined : `${pct}%`,
          ...variantStyle,
        }}
      />
    </div>
  )
}
