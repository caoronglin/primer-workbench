import { useEffect, useState } from "react"
import { Controller, useForm } from "react-hook-form"
import { Play, RotateCcw, Beaker, AlertTriangle, CheckCircle2, HelpCircle, XCircle, Download } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { Input } from "@/components/ui/input"
import { Select } from "@/components/ui/select"
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs"
import { useT, useI18n } from "@/shared/lib/i18n"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useThermoCheck, useAnalysisExport } from "@/shared/api/hooks"
import { sanitizeSequence } from "@/shared/lib/sequence-utils"
import { cn } from "@/lib/utils"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"

function riskColor(risk) {
  switch (risk) {
    case "pass": return "text-success bg-success/10 border-success/30"
    case "warning": return "text-warning bg-warning/10 border-warning/30"
    case "high": return "text-destructive bg-destructive/10 border-destructive/30"
    default: return "text-muted-foreground bg-muted border-border"
  }
}

function riskIcon(risk) {
  switch (risk) {
    case "pass": return CheckCircle2
    case "warning": return AlertTriangle
    case "high": return XCircle
    default: return HelpCircle
  }
}

function riskBadge(risk, t) {
  const Icon = riskIcon(risk)
  return (
    <span className={cn("inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs font-medium", riskColor(risk))}>
      <Icon className="h-3 w-3" />
      {t(`pair.risk.${risk}`)}
    </span>
  )
}

function formatDg(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${Number(v).toFixed(2)} kcal/mol`
}

function formatTm(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${Number(v).toFixed(1)} °C`
}

function formatPositiveDg(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `+${Number(v).toFixed(2)} kcal/mol`
}

function ThermoMetric({ label, value, risk, t }) {
  return (
    <div className="rounded-md border bg-background p-3">
      <div className="flex items-center justify-between">
        <div className="text-xs uppercase tracking-wide text-muted-foreground">{label}</div>
        {risk && riskBadge(risk, t)}
      </div>
      <div className="mt-1 font-mono text-sm font-semibold">{value}</div>
    </div>
  )
}

function SinglePrimerResult({ result, t }) {
  if (!result) return null
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <ThermoMetric label={t("thermo.meltingTemp")} value={formatTm(result.tm)} />
      <ThermoMetric label={t("pair.hairpin")} value={formatDg(result.hairpin_dg)} risk={result.hairpin_risk} t={t} />
      <ThermoMetric label={t("pair.homodimer")} value={formatDg(result.homodimer_dg)} risk={result.homodimer_risk} t={t} />
      <ThermoMetric label={t("thermo.hairpinTm")} value={formatTm(result.hairpin_tm)} risk={result.hairpin_risk} t={t} />
    </div>
  )
}

function ConditionMeta({ result, t }) {
  const params = result?.thermo_parameters
  const conditions = params?.conditions
  if (!params || !conditions) return null
  return (
    <div className="mt-3 rounded-md border bg-muted/20 px-3 py-2 text-xs text-muted-foreground">
      {t("thermo.model")}: {params.tm_model} · {t("thermo.saltModel")}: {params.salt_correction_method} ·
      {t("thermo.structureCutoff")}: {Number(result.thresholds?.max_structure_tm_c || 47).toFixed(0)} °C ·
      Mg²⁺ {conditions.dv_conc_mM} mM / dNTP {conditions.dntp_conc_mM} mM
    </div>
  )
}

function PairResult({ result, t }) {
  if (!result) return null
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-md border p-3">
          <div className="mb-2 text-xs font-semibold text-muted-foreground">{t("pair.leftPrimer")}</div>
          <SinglePrimerResult result={result.left} t={t} />
        </div>
        <div className="rounded-md border p-3">
          <div className="mb-2 text-xs font-semibold text-muted-foreground">{t("pair.rightPrimer")}</div>
          <SinglePrimerResult result={result.right} t={t} />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <ThermoMetric label={t("pair.heterodimer")} value={formatDg(result.heterodimer_dg)} risk={result.heterodimer_risk} t={t} />
        <ThermoMetric label={t("pair.tmDiff")} value={result.tm_diff != null ? `${Number(result.tm_diff).toFixed(2)} °C` : "—"} risk={result.tm_diff_risk} t={t} />
        <ThermoMetric label={t("pair.endStability")} value={`${formatPositiveDg(result.end_stability_left_kcal_per_mol)} / ${formatPositiveDg(result.end_stability_right_kcal_per_mol)}`} risk={result.end_stability_risk} t={t} />
        <ThermoMetric label={t("thermo.heterodimerTm")} value={formatTm(result.heterodimer_tm)} risk={result.heterodimer_risk} t={t} />
      </div>
      <ConditionMeta result={result} t={t} />
    </div>
  )
}

