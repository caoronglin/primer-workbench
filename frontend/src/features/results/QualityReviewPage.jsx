import { useState, useEffect, useRef } from "react"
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
import { Select } from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { useT, useI18n } from "@/shared/lib/i18n"
import { useQualityAnalyze, useAnalysisExport } from "@/shared/api/hooks"
import { cn } from "@/lib/utils"
import StatusMessage from "@/shared/components/feedback/StatusMessage"

/**
 * Map numeric score 0-100 to quality tier and color.
 */
function scoreToTier(score) {
  if (score >= 90) return { tier: "excellent", color: "text-success", bg: "bg-success", label: "excellent" }
  if (score >= 75) return { tier: "good", color: "text-success", bg: "bg-success", label: "good" }
  if (score >= 60) return { tier: "acceptable", color: "text-warning", bg: "bg-warning", label: "acceptable" }
  return { tier: "poor", color: "text-destructive", bg: "bg-destructive", label: "poor" }
}

/**
 * Return color classes for a 0-1 normalized metric score.
 */
function metricColor(score) {
  if (score >= 0.85) return { bar: "bg-success", text: "text-success", dot: "bg-success" }
  if (score >= 0.6) return { bar: "bg-warning", text: "text-warning", dot: "bg-warning" }
  if (score >= 0.3) return { bar: "bg-warning", text: "text-warning", dot: "bg-warning" }
  return { bar: "bg-destructive", text: "text-destructive", dot: "bg-destructive" }
}

/** Color coding for ΔG values. */
function dgColorClass(dg) {
  if (dg == null) return "text-muted-foreground"
  if (dg >= -3) return "text-success"
  if (dg >= -6) return "text-warning"
  return "text-destructive"
}

/**
 * Color coding for the 3' end-stability risk. Only a screened-and-clean
 * `pass` may look good: `unknown` (the engine could not compute the value,
 * e.g. a failed Primer3 call or a single unavailable side) and any
 * unrecognised token are rendered neutrally with the existing
 * `--color-muted-foreground` token. Unavailable evidence must never look like
 * a pass (AGENTS.md evidence-honesty rule).
 */
function endStabilityRiskClass(risk) {
  if (risk === "high") return "text-destructive"
  if (risk === "warning") return "text-warning"
  if (risk === "pass") return "text-success"
  return "text-muted-foreground"
}

const QUALITY_STATUS_LABELS = new Set(["pass", "good", "moderate", "missing", "excellent", "ideal", "acceptable", "borderline", "poor", "warning", "high", "fail", "unknown"])

function localizeQualityLabel(t, label) {
  if (!label) return label
  const text = String(label)
  if (QUALITY_STATUS_LABELS.has(text)) return t(`quality.${text}`)
  if (text.includes("/")) {
    return text.split("/").map((part) => {
      const separator = part.indexOf(":")
      if (separator < 0) return part
      const prefix = part.slice(0, separator + 1)
      const status = part.slice(separator + 1)
      return QUALITY_STATUS_LABELS.has(status) ? prefix + t(`quality.${status}`) : part
    }).join("/")
  }
  return text
}

function riskBadgeClass(risk) {
  switch (risk) {
    case "pass":
    case "good":
    case "ideal":
    case "excellent":
      return "bg-success/10 text-success border-transparent"
    case "warning":
    case "moderate":
    case "acceptable":
    case "weak":
    case "strong":
    case "borderline":
      return "bg-warning/10 text-warning border-transparent"
    case "high":
    case "fail":
    case "poor":
    case "missing":
      return "bg-destructive/10 text-destructive border-transparent"
    default:
      return "bg-muted text-muted-foreground border-transparent"
  }
}

function formatDg(v) {
  if (v == null) return "—"
  return `${Number(v).toFixed(2)} kcal/mol`
}

function formatPositiveDg(v) {
  // Number(null) === 0, so an explicit null from the backend ("measurement
  // failed") must short-circuit to the em dash. Otherwise unavailable evidence
  // renders as a measured-looking "+0.00 kcal/mol".
  if (v == null || v === "") return "—"
  const value = Number(v)
  if (!Number.isFinite(value)) return "—"
  return `+${Math.abs(value).toFixed(2)} kcal/mol`
}

