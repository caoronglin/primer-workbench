import { useState, useEffect } from "react"
import {
  Search,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Info,
  Activity,
  Dna,
  Gauge,
  Download,
  Target,
  Zap,
  Shield,
  Link2,
  Scissors,
} from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { useT, useI18n } from "@/shared/lib/i18n"
import { useQualityAnalyze, useAnalysisExport } from "@/shared/api/hooks"
import { cn } from "@/lib/utils"

/**
 * Map numeric score 0-100 to quality tier and color.
 */
function scoreToTier(score) {
  if (score >= 90) return { tier: "excellent", color: "text-emerald-600", bg: "bg-emerald-500", label: "excellent" }
  if (score >= 75) return { tier: "good", color: "text-emerald-700", bg: "bg-emerald-400", label: "good" }
  if (score >= 60) return { tier: "acceptable", color: "text-amber-600", bg: "bg-amber-400", label: "acceptable" }
  return { tier: "poor", color: "text-red-600", bg: "bg-red-500", label: "poor" }
}

/**
 * Return color classes for a 0-1 normalized metric score.
 */
function metricColor(score) {
  if (score >= 0.85) return { bar: "bg-emerald-500", text: "text-emerald-700", dot: "bg-emerald-500" }
  if (score >= 0.6) return { bar: "bg-amber-500", text: "text-amber-700", dot: "bg-amber-500" }
  if (score >= 0.3) return { bar: "bg-orange-500", text: "text-orange-700", dot: "bg-orange-500" }
  return { bar: "bg-red-500", text: "text-red-700", dot: "bg-red-500" }
}

/** Color coding for ΔG values. */
function dgColorClass(dg) {
  if (dg == null) return "text-muted-foreground"
  if (dg >= -3) return "text-emerald-600"
  if (dg >= -6) return "text-amber-600"
  return "text-red-600"
}

function riskBadgeClass(risk) {
  switch (risk) {
    case "pass":
    case "good":
    case "ideal":
    case "excellent":
      return "bg-emerald-100 text-emerald-800 border-transparent"
    case "warning":
    case "moderate":
    case "acceptable":
    case "weak":
    case "strong":
    case "borderline":
      return "bg-amber-100 text-amber-800 border-transparent"
    case "high":
    case "fail":
    case "poor":
    case "missing":
      return "bg-red-100 text-red-800 border-transparent"
    default:
      return "bg-muted text-muted-foreground border-transparent"
  }
}

function formatDg(v) {
  if (v == null) return "—"
  return `${Number(v).toFixed(2)} kcal/mol`
}

function MetricCard({ icon: Icon, titleKey, score, value, label, extra }) {
  const t = useT()
  const c = metricColor(score)
  const pct = Math.round(score * 100)
  return (
    <div className="rounded-lg border bg-card p-3">
      <div className="mb-1.5 flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
          <Icon className="h-3.5 w-3.5" />
          {t(titleKey)}
        </div>
        {label && (
          <Badge className={cn("text-[10px]", riskBadgeClass(label))}>
            {t(`quality.${label}`, { defaultValue: label })}
          </Badge>
        )}
      </div>
      <div className="mb-1.5 flex items-baseline justify-between">
        <span className={cn("font-mono text-sm font-semibold", c.text)}>{value}</span>
        <span className={cn("text-xs font-medium", c.text)}>{pct}%</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full transition-all", c.bar)} style={{ width: `${pct}%` }} />
      </div>
      {extra && <div className="mt-1.5 text-[11px] text-muted-foreground">{extra}</div>}
    </div>
  )
}

function ScoreGauge({ score }) {
  const t = useT()
  const tier = scoreToTier(score)
  const circumference = 2 * Math.PI * 52
  const offset = circumference - (score / 100) * circumference

  return (
    <div className="flex flex-col items-center">
      <div className="relative">
        <svg width="140" height="140" className="-rotate-90">
          <circle cx="70" cy="70" r="52" fill="none" stroke="currentColor" className="text-muted/30" strokeWidth="10" />
          <circle
            cx="70"
            cy="70"
            r="52"
            fill="none"
            strokeWidth="10"
            strokeLinecap="round"
            className={tier.bg}
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            style={{ transition: "stroke-dashoffset 0.6s ease" }}
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className={cn("text-3xl font-bold", tier.color)}>{score.toFixed(0)}</span>
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">/ 100</span>
        </div>
      </div>
      <Badge className={cn("mt-2 text-xs", riskBadgeClass(tier.tier))}>
        {t(`pair.quality.${tier.tier}`)}
      </Badge>
    </div>
  )
}