function AdvancedFields({ register, control }) {
  const t = useT()
  return (
    <details className="rounded-md border bg-muted/30 p-3">
      <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-muted-foreground hover:text-foreground">
        {t("thermo.advancedParams")}
      </summary>
      <div className="mt-3 grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <FormField label={t("thermo.mvConc")} htmlFor="thermo-mv-conc"><Input id="thermo-mv-conc" type="number" min="0" step="0.1" {...register("mv_conc")} /></FormField>
        <FormField label={t("thermo.dvConc")} htmlFor="thermo-dv-conc"><Input id="thermo-dv-conc" type="number" min="0" step="0.1" {...register("dv_conc")} /></FormField>
        <FormField label={t("thermo.dntpConc")} htmlFor="thermo-dntp-conc"><Input id="thermo-dntp-conc" type="number" min="0" step="0.1" {...register("dntp_conc")} /></FormField>
        <FormField label={t("thermo.dnaConc")} htmlFor="thermo-dna-conc"><Input id="thermo-dna-conc" type="number" min="0.1" step="1" {...register("dna_conc")} /></FormField>
        <FormField label={t("thermo.tempC")} htmlFor="thermo-temp-c"><Input id="thermo-temp-c" type="number" step="0.5" {...register("temp_c")} /></FormField>
        <FormField label={t("thermo.annealingTempC")} htmlFor="thermo-annealing-temp-c"><Input id="thermo-annealing-temp-c" type="number" step="0.5" {...register("annealing_temp_c")} /></FormField>
        <FormField label={t("thermo.dmsoConc")} htmlFor="thermo-dmso-conc"><Input id="thermo-dmso-conc" type="number" min="0" max="20" step="0.1" {...register("dmso_conc")} /></FormField>
        <FormField label={t("thermo.formamideConc")} htmlFor="thermo-formamide-conc"><Input id="thermo-formamide-conc" type="number" min="0" max="10" step="0.01" {...register("formamide_conc")} /></FormField>
        <FormField label={t("thermo.maxNnLength")} htmlFor="thermo-max-nn-length"><Input id="thermo-max-nn-length" type="number" min="1" max="200" step="1" {...register("max_nn_length")} /></FormField>
        <FormField label={t("thermo.maxLoop")} htmlFor="thermo-max-loop"><Input id="thermo-max-loop" type="number" min="1" max="100" step="1" {...register("max_loop")} /></FormField>
        <FormField label={t("thermo.tmModel")} htmlFor="thermo-tm-method">
          <Controller
            control={control}
            name="tm_method"
            render={({ field }) => (
              <Select id="thermo-tm-method" value={field.value ?? ""} onChange={field.onChange} onBlur={field.onBlur}>
                <option value="santalucia">SantaLucia</option>
                <option value="breslauer">Breslauer</option>
              </Select>
            )}
          />
        </FormField>
        <FormField label={t("thermo.saltModel")} htmlFor="thermo-salt-method">
          <Controller
            control={control}
            name="salt_correction_method"
            render={({ field }) => (
              <Select id="thermo-salt-method" value={field.value ?? ""} onChange={field.onChange} onBlur={field.onBlur}>
                <option value="santalucia">SantaLucia</option>
                <option value="owczarzy">Owczarzy</option>
                <option value="schildkraut">Schildkraut</option>
              </Select>
            )}
          />
        </FormField>
        <FormField label={t("thermo.dmsoFactor")} htmlFor="thermo-dmso-fact"><Input id="thermo-dmso-fact" type="number" min="0.01" max="2" step="0.01" {...register("dmso_fact")} /></FormField>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">{t("thermo.conditionsHint")}</p>
    </details>
  )
}