function endEnergy(thermodynamics, side) {
  const specific = thermodynamics?.[`end_stability_${side}_kcal_per_mol`]
  if (specific != null) return specific
  if (thermodynamics?.end_stability_kcal_per_mol != null) return thermodynamics.end_stability_kcal_per_mol
  return thermodynamics?.[`end_stability_${side}`]
}

function MetricCard({ icon: Icon, titleKey, score, value, label, extra }) {
  const t = useT()
  const numericScore = Number(score)
  const safeScore = Number.isFinite(numericScore) ? Math.max(0, Math.min(1, numericScore)) : 0.5
  const c = metricColor(safeScore)
  const pct = Math.round(safeScore * 100)
  return (
    <div className="rounded-lg border bg-card p-3">
      <div className="mb-1.5 flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
          <Icon className="h-3.5 w-3.5" />
          {t(titleKey)}
        </div>
        {label && (
          <Badge className={cn("text-xs", riskBadgeClass(label))}>
            {localizeQualityLabel(t, label)}
          </Badge>
        )}
      </div>
      <div className="mb-1.5 flex items-baseline justify-between">
        <span className={cn("font-mono text-sm font-semibold", c.text)}>{value}</span>
        <span className={cn("text-xs font-medium", c.text)}>{pct}%</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full transition-[width,background-color]", c.bar)} style={{ width: `${pct}%` }} />
      </div>
      {extra && <div className="mt-1.5 text-xs text-muted-foreground">{extra}</div>}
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
          <span className="text-xs uppercase tracking-wider text-muted-foreground">/ 100</span>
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
          <span className="font-mono text-xs text-muted-foreground">
            {seqInfo.length} nt · Tm {seqInfo.tm != null ? Number(seqInfo.tm).toFixed(1) : "—"}°C · GC {seqInfo.gc != null ? Number(seqInfo.gc).toFixed(1) : "—"}%
          </span>
        )}
      </div>
      <div className="mb-2 break-all font-mono text-xs">{thermo.sequence || seqInfo?.seq}</div>
      <div className="grid grid-cols-2 gap-2 text-xs">
        <div>
          <div className="text-xs text-muted-foreground">{t("pair.hairpin")}</div>
          <div className={cn("flex items-center gap-1 font-mono", dgColorClass(thermo.hairpin_dg))}>
            <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
              thermo.hairpin_severity === "ok" && "bg-success",
              thermo.hairpin_severity === "warning" && "bg-warning",
              thermo.hairpin_severity === "high" && "bg-destructive",
            )} />
            {formatDg(thermo.hairpin_dg)}
           <div className="mt-1 text-xs text-muted-foreground">Tm {thermo.hairpin_tm != null ? Number(thermo.hairpin_tm).toFixed(1) : "—"}°C · {thermo.hairpin_risk || "unknown"}</div>
          </div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">{t("pair.homodimer")}</div>
          <div className={cn("flex items-center gap-1 font-mono", dgColorClass(thermo.homodimer_dg))}>
            <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
              thermo.homodimer_severity === "ok" && "bg-success",
              thermo.homodimer_severity === "warning" && "bg-warning",
              thermo.homodimer_severity === "high" && "bg-destructive",
            )} />
            {formatDg(thermo.homodimer_dg)}
           <div className="mt-1 text-xs text-muted-foreground">Tm {thermo.homodimer_tm != null ? Number(thermo.homodimer_tm).toFixed(1) : "—"}°C · {thermo.homodimer_risk || "unknown"}</div>
          </div>
        </div>
      </div>
    </div>
  )
}