function PrimerThermoPanel({ title, thermo, seqInfo }) {
  const t = useT()
  if (!thermo) return null
  return (
    <div className="rounded-md border p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</span>
        {seqInfo && (
          <span className="font-mono text-[10px] text-muted-foreground">
            {seqInfo.length} nt · Tm {seqInfo.tm != null ? Number(seqInfo.tm).toFixed(1) : "—"}°C · GC {seqInfo.gc != null ? Number(seqInfo.gc).toFixed(1) : "—"}%
          </span>
        )}
      </div>
      <div className="mb-2 break-all font-mono text-xs">{thermo.sequence || seqInfo?.seq}</div>
      <div className="grid grid-cols-2 gap-2 text-xs">
        <div>
          <div className="text-[10px] text-muted-foreground">{t("pair.hairpin")}</div>
          <div className={cn("flex items-center gap-1 font-mono", dgColorClass(thermo.hairpin_dg))}>
            <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
              thermo.hairpin_risk === "pass" && "bg-emerald-500",
              thermo.hairpin_risk === "warning" && "bg-amber-500",
              thermo.hairpin_risk === "high" && "bg-red-500",
            )} />
            {formatDg(thermo.hairpin_dg)}
          </div>
        </div>
        <div>
          <div className="text-[10px] text-muted-foreground">{t("pair.homodimer")}</div>
          <div className={cn("flex items-center gap-1 font-mono", dgColorClass(thermo.homodimer_dg))}>
            <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
              thermo.homodimer_risk === "pass" && "bg-emerald-500",
              thermo.homodimer_risk === "warning" && "bg-amber-500",
              thermo.homodimer_risk === "high" && "bg-red-500",
            )} />
            {formatDg(thermo.homodimer_dg)}
          </div>
        </div>
      </div>
    </div>
  )
}