// Empty string = "use the engine default" for that field. onSubmit only sends
// numeric fields that are not empty, so leaving `dntp_conc` untouched lets the
// backend contract decide (thermo.py: 0.6 with PRIMER_LEGACY_DNTP, else 0.25).
// Hard-coding 0.6 here made that switch — and the documented 0.25 default in
// UsagePage — unreachable from this page (W2 review finding #15).
const THERMO_DRAFT_DEFAULTS = {
  sequence: "",
  left_sequence: "",
  right_sequence: "",
  mv_conc: 50,
  dv_conc: 1.5,
  dntp_conc: "",
  dna_conc: 50,
  dmso_conc: 0,
  dmso_fact: 0.6,
  formamide_conc: 0,
  annealing_temp_c: -10,
  temp_c: 37,
  max_nn_length: 60,
  max_loop: 30,
  tm_method: "santalucia",
  salt_correction_method: "santalucia",
}

export default function ThermoPage() {
  const t = useT()
  const { language } = useI18n()
  const thermoMutation = useThermoCheck()
  const exportMutation = useAnalysisExport()
  const [result, setResult] = useState(null)
  const [mode, setMode] = useState("single")
  const [status, setStatus] = useState(null)
  const [draft, setDraft] = useDebouncedStorage("primer3-thermo-draft-v1", THERMO_DRAFT_DEFAULTS)

  const { register, control, handleSubmit, reset, watch } = useForm({
    defaultValues: draft,
  })

  useEffect(() => {
    const subscription = watch((values) => setDraft(values))
    return () => subscription.unsubscribe()
  }, [watch, setDraft])

  async function onSubmit(data) {
    setStatus(null)
    setResult(null)

    const numFields = ["mv_conc", "dv_conc", "dntp_conc", "dna_conc", "dmso_conc", "dmso_fact", "formamide_conc", "annealing_temp_c", "temp_c", "max_nn_length", "max_loop"]
    const params = {}
    for (const f of numFields) {
      const v = Number(data[f])
      if (data[f] !== "" && Number.isFinite(v)) params[f] = v
    }
    for (const f of ["tm_method", "salt_correction_method"]) {
      if (data[f]) params[f] = data[f]
    }

    let payload
    if (mode === "single") {
      const sanitized = sanitizeSequence(data.sequence)
      const cleaned = sanitized.cleaned
      if (sanitized.removed.length > 0) {
        setStatus({ type: "error", message: language === "zh" ? `包含不支持的字符：${sanitized.removed.join(", ")}` : `Unsupported characters: ${sanitized.removed.join(", ")}` })
        return
      }
      if (!cleaned || cleaned.length < 4) {
        setStatus({ type: "error", message: language === "zh" ? "请输入至少 4 bp 的引物序列。" : "Please enter at least 4 bp of primer sequence." })
        return
      }
      payload = { sequence: cleaned, ...params }
    } else {
      const leftInput = sanitizeSequence(data.left_sequence)
      const rightInput = sanitizeSequence(data.right_sequence)
      const left = leftInput.cleaned
      const right = rightInput.cleaned
      if (leftInput.removed.length > 0 || rightInput.removed.length > 0) {
        const removed = [...new Set([...leftInput.removed, ...rightInput.removed])]
        setStatus({ type: "error", message: language === "zh" ? `包含不支持的字符：${removed.join(", ")}` : `Unsupported characters: ${removed.join(", ")}` })
        return
      }
      if (!left || !right || left.length < 4 || right.length < 4) {
        setStatus({ type: "error", message: language === "zh" ? "请输入正向和反向引物序列（至少各 4 bp）。" : "Please enter both forward and reverse primer sequences (at least 4 bp each)." })
        return
      }
      payload = { left_sequence: left, right_sequence: right, ...params }
    }

    try {
      const res = await thermoMutation.mutateAsync(payload)
      setResult(res)
      const warnings = res.warnings || []
      if (warnings.length > 0) {
        setStatus({ type: "warning", message: warnings.join(" ") })
      }
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  async function handleExport() {
    if (!result) return
    try {
      const exported = await exportMutation.mutateAsync({ result, analysisType: "thermo" })
      const url = URL.createObjectURL(exported.blob)
      const link = document.createElement("a")
      link.href = url
      link.download = exported.filename || "primer-thermo.xlsx"
      // Firefox and Safari ignore a click on an anchor that is not in the
      // document, so the download silently does nothing there.
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  function resetAll() {
    reset(THERMO_DRAFT_DEFAULTS)
    setDraft(THERMO_DRAFT_DEFAULTS)
    setResult(null)
    setStatus(null)
  }

  return (
    <div className="page-shell grid gap-4 lg:grid-cols-[minmax(0,440px)_1fr]">
      <div className="space-y-4">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="flex items-center gap-2 text-lg">
              <Beaker className="h-5 w-5 text-primary" />
              {t("thermo.title")}
            </CardTitle>
            <Button variant="ghost" size="sm" onClick={resetAll}>
              <RotateCcw className="h-4 w-4" /> {t("reset")}
            </Button>
          </CardHeader>
          <CardContent>
            <Tabs value={mode} onValueChange={(v) => { setMode(v); setResult(null); setStatus(null) }}>
              <TabsList className="mb-4">
                <TabsTrigger value="single">{t("thermo.modeSingle")}</TabsTrigger>
                <TabsTrigger value="pair">{t("thermo.modePair")}</TabsTrigger>
              </TabsList>

              <form noValidate onSubmit={handleSubmit(onSubmit)} className="space-y-4">
                <TabsContent value="single">
                  <FormField label={t("thermo.sequence")} htmlFor="thermo-sequence">
                    <Textarea
                      id="thermo-sequence"
                      className="mono min-h-[100px] text-sm"
                      placeholder="e.g. ATGCGTACGATCGATCGTAGC"
                      spellCheck={false}
                      {...register("sequence")}
                    />
                  </FormField>
                </TabsContent>

                <TabsContent value="pair">
                  <div className="space-y-3">
                    <FormField label={t("thermo.leftSequence")} htmlFor="thermo-left-sequence">
                      <Textarea
                        id="thermo-left-sequence"
                        className="mono min-h-[70px] text-sm"
                        spellCheck={false}
                        {...register("left_sequence")}
                      />
                    </FormField>
                    <FormField label={t("thermo.rightSequence")} htmlFor="thermo-right-sequence">
                      <Textarea
                        id="thermo-right-sequence"
                        className="mono min-h-[70px] text-sm"
                        spellCheck={false}
                        {...register("right_sequence")}
                      />
                    </FormField>
                  </div>
                </TabsContent>

                <AdvancedFields register={register} control={control} />

                <Button type="submit" className="w-full" disabled={thermoMutation.isPending}>
                  <Play className="h-4 w-4" />
                  {thermoMutation.isPending ? t("thermo.checking") : t("thermo.runCheck")}
                </Button>
              </form>
            </Tabs>
          </CardContent>
        </Card>

        {status && (
          <StatusMessage type={status.type} onDismiss={() => setStatus(null)}>
            {status.message}
          </StatusMessage>
        )}
      </div>

      {/* Results */}
      <div className="min-w-0">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>{t("thermo.results")}</CardTitle>
            <Button type="button" variant="outline" size="sm" className="gap-1.5" onClick={handleExport} disabled={!result || exportMutation.isPending}>
              <Download className="h-3.5 w-3.5" />{exportMutation.isPending ? t("exporting") : t("export.xlsx")}
            </Button>
          </CardHeader>
          <CardContent>
            {thermoMutation.isPending ? (
              <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
                <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent mr-2" />
                {t("thermo.checking")}
              </div>
            ) : result ? (
              mode === "single" ? <><SinglePrimerResult result={result} t={t} /><ConditionMeta result={result} t={t} /></> : <PairResult result={result} t={t} />
            ) : (
              <div className="flex flex-col items-center justify-center py-12 text-center text-sm text-muted-foreground">
                <Beaker className="mb-2 h-10 w-10 text-muted-foreground/40" />
                {t("thermo.enterSequence")}
              </div>
            )}

            {result && (result.warnings?.length > 0) && (
              <div className="mt-4">
                <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-warning">
                  {language === "zh" ? "警告" : "Warnings"}
                </div>
                <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
                  {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