function EvidencePanels({ result }) {
  const t = useT()
  const validation = result?.assay_validation
  const features = result?.sequence_features
  if (!validation && !features) return null
  return (
    <div className="space-y-3">
      {validation && (
        <details className="rounded-lg border" open={validation.status !== "not_provided"}>
          <summary className="cursor-pointer px-3 py-2 text-sm font-semibold">{t("quality.assayValidation")} · {validation.status === "not_provided" ? t("quality.notProvided") : validation.status + (validation.score != null ? " · " + validation.score + "/100" : "")}</summary>
          <div className="border-t px-3 py-3">
            <div className="grid gap-2 sm:grid-cols-3">
              {Object.entries(validation.checks || {}).map(([key, check]) => {
                const labelKey = key === "amplicon_size" ? "productSize" : key === "standard_curve_r2" ? "r2" : key === "ntc_clean" ? "ntc" : key === "melt_curve_single_peak" ? "meltCurve" : key === "no_rt_control" ? "noRt" : key
                return (
                  <div key={key} className="rounded-md bg-muted/30 p-2 text-xs">
                    <div className="text-xs uppercase tracking-wide text-muted-foreground">{t("quality." + labelKey)}</div>
                    <div className="mt-1 font-mono font-semibold">{String(check.value)}{check.unit ? " " + check.unit : ""}</div>
                    <Badge className={cn("mt-1 text-xs", riskBadgeClass(check.label))}>{t("quality." + check.label, { defaultValue: check.label })}</Badge>
                  </div>
                )
              })}
            </div>
            {validation.status === "not_provided" && <p className="mt-2 text-xs text-muted-foreground">{t("quality.assayValidationHint")}</p>}
          </div>
        </details>
      )}
      {features && (
        <details className="rounded-lg border">
          <summary className="cursor-pointer px-3 py-2 text-sm font-semibold">{t("quality.features")}</summary>
          <div className="grid gap-2 border-t px-3 py-3 sm:grid-cols-2">
            {[['left', t("quality.left")], ['right', t("quality.right")]].map(([key, label]) => {
              const feature = features[key] || {}
              return (
                <div key={key} className="rounded-md bg-muted/30 p-2 text-xs">
                  <div className="mb-1 font-semibold">{label}</div>
                  <div className="grid grid-cols-2 gap-1 text-muted-foreground">
                    <span>{t("quality.gc5p")}: {feature.gc_5p_percent ?? "—"}%</span>
                    <span>{t("quality.gc3p")}: {feature.gc_3p_percent ?? "—"}%</span>
                    <span>{t("quality.entropy")}: {feature.normalised_entropy ?? "—"}</span>
                    <span>{t("quality.terminal")}: {feature.terminal_base || "—"}</span>
                  </div>
                </div>
              )
            })}
          </div>
        </details>
      )}
    </div>
  )
}

