import { useState } from "react"
import {
  Target, Search, CheckCircle2, AlertTriangle, XCircle, Loader2,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { Input } from "@/components/ui/input"
import { Select } from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { useT, useI18n } from "@/shared/lib/i18n"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useBlastAvailability, useBlastSpecificity, useGenomes, useJob, useLocalSpecificity } from "@/shared/api/hooks"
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

function BlastSummary({ job, t, language }) {
  const result = job?.result || job?.output
  if (!result) return null
  const summary = result.summary || {}
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 rounded-md border border-accent/25 bg-accent/5 p-3 text-sm">
        <CheckCircle2 className="h-4 w-4 text-accent" />
        <span>{t("spec.blastEngine")} · {result.blast_version || "2.17.0+"}</span>
      </div>
      <div className="grid grid-cols-3 gap-2">
        <Metric label={t("spec.blastPairs")} value={summary.pair_count || 0} />
        <Metric label={t("spec.blastSpecific")} value={summary.specific_pairs || 0} />
        <Metric label={t("spec.blastOffTarget")} value={summary.off_target_pairs || 0} highlight={summary.off_target_pairs > 0} />
      </div>
      <div className="space-y-2">
        {(result.reports || []).slice(0, 20).map((report) => {
          const bindingSites = [
            ...(report.left_hits || []).map((hit) => ({ ...hit, primer: t("spec.blastLeftHits") })),
            ...(report.right_hits || []).map((hit) => ({ ...hit, primer: t("spec.blastRightHits") })),
          ]
          return (
            <div key={report.pair_index} className="rounded-md border p-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{language === "zh" ? "引物对" : "Pair"} {report.pair_index + 1}</span>
                <Badge variant={report.specific ? "secondary" : "destructive"}>
                  {report.specific ? t("spec.blastSpecific") : t("spec.blastOffTarget")}
                </Badge>
              </div>
              <div className="mt-1 text-muted-foreground">
                {report.left_hits?.length || 0} {t("spec.blastLeftHits")} · {report.right_hits?.length || 0} {t("spec.blastRightHits")} · {report.amplicons?.length || 0} {t("spec.blastAmplicons")}
              </div>
              {!report.specific && bindingSites.length > 0 && (
                <div className="mt-2 border-t pt-2 text-muted-foreground">
                  <div className="font-medium text-foreground">{t("spec.blastBindingSites")}</div>
                  <div className="mt-1 space-y-0.5 font-mono text-[11px]">
                    {bindingSites.slice(0, 12).map((hit, index) => (
                      <div key={hit.primer + "-" + hit.seqid + "-" + hit.start + "-" + hit.end + "-" + index}>
                        {hit.primer}: {hit.seqid}:{hit.start}..{hit.end} ({hit.strand}, {hit.mismatches} mm)
                      </div>
                    ))}
                  </div>
                  {!report.amplicons?.length && <div className="mt-1 text-[11px]">{t("spec.blastNoAmplicon")}</div>}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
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
  const blastAvailability = useBlastAvailability()
  const blastMutation = useBlastSpecificity()
  const { data: genomes = [] } = useGenomes()
  const [blastJobId, setBlastJobId] = useState("")
  const { data: blastJob } = useJob(blastJobId)
  const [blastGenomeId, setBlastGenomeId] = useState("")
  const [blastLeftSeq, setBlastLeftSeq] = useState("")
  const [blastRightSeq, setBlastRightSeq] = useState("")
  const [blastWordSize, setBlastWordSize] = useState(7)
  const [blastSiteLimit, setBlastSiteLimit] = useState(100)
  const [blastEvalue, setBlastEvalue] = useState(1000)
  const [blastStatus, setBlastStatus] = useState(null)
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

  const runBlast = async () => {
    setBlastStatus(null)
    const left = sanitizeSequence(blastLeftSeq).cleaned
    const right = sanitizeSequence(blastRightSeq).cleaned
    if (!blastAvailability.data?.available) {
      setBlastStatus({ type: "error", message: blastAvailability.data?.error || t("spec.blastUnavailable") })
      return
    }
    if (!blastGenomeId) {
      setBlastStatus({ type: "error", message: t("spec.blastChooseGenome") })
      return
    }
    if (left.length < 8 || right.length < 8) {
      setBlastStatus({ type: "error", message: t("spec.blastPrimerRequired") })
      return
    }
    try {
      const result = await blastMutation.mutateAsync({
        genome_id: blastGenomeId,
        pairs: [{ left_sequence: left, right_sequence: right }],
        max_mismatches: Number(maxMismatches),
        word_size: Number(blastWordSize),
        evalue: Number(blastEvalue),
        site_limit: Number(blastSiteLimit),
      })
      setBlastJobId(result.job_id)
    } catch (err) {
      setBlastStatus({ type: "error", message: err.message || String(err) })
    }
  }

  const onExample = () => {
    setPrimerSeq("ATGCGTACGATCGATCGTAGC")
    setBlastLeftSeq("ATGCGTACGATCGATCGTAGC")
    setBlastRightSeq("GCTACGATCGATCGTACGCAT")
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
              <Search className="h-4 w-4 text-accent" />
              {t("spec.blastTitle")}
              <Badge variant="outline" className="ml-auto text-[10px]">NCBI BLAST+</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-xs text-muted-foreground">{t("spec.blastHint")}</p>
            {blastAvailability.isLoading ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="h-3.5 w-3.5 animate-spin" /> {t("spec.blastChecking")}</div>
            ) : !blastAvailability.data?.available ? (
              <div className="rounded-md border border-warning/30 bg-warning/10 p-3 text-xs text-warning">{blastAvailability.data?.error || t("spec.blastUnavailable")}</div>
            ) : (
              <div className="rounded-md border border-success/25 bg-success/5 p-2 text-xs text-success">{t("spec.blastAvailable")} · {blastAvailability.data.version || "2.17.0+"}</div>
            )}
            <FormField label={t("spec.blastGenome")}>
              <Select value={blastGenomeId} onChange={(event) => setBlastGenomeId(event.target.value)} disabled={!blastAvailability.data?.available}>
                <option value="">{t("spec.blastSelectGenome")}</option>
                {genomes.filter((genome) => genome.indexed && genome.genome_id).map((genome) => <option key={genome.genome_id} value={genome.genome_id}>{genome.name || genome.genome_id}</option>)}
              </Select>
            </FormField>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField label={t("spec.blastLeftPrimer")}>
                <Input className="mono text-xs" value={blastLeftSeq} onChange={(event) => setBlastLeftSeq(event.target.value)} placeholder="Forward primer" spellCheck={false} />
              </FormField>
              <FormField label={t("spec.blastRightPrimer")}>
                <Input className="mono text-xs" value={blastRightSeq} onChange={(event) => setBlastRightSeq(event.target.value)} placeholder="Reverse primer" spellCheck={false} />
              </FormField>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField label={t("spec.blastWordSize")}><Input type="number" min={4} max={20} value={blastWordSize} onChange={(event) => setBlastWordSize(Math.max(4, Math.min(20, Number(event.target.value) || 7)))} /></FormField>
              <FormField label={t("spec.blastSiteLimit")}><Input type="number" min={1} max={1000} value={blastSiteLimit} onChange={(event) => setBlastSiteLimit(Math.max(1, Math.min(1000, Number(event.target.value) || 100)))} /></FormField>
              <FormField label={t("spec.blastEvalue")}><Input type="number" min={0.000001} step="any" value={blastEvalue} onChange={(event) => setBlastEvalue(Math.max(0.000001, Number(event.target.value) || 1000))} /></FormField>
            </div>
            <Button type="button" className="w-full" onClick={runBlast} disabled={blastMutation.isPending || (blastJob && !["completed", "succeeded", "failed", "cancelled", "interrupted"].includes(blastJob.status)) || !blastAvailability.data?.available}>
              {blastMutation.isPending || (blastJob && !["completed", "succeeded", "failed", "cancelled", "interrupted"].includes(blastJob.status)) ? <><Loader2 className="h-4 w-4 animate-spin" /> {t("spec.blastRunning")}</> : <><Search className="h-4 w-4" /> {t("spec.blastRun")}</>}
            </Button>
            {blastJob && !blastJob.result && blastJob.status && <div className="text-xs text-muted-foreground">{t("spec.blastJobStatus")}: {blastJob.status}</div>}
            {blastJob && ["failed", "cancelled", "interrupted"].includes(blastJob.status) && (
              <div className="rounded-md border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive">
                {t("spec.blastJobFailed")}: {blastJob.error || t("spec.blastUnavailable")}
              </div>
            )}
          </CardContent>
        </Card>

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
        {blastStatus && (
          <StatusMessage type={blastStatus.type} onDismiss={() => setBlastStatus(null)}>
            {blastStatus.message}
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
        {blastJob?.result && (
          <Card className="mt-4">
            <CardHeader><CardTitle className="text-base">{t("spec.blastResults")}</CardTitle></CardHeader>
            <CardContent><BlastSummary job={blastJob} t={t} language={language} /></CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