export default function QualityReviewPage({ initialLeft, initialRight }) {
  const t = useT()
  const { language } = useI18n()
  const [leftSeq, setLeftSeq] = useState(initialLeft || "")
  const [rightSeq, setRightSeq] = useState(initialRight || "")
  const [mvConc, setMvConc] = useState(50)
  const [dvConc, setDvConc] = useState(0)
  const [dntpConc, setDntpConc] = useState(0)
  const [dnaConc, setDnaConc] = useState(50)
  const [tempC, setTempC] = useState(37)
  const [mismatchPercent, setMismatchPercent] = useState(0)
  const [result, setResult] = useState(null)

  const qualityMutation = useQualityAnalyze()
  const exportMutation = useAnalysisExport()

  // Read from sessionStorage if navigated from ResultsPanel
  useEffect(() => {
    if (initialLeft || initialRight) return
    try {
      const stored = sessionStorage.getItem("primer3-quality-review")
      if (stored) {
        const data = JSON.parse(stored)
        if (data.left) setLeftSeq(data.left)
        if (data.right) setRightSeq(data.right)
        if (data.mismatch_rate != null) setMismatchPercent(Number(data.mismatch_rate) * 100)
        sessionStorage.removeItem("primer3-quality-review")
      }
    } catch { /* ignore */ }
  }, [initialLeft, initialRight])

  // Allow passing primers via props from ResultsPanel
  useEffect(() => {
    if (initialLeft) setLeftSeq(initialLeft)
    if (initialRight) setRightSeq(initialRight)
  }, [initialLeft, initialRight])

  const loading = qualityMutation.isPending

  async function handleAnalyze() {
    const l = leftSeq.replace(/\s/g, "").toUpperCase()
    const r = rightSeq.replace(/\s/g, "").toUpperCase()
    const mismatch = Number(mismatchPercent)
    if (!l || !r || l.length < 10 || r.length < 10) return
    try {
      const res = await qualityMutation.mutateAsync({
        left_sequence: l,
        right_sequence: r,
        mv_conc: Number(mvConc),
        dv_conc: Number(dvConc),
        dntp_conc: Number(dntpConc),
        dna_conc: Number(dnaConc),
        temp_c: Number(tempC),
        mismatch_rate: Number.isFinite(mismatch) ? Math.min(100, Math.max(0, mismatch)) / 100 : 0,
      })
      setResult(res)
    } catch (err) {
      console.error("Quality analysis failed:", err)
    }
  }

  async function handleExport() {
    if (!result) return
    try {
      const exported = await exportMutation.mutateAsync({ result, analysisType: "quality-review" })
      const url = URL.createObjectURL(exported.blob)
      const link = document.createElement("a")
      link.href = url
      link.download = exported.filename || "primer-quality-review.xlsx"
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      console.error("Quality export failed:", err)
    }
  }

  const cleanLeft = leftSeq.replace(/\s/g, "").toUpperCase()
  const cleanRight = rightSeq.replace(/\s/g, "").toUpperCase()
  const canAnalyze = cleanLeft.length >= 10 && cleanRight.length >= 10 && !loading

  return (
    <div className="grid gap-4 p-6 lg:grid-cols-[minmax(0,420px)_1fr]">
      {/* Left: input */}
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <Activity className="h-5 w-5" />
              {t("quality.title")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-2">
              <Label className="text-xs">{t("quality.leftLabel")}</Label>
              <Textarea
                className="mono min-h-[60px] text-xs"
                placeholder={t("quality.placeholder")}
                value={leftSeq}
                onChange={(e) => setLeftSeq(e.target.value)}
                spellCheck={false}
              />
            </div>
            <div className="grid gap-2">
              <Label className="text-xs">{t("quality.rightLabel")}</Label>
              <Textarea
                className="mono min-h-[60px] text-xs"
                placeholder={t("quality.placeholder")}
                value={rightSeq}
                onChange={(e) => setRightSeq(e.target.value)}
                spellCheck={false}
              />
            </div>

            <div className="grid gap-1.5 rounded-md border bg-muted/20 p-2">
              <Label className="text-xs">{t("quality.mismatchRate")} (%)</Label>
              <Input type="number" min="0" max="100" step="0.1" value={mismatchPercent} onChange={(e) => setMismatchPercent(e.target.value)} className="h-8 text-xs" />
              <p className="text-[11px] leading-relaxed text-muted-foreground">{t("quality.mismatchRateHint")}</p>
            </div>

            {/* Advanced thermo params - compact */}
            <details className="rounded-md border p-2">
              <summary className="cursor-pointer text-xs font-semibold text-muted-foreground hover:text-foreground">
                {t("thermo.advancedParams")}
              </summary>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <div className="grid gap-1">
                  <Label className="text-[10px]">{t("thermo.mvConc")}</Label>
                  <Input type="number" value={mvConc} onChange={(e) => setMvConc(e.target.value)} className="h-7 text-xs" />
                </div>
                <div className="grid gap-1">
                  <Label className="text-[10px]">{t("thermo.dvConc")}</Label>
                  <Input type="number" step="0.1" value={dvConc} onChange={(e) => setDvConc(e.target.value)} className="h-7 text-xs" />
                </div>
                <div className="grid gap-1">
                  <Label className="text-[10px]">{t("thermo.dntpConc")}</Label>
                  <Input type="number" step="0.1" value={dntpConc} onChange={(e) => setDntpConc(e.target.value)} className="h-7 text-xs" />
                </div>
                <div className="grid gap-1">
                  <Label className="text-[10px]">{t("thermo.dnaConc")}</Label>
                  <Input type="number" value={dnaConc} onChange={(e) => setDnaConc(e.target.value)} className="h-7 text-xs" />
                </div>
                <div className="grid gap-1">
                  <Label className="text-[10px]">{t("thermo.tempC")}</Label>
                  <Input type="number" step="0.5" value={tempC} onChange={(e) => setTempC(e.target.value)} className="h-7 text-xs" />
                </div>
              </div>
            </details>

            <Button onClick={handleAnalyze} disabled={!canAnalyze} className="w-full gap-2">
              {loading ? (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-primary-foreground border-t-transparent" />
              ) : (
                <Search className="h-4 w-4" />
              )}
              {loading ? t("quality.analyzing") : t("quality.analyze")}
            </Button>

            {qualityMutation.isError && (
              <div className="rounded-md border border-red-200 bg-red-50 p-2 text-xs text-red-700">
                {qualityMutation.error?.message || String(qualityMutation.error)}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Right: results */}
      <div className="min-w-0 space-y-4">
        {!result && !loading && (
          <Card>
            <CardContent className="flex flex-col items-center justify-center py-16 text-center text-sm text-muted-foreground">
              <Gauge className="mb-3 h-12 w-12 text-muted-foreground/40" />
              {t("quality.selectHint")}
            </CardContent>
          </Card>
        )}

        <Card>
          <CardContent className="py-3">
            <div className="mb-2 text-xs font-semibold">{t("quality.colorLegend")}</div>
            <div className="grid gap-2 text-[11px] sm:grid-cols-4">
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />{t("quality.legendExcellent")}</div>
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-amber-500" />{t("quality.legendAcceptable")}</div>
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-orange-500" />{t("quality.legendWarning")}</div>
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-red-500" />{t("quality.legendPoor")}</div>
            </div>
          </CardContent>
        </Card>

        {result && (
          <>
            {/* Overall score */}
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Gauge className="h-4 w-4" />
                  {t("quality.overallScore")}
                </CardTitle>
                <Button type="button" variant="outline" size="sm" className="gap-1.5" onClick={handleExport} disabled={exportMutation.isPending}>
                  <Download className="h-3.5 w-3.5" />{exportMutation.isPending ? t("exporting") : t("export.xlsx")}
                </Button>
              </CardHeader>
              <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center sm:gap-8">
                <ScoreGauge score={result.overall_score} />
                <div className="flex-1 space-y-3">
                  {/* Primer sequences */}
                  <div className="grid gap-2">
                    <PrimerThermoPanel
                      title={t("quality.left")}
                      thermo={result.thermodynamics.left}
                      seqInfo={{
                        seq: result.sequences.left,
                        length: result.sequences.left_length,
                        tm: result.sequences.left_tm,
                        gc: result.sequences.left_gc,
                      }}
                    />
                    <PrimerThermoPanel
                      title={t("quality.right")}
                      thermo={result.thermodynamics.right}
                      seqInfo={{
                        seq: result.sequences.right,
                        length: result.sequences.right_length,
                        tm: result.sequences.right_tm,
                        gc: result.sequences.right_gc,
                      }}
                    />
                  </div>
                  {/* Pair thermo */}
                  <div className="rounded-md border bg-muted/20 p-3">
                    <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                      {t("pair.heterodimer")} / {t("quality.tmDiff")} / {t("quality.endStability")}
                    </div>
                    <div className="grid grid-cols-3 gap-3 text-xs">
                      <div>
                        <div className="text-[10px] text-muted-foreground">{t("pair.heterodimer")}</div>
                        <div className={cn("flex items-center gap-1 font-mono font-semibold",
                          dgColorClass(result.thermodynamics.heterodimer_dg))}>
                          <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
                            result.thermodynamics.heterodimer_risk === "pass" && "bg-emerald-500",
                            result.thermodynamics.heterodimer_risk === "warning" && "bg-amber-500",
                            result.thermodynamics.heterodimer_risk === "high" && "bg-red-500",
                          )} />
                          {formatDg(result.thermodynamics.heterodimer_dg)}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-muted-foreground">{t("quality.tmDiff")}</div>
                        <div className={cn("flex items-center gap-1 font-mono font-semibold",
                          result.sequences.tm_diff != null && result.sequences.tm_diff <= 2 ? "text-emerald-600" :
                          result.sequences.tm_diff != null && result.sequences.tm_diff <= 3 ? "text-amber-600" : "text-red-600")}>
                          {result.sequences.tm_diff != null ? `${Number(result.sequences.tm_diff).toFixed(2)} °C` : "—"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-muted-foreground">{t("quality.endStability")}</div>
                        <div className={cn("font-mono font-semibold", dgColorClass(result.thermodynamics.end_stability_left))}>
                          {formatDg(result.thermodynamics.end_stability_left)}
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Metric breakdown */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Target className="h-4 w-4" />
                  {t("quality.metrics")}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  <MetricCard
                    icon={Dna}
                    titleKey="quality.mismatchRate"
                    score={result.metrics.mismatch_rate.score}
                    value={`${(Number(result.metrics.mismatch_rate.value) * 100).toFixed(1)}%`}
                    label={result.metrics.mismatch_rate.label}
                    extra={t("quality.mismatchRateHint")}
                  />
                  <MetricCard
                    icon={Dna}
                    titleKey="quality.tmMatch"
                    score={result.metrics.tm_match.score}
                    value={result.sequences.tm_diff != null ? `${Number(result.sequences.tm_diff).toFixed(2)} °C` : "—"}
                    label={result.metrics.tm_match.label}
                  />
                  <MetricCard
                    icon={Gauge}
                    titleKey="quality.gcContent"
                    score={result.metrics.gc_content.score}
                    value={`L: ${result.sequences.left_gc}% / R: ${result.sequences.right_gc}%`}
                    label={result.metrics.gc_content.label}
                  />
                  <MetricCard
                    icon={Shield}
                    titleKey="quality.gcClamp"
                    score={result.metrics.gc_clamp.score}
                    value={`L: ${t(`quality.${result.metrics.gc_clamp.left}`)} / R: ${t(`quality.${result.metrics.gc_clamp.right}`)}`}
                    label={result.metrics.gc_clamp.label}
                    extra={language === "zh" ? "3'端 G/C 钳提高特异性" : "G/C clamp at 3' end improves specificity"}
                  />
                  <MetricCard
                    icon={Scissors}
                    titleKey="quality.polyX"
                    score={result.metrics.poly_x.score}
                    value={`L: ${result.metrics.poly_x.left.max_run}×${result.metrics.poly_x.left.base || "-"} / R: ${result.metrics.poly_x.right.max_run}×${result.metrics.poly_x.right.base || "-"}`}
                    label={result.metrics.poly_x.label}
                  />
                  <MetricCard
                    icon={Zap}
                    titleKey="quality.primerLength"
                    score={result.metrics.length.score}
                    value={`L: ${result.sequences.left_length} / R: ${result.sequences.right_length} nt`}
                    label={result.metrics.length.label}
                  />
                  <MetricCard
                    icon={Link2}
                    titleKey="quality.hairpin"
                    score={result.metrics.hairpin.score}
                    value={`L: ${formatDg(result.metrics.hairpin.left_dg)} / R: ${formatDg(result.metrics.hairpin.right_dg)}`}
                    label={result.metrics.hairpin.label}
                  />
                  <MetricCard
                    icon={Link2}
                    titleKey="quality.homodimer"
                    score={result.metrics.homodimer.score}
                    value={`L: ${formatDg(result.metrics.homodimer.left_dg)} / R: ${formatDg(result.metrics.homodimer.right_dg)}`}
                    label={result.metrics.homodimer.label}
                  />
                  <MetricCard
                    icon={Link2}
                    titleKey="quality.heterodimer"
                    score={result.metrics.heterodimer.score}
                    value={formatDg(result.metrics.heterodimer.dg)}
                    label={result.metrics.heterodimer.label}
                  />
                  <MetricCard
                    icon={Activity}
                    titleKey="quality.endStability"
                    score={result.metrics.end_stability.score}
                    value={formatDg(result.metrics.end_stability.dg)}
                    label={result.metrics.end_stability.label}
                    extra={language === "zh" ? "理想范围 -4 至 -10 kcal/mol" : "Ideal range -4 to -10 kcal/mol"}
                  />
                </div>
              </CardContent>
            </Card>

            {/* Recommendations */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Info className="h-4 w-4" />
                  {t("quality.recommendations")}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-2">
                  {result.recommendations.map((rec, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm">
                      {rec.toLowerCase().includes("passes") || rec.includes("适合") ? (
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
                      ) : rec.toLowerCase().includes("consider") || rec.includes("may") || rec.includes("略") || rec.includes("可") ? (
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
                      ) : (
                        <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-500" />
                      )}
                      <span>{rec}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </div>
  )
}
