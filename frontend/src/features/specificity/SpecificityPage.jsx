import { useState } from "react"
import {
  Target, Search, CheckCircle2, AlertTriangle, XCircle, Loader2,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { useT, useI18n } from "@/shared/lib/i18n"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useLocalSpecificity } from "@/shared/api/hooks"
import { sanitizeSequence } from "@/shared/lib/sequence-utils"

function strandBadge(strand) {
  if (strand === "+") {
    return <Badge variant="outline" className="font-mono text-[10px] h-5 px-1">+</Badge>
  }
  return <Badge variant="secondary" className="font-mono text-[10px] h-5 px-1">-</Badge>
}

function mismatchBadge(n) {
  if (n === 0) return <Badge className="bg-emerald-100 text-emerald-800 hover:bg-emerald-100">0</Badge>
  if (n === 1) return <Badge className="bg-amber-100 text-amber-800 hover:bg-amber-100">{n}</Badge>
  return <Badge variant="destructive">{n}</Badge>
}

function SpecSummary({ result, t, language }) {
  if (!result) return null
  const { total_sites, forward_sites, reverse_sites, primer_tm, template_length, binding_sites } = result
  let verdict = "pass"
  let verdictMsg = t("spec.uniqueSite")
  if (total_sites === 0) {
    verdict = "error"
    verdictMsg = language === "zh" ? "未发现结合位点，引物可能无法结合。" : "No binding sites found — primer may not bind."
  } else if (total_sites > 1) {
    verdict = "warning"
    verdictMsg = t("spec.multipleSites")
  }

  const verdictColors = {
    pass: "border-success/30 bg-success/10 text-success",
    warning: "border-warning/30 bg-warning/10 text-warning",
    error: "border-destructive/30 bg-destructive/10 text-destructive",
  }
  const verdictIcons = {
    pass: CheckCircle2,
    warning: AlertTriangle,
    error: XCircle,
  }
  const VIcon = verdictIcons[verdict]

  return (
    <>
      <div className={cn("flex items-start gap-2 rounded-md border p-3 text-sm", verdictColors[verdict])}>
        <VIcon className="mt-0.5 h-4 w-4 shrink-0" />
        <div>{verdictMsg}</div>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        <Metric label={t("spec.totalSites")} value={total_sites} highlight={total_sites > 1} />
        <Metric label={t("spec.forwardSites")} value={forward_sites} />
        <Metric label={t("spec.reverseSites")} value={reverse_sites} />
        <Metric label={t("spec.primerTm")} value={primer_tm != null ? `${Number(primer_tm).toFixed(1)}°C` : "—"} />
        <Metric label={t("spec.templateLen")} value={`${template_length || 0} bp`} />
      </div>

      {binding_sites && binding_sites.length > 0 && (
        <div>
          <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("spec.bindingSites")}
          </div>
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted/50 text-left text-[11px] uppercase tracking-wide text-muted-foreground">
                  <th className="px-2 py-2 text-right">#</th>
                  <th className="px-2 py-2">{t("spec.colPosition")}</th>
                  <th className="px-2 py-2">{t("spec.colStrand")}</th>
                  <th className="px-2 py-2 text-center">{t("spec.colMismatches")}</th>
                  <th className="px-2 py-2 font-mono">{t("spec.colSeq")}</th>
                </tr>
              </thead>
              <tbody>
                {binding_sites.slice(0, 100).map((s, i) => (
                  <tr key={i} className="border-b last:border-0 hover:bg-muted/30">
                    <td className="px-2 py-1.5 text-right font-mono text-muted-foreground">{i + 1}</td>
                    <td className="px-2 py-1.5 font-mono">
                      {s.start}{"–"}{s.end}
                    </td>
                    <td className="px-2 py-1.5">{strandBadge(s.strand)}</td>
                    <td className="px-2 py-1.5 text-center">{mismatchBadge(s.mismatches)}</td>
                    <td className="px-2 py-1.5 font-mono break-all">{s.seq}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {binding_sites.length > 100 && (
            <div className="mt-1 text-[11px] text-muted-foreground">
              {language === "zh" ? `仅显示前 100 个位点，共 ${binding_sites.length} 个。` : `Showing first 100 of ${binding_sites.length} sites.`}
            </div>
          )}
        </div>
      )}
    </>
  )
}

function Metric({ label, value, highlight }) {
  return (
    <div className={cn(
      "rounded-md border p-2",
      highlight && "border-warning/40 bg-warning/5",
    )}>
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-0.5 text-base font-semibold">{value}</div>
    </div>
  )
}

export default function SpecificityPage() {
  const t = useT()
  const { language } = useI18n()
  const specMutation = useLocalSpecificity()
  const [primerSeq, setPrimerSeq] = useState("")
  const [templateSeq, setTemplateSeq] = useState("")
  const [maxMismatches, setMaxMismatches] = useState(0)
  const [status, setStatus] = useState(null)

  const runCheck = async () => {
    setStatus(null)
    const pClean = sanitizeSequence(primerSeq).cleaned
    const tClean = sanitizeSequence(templateSeq).cleaned
    if (pClean.length < 4) {
      setStatus({ type: "error", message: language === "zh" ? "请输入至少 4 bp 的引物序列。" : "Please enter at least 4 bp of primer sequence." })
      return
    }
    if (tClean.length < pClean.length) {
      setStatus({ type: "error", message: language === "zh" ? "模板序列短于引物，不可能结合。" : "Template is shorter than primer; binding is impossible." })
      return
    }
    try {
      await specMutation.mutateAsync({
        primerSeq: pClean,
        templateSeq: tClean,
        maxMismatches,
      })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  const onExample = () => {
    setPrimerSeq("ATGCGTACGATCGATCGTAGC")
    setTemplateSeq("ATGCATGCATGCATGCATGCGTACGATCGATCGTAGCCATGCATGCATGCATGC")
    setMaxMismatches(1)
  }

  const pLen = sanitizeSequence(primerSeq).cleaned.length
  const tLen = sanitizeSequence(templateSeq).cleaned.length

  return (
    <div className="grid gap-4 p-6 lg:grid-cols-[minmax(0,520px)_1fr]">
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Target className="h-4 w-4 text-primary" />
              {t("spec.localCheck")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-xs text-muted-foreground">{t("spec.localHint")}</p>

            <FormField label={t("spec.primerSeq")}>
              <Textarea
                className="mono min-h-[80px] text-sm"
                placeholder="e.g. ATGCGTACGATCGATCGTAGC"
                spellCheck={false}
                value={primerSeq}
                onChange={(e) => setPrimerSeq(e.target.value)}
              />
              {primerSeq && (
                <div className="text-[11px] text-muted-foreground">
                  {pLen} {t("common.nt")}
                </div>
              )}
            </FormField>

            <FormField label={t("spec.templateSeq")}>
              <Textarea
                className="mono min-h-[140px] text-sm"
                placeholder={language === "zh" ? "粘贴模板 DNA 序列..." : "Paste template DNA sequence..."}
                spellCheck={false}
                value={templateSeq}
                onChange={(e) => setTemplateSeq(e.target.value)}
              />
              {templateSeq && (
                <div className="text-[11px] text-muted-foreground">
                  {tLen} {t("common.bp")}
                </div>
              )}
            </FormField>

            <FormField label={t("spec.maxMismatches")}>
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  min={0}
                  max={5}
                  className="w-24"
                  value={maxMismatches}
                  onChange={(e) => setMaxMismatches(Math.max(0, Math.min(5, Number(e.target.value) || 0)))}
                />
                <span className="text-xs text-muted-foreground">
                  {language === "zh" ? "(0 = 完全匹配)" : "(0 = exact match)"}
                </span>
              </div>
            </FormField>

            <div className="flex items-center gap-2">
              <Button
                type="button"
                className="flex-1"
                onClick={runCheck}
                disabled={specMutation.isPending}
              >
                {specMutation.isPending ? (
                  <><Loader2 className="h-4 w-4 animate-spin" /> {t("spec.checking")}</>
                ) : (
                  <><Search className="h-4 w-4" /> {t("spec.runCheck")}</>
                )}
              </Button>
              <Button type="button" variant="outline" onClick={onExample}>
                {language === "zh" ? "示例" : "Example"}
              </Button>
            </div>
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
          <CardHeader>
            <CardTitle>{language === "zh" ? "检查结果" : "Results"}</CardTitle>
          </CardHeader>
          <CardContent>
            {specMutation.isPending ? (
              <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
                <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                {t("spec.checking")}
              </div>
            ) : specMutation.data ? (
              <div className="space-y-4">
                <SpecSummary result={specMutation.data} t={t} language={language} />
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center py-12 text-center text-sm text-muted-foreground">
                <Target className="mb-2 h-10 w-10 text-muted-foreground/40" />
                {t("spec.enterSeq")}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
