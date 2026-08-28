import { cn } from "@/lib/utils"

/**
 * A compact, reusable attribution/status label for external software engines.
 * The caller owns translated status text; software names and versions remain
 * explicit so results can be traced back to the executable that produced them.
 */
export default function SoftwareStatus({ name, version, available, status, details, compact = false, className }) {
  const tone = available === false
    ? "border-warning/30 bg-warning/10 text-warning"
    : available == null
      ? "border-border bg-muted/20 text-muted-foreground"
      : "border-success/25 bg-success/5 text-success"

  return (
    <span
      className={cn(
        compact
          ? "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px]"
          : "flex items-center gap-1.5 rounded-md border p-2 text-xs",
        tone,
        className,
      )}
      role={compact ? undefined : "status"}
    >
      <span
        className={cn(
          "h-1.5 w-1.5 shrink-0 rounded-full",
          available === false ? "bg-warning" : available == null ? "bg-muted-foreground/50" : "bg-success",
        )}
        aria-hidden="true"
      />
      <span className="font-medium">{name}</span>
      {status && <span>{status}</span>}
      {version && (
        <>
          <span className="opacity-60">·</span>
          <span className="font-mono">{version}</span>
        </>
      )}
      {details && <span className="ml-auto text-muted-foreground">{details}</span>}
    </span>
  )
}
