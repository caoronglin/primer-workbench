import { useEffect, useState, useMemo } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { useT, useI18n } from "@/shared/lib/i18n"
import {
  CheckCircle2,
  XCircle,
  HelpCircle,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  Check,
  AlertTriangle,
  BadgeCheck,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { downloadExport } from "@/shared/api/hooks"

const QUALITY_MAP = {
  excellent: {
    variant: "success",
    color: "text-emerald-600",
    bg: "bg-emerald-50 border-emerald-200",
    icon: CheckCircle2,
    iconColor: "text-emerald-500",
  },
  good: {
    variant: "success",
    color: "text-emerald-700",
    bg: "bg-emerald-50/60 border-emerald-200/60",
    icon: CheckCircle2,
    iconColor: "text-emerald-500",
  },
  acceptable: {
    variant: "warning",
    color: "text-amber-700",
    bg: "bg-amber-50 border-amber-200",
    icon: AlertTriangle,
    iconColor: "text-amber-500",
  },
  poor: {
    variant: "destructive",
    color: "text-red-700",
    bg: "bg-red-50 border-red-200",
    icon: XCircle,
    iconColor: "text-red-500",
  },
}

function dgValue(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${v.toFixed(2)} kcal/mol`
}

function tmValue(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${Number(v).toFixed(1)} °C`
}

/**
 * Export primer pairs as CSV (client-side fallback for single-design results).
 * The first four columns remain pair_id/name/left_seq/right_seq.
 */
function clientExport(result, pairs, templateSequence, format) {
  const sep = format === "tsv" ? "\t" : ","
  const templateName = result?.sequence_name || result?.sequence_id || "sequence"
  const header = [
    "pair_id", "name", "left_seq", "right_seq",
    "left_genomic_start", "left_genomic_end", "right_genomic_start", "right_genomic_end", "product_size", "product_sequence", "template_sequence",
    "left_strand", "right_strand", "genome_seqid", "coordinate_system", "template_id", "template_name",
    "left_length", "right_length", "left_tm", "right_tm", "left_gc", "right_gc", "internal_seq", "internal_start", "internal_length", "internal_tm", "internal_gc",
    "penalty", "quality", "rank", "quality_score", "primer3_score", "validation_score", "validation_status", "candidate_rank", "mismatch_count", "mismatch_rate", "left_mismatch_count", "right_mismatch_count", "left_mismatch_rate", "right_mismatch_rate",
    "compl_any", "compl_end", "left_tm_thermo", "right_tm_thermo", "left_hairpin_dg", "right_hairpin_dg", "left_hairpin_risk", "right_hairpin_risk",
    "left_homodimer_dg", "right_homodimer_dg", "left_homodimer_risk", "right_homodimer_risk", "heterodimer_dg", "heterodimer_risk", "tm_diff", "tm_diff_risk", "end_stability_left", "end_stability_right",
  ].join(sep)
  const rows = pairs.map((p, i) => {
    const leftStart = p.left_genomic_start ?? (Number(p.left_start) + 1)
    const leftEnd = p.left_genomic_end ?? p.left_end ?? (Number(p.left_start) + Number(p.left_length || 0))
    const rightStart = p.right_genomic_start ?? (Number(p.right_binding_start ?? (Number(p.right_start) - Number(p.right_length || 0) + 1)) + 1)
    const rightEnd = p.right_genomic_end ?? p.right_end ?? (Number(p.right_start) + 1)
    return [
      i + 1,
      templateName,
      p.left_seq || "",
      p.right_seq || "",
      leftStart,
      leftEnd,
      rightStart,
      rightEnd,
      p.product_size ?? "",
      p.product_sequence || "",
      templateSequence || p.template_sequence || p.product_sequence || "",
      p.left_strand || "+",
      p.right_strand || "-",
      p.genome_seqid || "",
      p.coordinate_system || "template",
      result?.sequence_id || "",
      templateName,
      p.left_length ?? "",
      p.right_length ?? "",
      p.left_tm != null ? Number(p.left_tm).toFixed(2) : "",
      p.right_tm != null ? Number(p.right_tm).toFixed(2) : "",
      p.left_gc != null ? Number(p.left_gc).toFixed(2) : "",
      p.right_gc != null ? Number(p.right_gc).toFixed(2) : "",
      p.internal_seq || "",
      p.internal_start ?? "",
      p.internal_length ?? "",
      p.internal_tm != null ? Number(p.internal_tm).toFixed(2) : "",
      p.internal_gc != null ? Number(p.internal_gc).toFixed(2) : "",
      p.pair_penalty != null ? Number(p.pair_penalty).toFixed(3) : "",
      p.quality || "",
      p.rank ?? i + 1,
      p.quality_score != null ? Number(p.quality_score).toFixed(2) : "",
      p.primer3_score != null ? Number(p.primer3_score).toFixed(2) : "",
      p.validation_score != null ? Number(p.validation_score).toFixed(2) : "",
      p.validation_status || "",
      p.candidate_rank ?? "",
      p.mismatch_count ?? "",
      p.mismatch_rate != null ? (Number(p.mismatch_rate) * 100).toFixed(2) + "%" : "",
      p.left_mismatch_count ?? "",
      p.right_mismatch_count ?? "",
      p.left_mismatch_rate != null ? (Number(p.left_mismatch_rate) * 100).toFixed(2) + "%" : "",
      p.right_mismatch_rate != null ? (Number(p.right_mismatch_rate) * 100).toFixed(2) + "%" : "",
      p.compl_any ?? "",
      p.compl_end ?? "",
      p.left_thermo?.tm ?? "",
      p.right_thermo?.tm ?? "",
      p.left_thermo?.hairpin_dg ?? "",
      p.right_thermo?.hairpin_dg ?? "",
      p.left_thermo?.hairpin_risk ?? "",
      p.right_thermo?.hairpin_risk ?? "",
      p.left_thermo?.homodimer_dg ?? "",
      p.right_thermo?.homodimer_dg ?? "",
      p.left_thermo?.homodimer_risk ?? "",
      p.right_thermo?.homodimer_risk ?? "",
      p.pair_thermo?.heterodimer_dg ?? "",
      p.pair_thermo?.heterodimer_risk ?? "",
      p.pair_thermo?.tm_diff ?? "",
      p.pair_thermo?.tm_diff_risk ?? "",
      p.pair_thermo?.end_stability_left ?? "",
      p.pair_thermo?.end_stability_right ?? "",
    ].join(sep)
  })
  const content = [header, ...rows].join("\n")
  const mime = format === "tsv" ? "text/tab-separated-values" : "text/csv"
  const blob = new Blob([content], { type: mime + ";charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = "primer_pairs." + format
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

/** Serialize the complete single-design response for a lossless JSON download. */
export function serializeDesignResult(result) {
  return JSON.stringify(result ?? {}, null, 2)
}

function clientJsonExport(result) {
  const blob = new Blob([serializeDesignResult(result)], { type: "application/json;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = "primer_design.json"
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

function viewQuality(pair) {
  try {
    sessionStorage.setItem("primer3-quality-review", JSON.stringify({
      left: pair.left_seq,
      right: pair.right_seq,
      mismatch_rate: pair.mismatch_rate ?? 0,
    }))
  } catch { /* ignore */ }
  window.location.hash = "#/quality-review"
}

function ExportDropdown({ result, pairs, jobId, templateSequence }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const hasServerXlsx = Boolean(jobId)

  useEffect(() => {
    if (!open) return undefined
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault()
        setOpen(false)
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [open])

  return (
    <div className="relative">
      <Button
        variant="outline"
        size="sm"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <Download className="h-3.5 w-3.5" />
        {t("export.download")}
        <ChevronDown className="h-3 w-3" />
      </Button>
      {open && (
        <>
          <div className="fixed inset-0 z-10" aria-hidden="true" onClick={() => setOpen(false)} />
          <div
            className="absolute right-0 top-full z-20 mt-1 w-52 overflow-hidden rounded-md border bg-popover py-1 shadow-md"
            role="menu"
            aria-label={t("export.download")}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.preventDefault()
                setOpen(false)
              }
            }}
          >
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-accent"
              onClick={() => { setOpen(false); clientExport(result, pairs, templateSequence, "csv") }}
            >
              <Download className="h-3 w-3" />
              {t("export.csv")}
            </button>
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-accent"
              onClick={() => { setOpen(false); clientExport(result, pairs, templateSequence, "tsv") }}
            >
              <Download className="h-3 w-3" />
              {t("export.tsv")}
            </button>
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-accent"
              onClick={() => { setOpen(false); clientJsonExport(result) }}
            >
              <Download className="h-3 w-3" />
              {t("export.json")}
            </button>
            <button
              type="button"
              role="menuitem"
              disabled={!hasServerXlsx}
              aria-disabled={!hasServerXlsx}
              title={t(hasServerXlsx ? "export.xlsx" : "export.xlsxUnavailable")}
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
              onClick={() => {
                if (!hasServerXlsx) return
                setOpen(false)
                downloadExport(jobId, "xlsx", "pairs")
              }}
            >
              <Download className="h-3 w-3" />
              {t(hasServerXlsx ? "export.xlsx" : "export.xlsxUnavailable")}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

/**
 * A single primer pair card.
 */
function SpecificitySummary({ specificity, status, error }) {
  const t = useT()
  if (!specificity && !status) return null
  const summary = specificity?.summary
  const localPass = specificity?.pass_count ?? specificity?.passed_count
  const isPending = !summary && !Number.isFinite(Number(localPass))
  if (["not_requested", "skipped"].includes(status)) return null
  if (status === "unavailable") {
    return <div className="rounded-md border border-amber-300 bg-amber-50/70 p-3 text-xs text-amber-900">{t("design.specificityBlastUnavailable")}{error ? `: ${error}` : ""}</div>
  }
  if (status === "failed") {
    return <div className="rounded-md border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive">{t("design.specificityGenomeFailed")}{error ? `: ${error}` : ""}</div>
  }
  if (isPending) {
    return <div className="flex items-center gap-2 rounded-md border border-primary/20 bg-primary/5 p-3 text-xs text-muted-foreground"><div className="h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent" />{t("design.specificityGenomeRunning")}</div>
  }
  if (summary) {
    const specific = Number(summary.specific_pairs || 0)
    const offTarget = Number(summary.off_target_pairs || 0)
    const total = Number(summary.pair_count || 0)
    return (
      <div className={cn("rounded-md border p-3", offTarget ? "border-amber-300 bg-amber-50/70" : "border-emerald-300 bg-emerald-50/70")}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-semibold">{t("design.specificityGenomeTitle")}</div>
          <Badge variant={offTarget ? "warning" : "success"} className="text-[10px]">{offTarget ? t("design.specificityOffTarget") : t("design.specificityUnique")}</Badge>
        </div>
        <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
          <div><span className="text-muted-foreground">{t("design.specificityChecked")}</span><strong className="ml-1">{total}</strong></div>
          <div><span className="text-muted-foreground">{t("design.specificityUniqueCount")}</span><strong className="ml-1">{specific}</strong></div>
          <div><span className="text-muted-foreground">{t("design.specificityOffTargetCount")}</span><strong className="ml-1">{offTarget}</strong></div>
        </div>
        <div className="mt-2 text-[11px] text-muted-foreground">{t("design.specificityEngineHint")}</div>
      </div>
    )
  }
  return <div className="rounded-md border border-amber-300 bg-amber-50/70 p-3 text-xs">{t("design.specificityLocalSummary", { count: Number(localPass) || 0 })}</div>
}

function PrimerPairCard({ pair, index }) {
  const t = useT()
  const [expanded, setExpanded] = useState(true)
  const [copied, setCopied] = useState(false)

  const quality = pair.quality || "poor"
  const qConfig = QUALITY_MAP[quality] || QUALITY_MAP.poor
  const QualityIcon = qConfig.icon

  const left = pair.left_thermo
  const right = pair.right_thermo
  const pairT = pair.pair_thermo
  const leftCoordinateStart = pair.left_genomic_start ?? (Number(pair.left_start) + 1)
  const leftCoordinateEnd = pair.left_genomic_end ?? pair.left_end ?? (Number(pair.left_start) + Number(pair.left_length || 0))
  const rightCoordinateStart = pair.right_genomic_start ?? (Number(pair.right_binding_start ?? (Number(pair.right_start) - Number(pair.right_length || 0) + 1)) + 1)
  const rightCoordinateEnd = pair.right_genomic_end ?? pair.right_end ?? (Number(pair.right_start) + 1)

  async function copyPair() {
    const text = `>pair_${pair.pair_id + 1}_left\n${pair.left_seq}\n>pair_${pair.pair_id + 1}_right\n${pair.right_seq}\n`
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // ignore
    }
  }

  return (
    <div className={cn("rounded-lg border p-3", qConfig.bg)}>
      <div className="flex items-start gap-3">
        <div className="mt-0.5 shrink-0">
          <QualityIcon className={cn("h-5 w-5", qConfig.iconColor)} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold">#{index + 1}</span>
            <Badge variant={qConfig.variant} className="text-[10px]">
              {t(`pair.quality.${quality}`)}
            </Badge>
            <span className="text-xs text-muted-foreground">
              {pair.product_size} {t("common.bp")}
            </span>
            <Badge variant="outline" className="text-[10px]">
              {t("quality.designScore")}: {pair.quality_score != null ? Number(pair.quality_score).toFixed(1) : "—"}
            </Badge>
            <Badge variant={pair.validation_status === "pass" ? "success" : pair.validation_status === "warning" ? "warning" : "outline"} className="text-[10px]">
              {t("design.validationScore")}: {pair.validation_score != null ? Number(pair.validation_score).toFixed(1) : "—"}
            </Badge>
            {pair.candidate_rank != null && (
              <span className="text-[10px] text-muted-foreground">{t("design.candidateRank")} #{pair.candidate_rank}</span>
            )}
            <Badge variant="outline" className="text-[10px]">
              {t("quality.mismatchRate")}: {pair.mismatch_rate != null ? `${(Number(pair.mismatch_rate) * 100).toFixed(1)}%` : "—"}
            </Badge>
            <span className="ml-auto flex items-center gap-1">
              <span className="text-xs text-muted-foreground">
                penalty {pair.pair_penalty != null ? Number(pair.pair_penalty).toFixed(2) : "—"}
              </span>
              <Button variant="ghost" size="sm" className="h-7 w-7 p-0" onClick={copyPair} title={t("pair.copyPair")}>
                {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => viewQuality(pair)}
                title={t("quality.detailedQuality")}
              >
                <BadgeCheck className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 w-7 p-0"
                onClick={() => setExpanded((v) => !v)}
                title={t("pair.thermoDetails")}
              >
                {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              </Button>
            </span>
          </div>

          {/* Primer sequences */}
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <div className="rounded-md border bg-background/60 px-2 py-1.5">
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                <span>{t("pair.leftPrimer")}</span>
                <span className="font-mono normal-case">
                  {leftCoordinateStart}..{leftCoordinateEnd} · {pair.left_length}nt · Tm {tmValue(pair.left_tm)} · GC {pair.left_gc != null ? Number(pair.left_gc).toFixed(1) : "—"}%
                </span>
              </div>
              <div className="dna-sequence mt-1 break-all text-xs" title={pair.left_seq}>{pair.left_seq}</div>
            </div>
            <div className="rounded-md border bg-background/60 px-2 py-1.5">
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                <span>{t("pair.rightPrimer")}</span>
                <span className="font-mono normal-case">
                  {rightCoordinateStart}..{rightCoordinateEnd} · {pair.right_length}nt · Tm {tmValue(pair.right_tm)} · GC {pair.right_gc != null ? Number(pair.right_gc).toFixed(1) : "—"}%
                </span>
              </div>
              <div className="dna-sequence mt-1 break-all text-xs" title={pair.right_seq}>{pair.right_seq}</div>
            </div>
            {pair.internal_seq && (
              <div className="rounded-md border bg-background/60 px-2 py-1.5 sm:col-span-2">
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                  <span>{t("pair.internalProbe")}</span>
                  <span className="font-mono normal-case">{pair.internal_seq.length}nt · Tm {tmValue(pair.internal_tm)} · GC {pair.internal_gc != null ? Number(pair.internal_gc).toFixed(1) : "—"}%</span>
                </div>
                <div className="dna-sequence mt-1 break-all text-xs" title={pair.internal_seq}>{pair.internal_seq}</div>
              </div>
            )}
          </div>

          {/* Expanded thermo details */}
          {expanded && (
            <div className="mt-3 space-y-2 border-t pt-2 text-xs">
              <div className="grid gap-2 sm:grid-cols-2">
                {left && (
                  <ThermoBlock title={t("pair.leftPrimer")} thermo={left} />
                )}
                {right && (
                  <ThermoBlock title={t("pair.rightPrimer")} thermo={right} />
                )}
              </div>
              {pairT && (
                <div className="rounded-md border bg-background/60 p-2">
                  <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {t("pair.heterodimer")} / {t("pair.tmDiff")} / {t("pair.endStability")}
                  </div>
                  <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
                    <Metric label={t("pair.heterodimer")} value={dgValue(pairT.heterodimer_dg)} risk={pairT.heterodimer_risk} />
                    <Metric label={t("pair.tmDiff")} value={pairT.tm_diff != null ? `${Number(pairT.tm_diff).toFixed(2)} °C` : "—"} risk={pairT.tm_diff_risk} />
                    <Metric label={t("pair.endStability")} value={dgValue(pairT.end_stability_left)} />
                    <Metric label="Compl any/end" value={`${Number(pair.compl_any || 0).toFixed(1)} / ${Number(pair.compl_end || 0).toFixed(1)}`} />
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function ThermoBlock({ title, thermo }) {
  const t = useT()
  return (
    <div className="rounded-md border bg-background/60 p-2">
      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</div>
      <div className="grid grid-cols-3 gap-x-3 gap-y-1">
        <Metric label={t("thermo.meltingTemp")} value={tmValue(thermo.tm)} />
        <Metric label={t("pair.hairpin")} value={dgValue(thermo.hairpin_dg)} risk={thermo.hairpin_risk} />
        <Metric label={t("pair.homodimer")} value={dgValue(thermo.homodimer_dg)} risk={thermo.homodimer_risk} />
      </div>
    </div>
  )
}

function Metric({ label, value, risk }) {
  return (
    <div className="flex flex-col">
      <span className="text-[10px] text-muted-foreground">{label}</span>
      <span className="flex items-center gap-1 font-mono text-xs">
        {value}
        {risk && risk !== "unknown" && (
          <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
            risk === "pass" && "bg-emerald-500",
            risk === "warning" && "bg-amber-500",
            risk === "high" && "bg-red-500",
          )} />
        )}
      </span>
    </div>
  )
}

/**
 * Results panel — displays design output.
 */
export default function ResultsPanel({ result, isLoading, error, className, jobId, regions, features, templateSequence }) {
  const t = useT()
  const { language } = useI18n()
  const [page, setPage] = useState(0)
  const PAGE_SIZE = 10

  const pairs = useMemo(() => result?.pairs || [], [result?.pairs])
  const totalPages = Math.max(1, Math.ceil(pairs.length / PAGE_SIZE))
  const pagedPairs = useMemo(() => {
    const start = page * PAGE_SIZE
    return pairs.slice(start, start + PAGE_SIZE)
  }, [pairs, page])

  // Reset to page 0 when new results come in
  if (page >= totalPages && pairs.length > 0) {
    setTimeout(() => setPage(0), 0)
  }

  if (isLoading) {
    return (
      <Card className={cn("", className)}>
        <CardHeader>
          <CardTitle>{t("design.resultsTitle")}</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
            <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent mr-2" />
            {t("design.designing")}
          </div>
        </CardContent>
      </Card>
    )
  }

  if (error) {
    return (
      <Card className={cn("", className)}>
        <CardHeader>
          <CardTitle>{t("design.resultsTitle")}</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
            {typeof error === "string" ? error : error?.message || t("error.unknown")}
          </div>
        </CardContent>
      </Card>
    )
  }

  if (!result) {
    return (
      <Card className={cn("", className)}>
        <CardHeader>
          <CardTitle>{t("design.resultsTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          <div className="flex flex-col items-center justify-center py-12 text-center">
            <HelpCircle className="mb-2 h-10 w-10 text-muted-foreground/40" />
            {t("design.enterSequence")}
          </div>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card className={cn("flex flex-col", className)}>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle className="flex items-center gap-2">
          {t("design.resultsTitle")}
          {pairs.length > 0 && (
            <Badge variant="outline">{t("design.pairsFound", { count: pairs.length })}</Badge>
          )}
        </CardTitle>
        {pairs.length > 0 && (
          <ExportDropdown result={result} pairs={pairs} jobId={jobId} templateSequence={templateSequence} />
        )}
      </CardHeader>
      <CardContent className="flex-1 space-y-2">
        {pairs.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-8 text-center text-sm text-muted-foreground">
            <AlertTriangle className="mb-2 h-8 w-8 text-warning" />
            {result.status === "no_primers"
              ? (result.message || t("design.noPrimers"))
              : (language === "zh" ? "等待结果..." : "Waiting for results...")}
            {result.suggestions?.length > 0 && (
              <ul className="mt-3 list-disc text-left text-xs text-muted-foreground space-y-1 pl-5">
                {result.suggestions.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <>
            {Number(result.candidate_count) > 0 && (
              <div className="flex items-center gap-2 rounded-md border border-primary/20 bg-primary/5 px-3 py-2 text-xs text-muted-foreground">
                <BadgeCheck className="h-4 w-4 shrink-0 text-primary" />
                <span>{t("design.candidateSummary", { candidate: result.candidate_count, selected: pairs.length })}</span>
              </div>
            )}

            {(result.specificity || result.specificity_status) && (
              <SpecificitySummary specificity={result.specificity} status={result.specificity_status} error={result.specificity_error} />
            )}

            {result.metrics && (
              <div className="mb-3 grid grid-cols-3 gap-2 rounded-md border bg-muted/30 p-2 text-xs">
                <div>
                  <div className="text-[10px] text-muted-foreground">{t("sequence.length")}</div>
                  <div className="font-mono font-semibold">{result.metrics.sequence_length} bp</div>
                </div>
                <div>
                  <div className="text-[10px] text-muted-foreground">{t("sequence.gcContent")}</div>
                  <div className="font-mono font-semibold">
                    {result.metrics.gc_content != null ? `${Number(result.metrics.gc_content).toFixed(1)}%` : "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-muted-foreground">N / {language === "zh" ? "非法" : "Invalid"}</div>
                  <div className="font-mono font-semibold">
                    {result.metrics.n_count ?? 0} / {result.metrics.invalid_characters ?? 0}
                  </div>
                </div>
              </div>
            )}

            <div className="space-y-2">
              {pagedPairs.map((pair, pageIndex) => (
                <PrimerPairCard key={pair.pair_id ?? pageIndex} pair={pair} index={pair.rank != null ? Number(pair.rank) - 1 : pageIndex} />
              ))}
            </div>

            {pairs.length > PAGE_SIZE && (
              <div className="flex items-center justify-center gap-2 pt-3 text-xs">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  ‹
                </Button>
                <span className="text-muted-foreground">
                  {page + 1} / {totalPages}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages - 1}
                  onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                >
                  ›
                </Button>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