export default function QualityReviewPage({ initialLeft, initialRight }) {
  const t = useT()
  const { language } = useI18n()
  const [leftSeq, setLeftSeq] = useState(initialLeft || "")
  const [rightSeq, setRightSeq] = useState(initialRight || "")
  const [mvConc, setMvConc] = useState(50)
  const [dvConc, setDvConc] = useState(1.5)
  // Empty means "leave it to the engine default": the backend default depends on
  // PRIMER_LEGACY_DNTP (0.25, or 0.6 when the legacy switch is on), so the page
  // must not hard-code either value. Omitting the field keeps that switch live.
  const [dntpConc, setDntpConc] = useState("")
  const [dnaConc, setDnaConc] = useState(50)
  const [tempC, setTempC] = useState(37)
  const [annealingTempC, setAnnealingTempC] = useState(-10)
  const [dmsoConc, setDmsoConc] = useState(0)
  const [dmsoFact, setDmsoFact] = useState(0.6)
  const [formamideConc, setFormamideConc] = useState(0)
  const [tmMethod, setTmMethod] = useState("santalucia")
  const [saltCorrectionMethod, setSaltCorrectionMethod] = useState("santalucia")
  const [productSize, setProductSize] = useState("")
  const [assayType, setAssayType] = useState("qpcr")
  const [efficiencyPercent, setEfficiencyPercent] = useState("")
  const [standardCurveR2, setStandardCurveR2] = useState("")
  const [ntcClean, setNtcClean] = useState("")
  const [meltCurveSinglePeak, setMeltCurveSinglePeak] = useState("")
  const [noRtControl, setNoRtControl] = useState("")
  const [mismatchPercent, setMismatchPercent] = useState(0)
  const [inputError, setInputError] = useState("")
  const [exportError, setExportError] = useState("")
  const [result, setResult] = useState(null)

  const qualityMutation = useQualityAnalyze()
  const exportMutation = useAnalysisExport()
  const autoAnalyzedRef = useRef(false)
  const pendingAutoAnalyzeRef = useRef(false)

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
        if (data.left && data.right) pendingAutoAnalyzeRef.current = true
      }
    } catch { /* ignore */ }
  }, [initialLeft, initialRight])

  // Allow passing primers via props from ResultsPanel
  useEffect(() => {
    if (initialLeft) setLeftSeq(initialLeft)
    if (initialRight) setRightSeq(initialRight)
    if (initialLeft && initialRight) pendingAutoAnalyzeRef.current = true
  }, [initialLeft, initialRight])

  const loading = qualityMutation.isPending

  async function handleAnalyze() {
    const l = leftSeq.replace(/\s/g, "").toUpperCase()
    const r = rightSeq.replace(/\s/g, "").toUpperCase()
    const mismatch = Number(mismatchPercent)
    const invalid = Array.from(new Set([...l, ...r].filter((base) => !/[ACGT]/.test(base)))).sort()
    if (invalid.length > 0) {
      setInputError(language === "zh" ? `仅支持 A/C/G/T；发现：${invalid.join(", ")}` : `Only unambiguous A/C/G/T bases are supported; found: ${invalid.join(", ")}`)
      return
    }
    setInputError("")
    if (!l || !r || l.length < 10 || r.length < 10) return
    try {
       const res = await qualityMutation.mutateAsync({
         left_sequence: l,
         right_sequence: r,
         mv_conc: Number(mvConc),
         dv_conc: Number(dvConc),
         dntp_conc: dntpConc === "" ? undefined : Number(dntpConc),
         dna_conc: Number(dnaConc),
         temp_c: Number(tempC),
         annealing_temp_c: Number(annealingTempC),
         dmso_conc: Number(dmsoConc),
         dmso_fact: Number(dmsoFact),
         formamide_conc: Number(formamideConc),
         tm_method: tmMethod,
         salt_correction_method: saltCorrectionMethod,
         mismatch_rate: Number.isFinite(mismatch) ? Math.min(100, Math.max(0, mismatch)) / 100 : 0,
         product_size: productSize === "" ? undefined : Number(productSize),
         assay_type: assayType,
         efficiency_percent: efficiencyPercent === "" ? undefined : Number(efficiencyPercent),
         standard_curve_r2: standardCurveR2 === "" ? undefined : Number(standardCurveR2),
         ntc_clean: ntcClean === "" ? undefined : ntcClean === "true",
         melt_curve_single_peak: meltCurveSinglePeak === "" ? undefined : meltCurveSinglePeak === "true",
         no_rt_control: noRtControl === "" ? undefined : noRtControl === "true",
       })
       setResult(res)
    } catch (err) {
      console.error("Quality analysis failed:", err)
    }
  }

  // Auto-run the analysis when primers were handed off from the results panel
  // (sessionStorage) or passed via props, exactly once. StrictMode remounts and
  // unrelated re-renders must not queue a second request.
  useEffect(() => {
    if (autoAnalyzedRef.current || !pendingAutoAnalyzeRef.current) return
    const hasLeft = leftSeq.replace(/\s/g, "").length >= 10
    const hasRight = rightSeq.replace(/\s/g, "").length >= 10
    if (!hasLeft || !hasRight) return
    autoAnalyzedRef.current = true
    pendingAutoAnalyzeRef.current = false
    handleAnalyze()
    // handleAnalyze closes over the current form state and changes every render;
    // the refs above already guarantee a single invocation.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leftSeq, rightSeq])

  async function handleExport() {
    if (!result) return
    setExportError("")
    try {
      const exported = await exportMutation.mutateAsync({ result, analysisType: "quality-review" })
      const url = URL.createObjectURL(exported.blob)
      const link = document.createElement("a")
      link.href = url
      link.download = exported.filename || "primer-quality-review.xlsx"
      // Firefox and Safari ignore a click on an anchor that is not in the
      // document, so the download silently does nothing there.
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch (err) {
      console.error("Quality export failed:", err)
      setExportError(err?.message || String(err))
    }
  }

  const cleanLeft = leftSeq.replace(/\s/g, "").toUpperCase()
  const cleanRight = rightSeq.replace(/\s/g, "").toUpperCase()
  const canAnalyze = cleanLeft.length >= 10 && cleanRight.length >= 10 && !loading

  return (
    <div className="page-shell grid gap-4 lg:grid-cols-[minmax(0,440px)_1fr]">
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
              <Label htmlFor="quality-left-sequence" className="text-xs">{t("quality.leftLabel")}</Label>
              <Textarea
                id="quality-left-sequence"
                className="mono min-h-[60px] text-xs"
                placeholder={t("quality.placeholder")}
                value={leftSeq}
                onChange={(e) => setLeftSeq(e.target.value)}
                spellCheck={false}
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="quality-right-sequence" className="text-xs">{t("quality.rightLabel")}</Label>
              <Textarea
                id="quality-right-sequence"
                className="mono min-h-[60px] text-xs"
                placeholder={t("quality.placeholder")}
                value={rightSeq}
                onChange={(e) => setRightSeq(e.target.value)}
                spellCheck={false}
              />
            </div>

            {inputError && <StatusMessage type="error" title={t("status.error")}>{inputError}</StatusMessage>}

            <div className="grid gap-1.5 rounded-md border bg-muted/20 p-2">
              <Label htmlFor="quality-mismatch-rate" className="text-xs">{t("quality.mismatchRate")} (%)</Label>
              <Input id="quality-mismatch-rate" type="number" min="0" max="100" step="0.1" value={mismatchPercent} onChange={(e) => setMismatchPercent(e.target.value)} />
              <p className="text-xs leading-relaxed text-muted-foreground">{t("quality.mismatchRateHint")}</p>
            </div>

            {/* Advanced thermo params - compact */}
            <details className="rounded-md border p-2">
              <summary className="cursor-pointer text-xs font-semibold text-muted-foreground hover:text-foreground">
                {t("thermo.advancedParams")}
              </summary>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <div className="grid gap-1">
                  <Label htmlFor="quality-mv-conc" className="text-xs">{t("thermo.mvConc")}</Label>
                  <Input id="quality-mv-conc" type="number" value={mvConc} onChange={(e) => setMvConc(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-dv-conc" className="text-xs">{t("thermo.dvConc")}</Label>
                  <Input id="quality-dv-conc" type="number" step="0.1" value={dvConc} onChange={(e) => setDvConc(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-dntp-conc" className="text-xs">{t("thermo.dntpConc")}</Label>
                  <Input id="quality-dntp-conc" type="number" step="0.1" value={dntpConc} placeholder={t("quality.notProvided")} onChange={(e) => setDntpConc(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-dna-conc" className="text-xs">{t("thermo.dnaConc")}</Label>
                  <Input id="quality-dna-conc" type="number" value={dnaConc} onChange={(e) => setDnaConc(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-temp-c" className="text-xs">{t("thermo.tempC")}</Label>
                  <Input id="quality-temp-c" type="number" step="0.5" value={tempC} onChange={(e) => setTempC(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-annealing-temp-c" className="text-xs">{t("thermo.annealingTempC")}</Label>
                  <Input id="quality-annealing-temp-c" type="number" step="0.5" value={annealingTempC} onChange={(e) => setAnnealingTempC(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-dmso-conc" className="text-xs">{t("thermo.dmsoConc")}</Label>
                  <Input id="quality-dmso-conc" type="number" min="0" max="20" step="0.1" value={dmsoConc} onChange={(e) => setDmsoConc(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-formamide-conc" className="text-xs">{t("thermo.formamideConc")}</Label>
                  <Input id="quality-formamide-conc" type="number" min="0" max="10" step="0.01" value={formamideConc} onChange={(e) => setFormamideConc(e.target.value)} />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-tm-model" className="text-xs">{t("thermo.tmModel")}</Label>
                  <Select id="quality-tm-model" value={tmMethod} onChange={(e) => setTmMethod(e.target.value)}><option value="santalucia">SantaLucia</option><option value="breslauer">Breslauer</option></Select>
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-salt-model" className="text-xs">{t("thermo.saltModel")}</Label>
                  <Select id="quality-salt-model" value={saltCorrectionMethod} onChange={(e) => setSaltCorrectionMethod(e.target.value)}><option value="santalucia">SantaLucia</option><option value="owczarzy">Owczarzy</option><option value="schildkraut">Schildkraut</option></Select>
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="quality-dmso-factor" className="text-xs">{t("thermo.dmsoFactor")}</Label>
                  <Input id="quality-dmso-factor" type="number" min="0.01" max="2" step="0.01" value={dmsoFact} onChange={(e) => setDmsoFact(e.target.value)} />
                </div>
              </div>
            </details>

            <details className="rounded-md border p-2">
              <summary className="cursor-pointer text-xs font-semibold text-muted-foreground hover:text-foreground">{t("quality.assayValidation")}</summary>
              <p className="mt-2 text-xs text-muted-foreground">{t("quality.assayValidationHint")}</p>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <div className="grid gap-1"><Label htmlFor="quality-assay-type" className="text-xs">{t("quality.assayType")}</Label><Select id="quality-assay-type" value={assayType} onChange={(e) => setAssayType(e.target.value)}><option value="qpcr">qPCR</option><option value="standard_pcr">Standard PCR</option></Select></div>
                <div className="grid gap-1"><Label htmlFor="quality-product-size" className="text-xs">{t("quality.productSize")}</Label><Input id="quality-product-size" type="number" min="1" value={productSize} onChange={(e) => setProductSize(e.target.value)} /></div>
                <div className="grid gap-1"><Label htmlFor="quality-efficiency" className="text-xs">{t("quality.efficiency")}</Label><Input id="quality-efficiency" type="number" min="0" step="0.1" value={efficiencyPercent} onChange={(e) => setEfficiencyPercent(e.target.value)} placeholder="90–110" /></div>
                <div className="grid gap-1"><Label htmlFor="quality-r2" className="text-xs">{t("quality.r2")}</Label><Input id="quality-r2" type="number" min="0" max="1" step="0.001" value={standardCurveR2} onChange={(e) => setStandardCurveR2(e.target.value)} placeholder="≥0.95" /></div>
                <div className="grid gap-1"><Label htmlFor="quality-ntc" className="text-xs">{t("quality.ntc")}</Label><Select id="quality-ntc" value={ntcClean} onChange={(e) => setNtcClean(e.target.value)}><option value="">{t("quality.notProvided")}</option><option value="true">{t("quality.pass")}</option><option value="false">{t("quality.high")}</option></Select></div>
                <div className="grid gap-1"><Label htmlFor="quality-melt-curve" className="text-xs">{t("quality.meltCurve")}</Label><Select id="quality-melt-curve" value={meltCurveSinglePeak} onChange={(e) => setMeltCurveSinglePeak(e.target.value)}><option value="">{t("quality.notProvided")}</option><option value="true">{t("quality.pass")}</option><option value="false">{t("quality.high")}</option></Select></div>
                <div className="grid gap-1"><Label htmlFor="quality-no-rt" className="text-xs">{t("quality.noRt")}</Label><Select id="quality-no-rt" value={noRtControl} onChange={(e) => setNoRtControl(e.target.value)}><option value="">{t("quality.notProvided")}</option><option value="true">{t("quality.pass")}</option><option value="false">{t("quality.high")}</option></Select></div>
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
              <StatusMessage type="error" title={t("status.error")}>
                {qualityMutation.error?.message || String(qualityMutation.error)}
              </StatusMessage>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Right: results */}
      <div className="min-w-0 space-y-4">
        {exportError && (
          <StatusMessage type="error" title={t("status.error")} onDismiss={() => setExportError("")}>
            {exportError}
          </StatusMessage>
        )}

        {loading && !result && (
          <Card>
            <CardContent className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
              <div className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent" />
              {t("quality.analyzing")}
            </CardContent>
          </Card>
        )}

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
            <div className="grid gap-2 text-xs sm:grid-cols-4">
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-success" />{t("quality.legendExcellent")}</div>
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-warning" />{t("quality.legendAcceptable")}</div>
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-warning" />{t("quality.legendWarning")}</div>
              <div className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-destructive" />{t("quality.legendPoor")}</div>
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
                <div className="space-y-2">
                  <ScoreGauge score={result.overall_score} />
                  <div className="grid grid-cols-2 gap-2 text-center text-xs">
                    <div className="rounded-md border px-2 py-1"><div className="text-muted-foreground">{t("quality.primerScore")}</div><div className="font-mono font-semibold">{Number(result.primer_score ?? result.overall_score).toFixed(1)}</div></div>
                    <div className="rounded-md border px-2 py-1"><div className="text-muted-foreground">{t("quality.validationScore")}</div><div className="font-mono font-semibold">{result.assay_validation?.score != null ? Number(result.assay_validation.score).toFixed(1) : t("quality.notProvided")}</div></div>
                  </div>
                </div>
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
                    <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {t("pair.heterodimer")} / {t("quality.tmDiff")} / {t("quality.endStability")}
                    </div>
                    <div className="grid grid-cols-3 gap-3 text-xs">
                      <div>
                        <div className="text-xs text-muted-foreground">{t("pair.heterodimer")}</div>
                        <div className={cn("flex items-center gap-1 font-mono font-semibold",
                          dgColorClass(result.thermodynamics.heterodimer_dg))}>
                          <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
                            result.thermodynamics.heterodimer_severity === "ok" && "bg-success",
                            result.thermodynamics.heterodimer_severity === "warning" && "bg-warning",
                            result.thermodynamics.heterodimer_severity === "high" && "bg-destructive",
                          )} />
                          {formatDg(result.thermodynamics.heterodimer_dg)}
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-muted-foreground">{t("quality.tmDiff")}</div>
                        <div className={cn("flex items-center gap-1 font-mono font-semibold",
                          result.sequences.tm_diff != null && result.sequences.tm_diff <= 2 ? "text-success" :
                          result.sequences.tm_diff != null && result.sequences.tm_diff <= 3 ? "text-warning" : "text-destructive")}>
                          {result.sequences.tm_diff != null ? `${Number(result.sequences.tm_diff).toFixed(2)} °C` : "—"}
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-muted-foreground">{t("quality.endStability")}</div>
                        <div className={cn("font-mono font-semibold", endStabilityRiskClass(result.thermodynamics.end_stability_risk))}>
                          {`L: ${formatPositiveDg(endEnergy(result.thermodynamics, "left"))} / R: ${formatPositiveDg(endEnergy(result.thermodynamics, "right"))}`}
                        </div>
                        <div className="text-xs text-muted-foreground">{result.thermodynamics.end_stability_risk || "unknown"} · {t("quality.endStabilityThreshold")}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>

            <EvidencePanels result={result} />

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
                     extra={t("quality.gcClampScreening")}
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
                    value={`L: ${formatPositiveDg(result.metrics.end_stability.left_value ?? result.metrics.end_stability.value ?? result.metrics.end_stability.dg)} / R: ${formatPositiveDg(result.metrics.end_stability.right_value ?? result.metrics.end_stability.value ?? result.metrics.end_stability.dg)}`}
                    label={result.metrics.end_stability.label}
                    extra={t("quality.endStabilityHint")}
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
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" />
                      ) : rec.toLowerCase().includes("consider") || rec.includes("may") || rec.includes("略") || rec.includes("可") ? (
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
                      ) : (
                        <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" />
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
