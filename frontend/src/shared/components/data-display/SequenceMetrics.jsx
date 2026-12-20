import { cn } from "@/lib/utils"
import { useI18n } from "@/shared/lib/i18n"
import { gcContent, baseCount } from "@/shared/lib/sequence-utils"
import { AnimatedNumber } from "@/shared/components/motion/AnimatedNumber"

/**
 * Display sequence metrics: length, GC%, N count.
 * Pass `metrics` from the /api/analyze response, or pass `sequence` to compute client-side.
 */
export default function SequenceMetrics({ metrics, sequence, className }) {
  const { t, language } = useI18n()

  let length = metrics?.length
  let gc = metrics?.gc_content
  let nCount = metrics?.n_count
  let invalidCount = metrics?.invalid_count ?? 0

  if (length == null && sequence) {
    const counts = baseCount(sequence)
    length = sequence.replace(/\s/g, "").length
    if (gc == null) gc = gcContent(sequence)
    if (nCount == null) nCount = counts.N
  }

  const gcNum = gc != null ? gc * 100 : 0
  const gcColor =
    gcNum >= 40 && gcNum <= 60 ? "bg-success"
    : gcNum >= 30 && gcNum <= 70 ? "bg-warning"
    : "bg-destructive"

  return (
    <div className={cn("grid grid-cols-2 gap-3 sm:grid-cols-4", className)}>
      <Metric
        label={t("sequence.length")}
        value={<AnimatedNumber value={length ?? null} format={(n) => `${Math.round(n)} bp`} />}
      />
      <Metric
        label={t("sequence.gcContent")}
        value={<AnimatedNumber value={gc ?? null} format={(n) => `${(n * 100).toFixed(1)}%`} />}
      >
        <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-muted">
          <div
            className={cn("h-full rounded-full transition-[width] duration-300 ease-out", gcColor)}
            style={{ width: `${Math.min(100, gcNum)}%` }}
          />
        </div>
      </Metric>
      <Metric label={t("sequence.nCount")} value={<AnimatedNumber value={nCount ?? null} />} />
      <Metric
        label={language === "zh" ? "非法字符" : "Invalid"}
        value={<AnimatedNumber value={invalidCount} />}
      />
    </div>
  )
}

function Metric({ label, value, children }) {
  return (
    <div className="rounded-md border bg-card p-3">
      <div className="text-[11px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-0.5 text-lg font-semibold">{value}</div>
      {children}
    </div>
  )
}
