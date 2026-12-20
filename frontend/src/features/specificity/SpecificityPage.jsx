import { useEffect, useMemo, useRef, useState } from "react"
import {
  Target, Search, CheckCircle2, AlertTriangle, XCircle, Loader2, Dna, Save,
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
import SoftwareStatus from "@/shared/components/feedback/SoftwareStatus"
import { useBlastAvailability, useBlastSpecificity, useBowtieAvailability, useBowtieSpecificity, useGenomes, useJob, useLocalSpecificity, useLocalPairSpecificity, useSaveTemplate } from "@/shared/api/hooks"
import { sanitizeSequence } from "@/shared/lib/sequence-utils"

function strandBadge(strand) {
  if (strand === "+") {
    return <Badge variant="outline" className="font-mono text-[10px] h-5 px-1">+</Badge>
  }
  return <Badge variant="secondary" className="font-mono text-[10px] h-5 px-1">-</Badge>
}

function mismatchBadge(n) {
  if (n === 0) return <Badge className="border-transparent bg-[var(--success-soft)] text-[var(--success)] hover:bg-[var(--success-soft)]">0</Badge>
  if (n === 1) return <Badge className="border-transparent bg-[var(--warn-soft)] text-[var(--warn)] hover:bg-[var(--warn-soft)]">{n}</Badge>
  return <Badge variant="destructive">{n}</Badge>
}

function targetEvidenceLabel(status, t) {
  const labels = {
    on_target: "design.bowtieStatusOnTarget",
    on_target_with_off_targets: "design.bowtieStatusMixed",
    off_target_only: "design.bowtieStatusOffTarget",
    no_expected_amplicon: "design.bowtieStatusNoTarget",
    expected_size_match: "design.bowtieStatusSizeMatch",
    expected_size_not_found: "design.bowtieStatusSizeMissing",
    unclassified: "design.bowtieStatusUnclassified",
  }
  return t(labels[status] || labels.unclassified)
}

function seedEvidenceText(report, separator = "/") {
  const values = [report?.left?.best_hit?.three_prime_seed_mismatches, report?.right?.best_hit?.three_prime_seed_mismatches]
  return values.every((value) => value == null) ? "—" : values.map((value) => value == null ? "—" : Number(value)).join(separator)
}

/** i18n keys for the engine's per-pair BLAST status token. */
const BLAST_STATUS_KEYS = {
  single_amplicon: "spec.blastStatusSingleAmplicon",
  multiple_amplicons: "spec.blastStatusMultipleAmplicons",
  incomplete_pair: "spec.blastStatusIncompletePair",
  multiple_binding_sites: "spec.blastStatusMultipleBindingSites",
  no_oriented_amplicon: "spec.blastStatusNoOrientedAmplicon",
}

function blastStatusLabel(status, t) {
  if (!status) return "—"
  return BLAST_STATUS_KEYS[status] ? t(BLAST_STATUS_KEYS[status]) : status
}

/**
 * Verdict badge for one BLAST pair.
 *
 * Evidence honesty: `specific === false` on an `incomplete_pair` means the pair
 * could not be evaluated (for example a single-strand search can never assemble
 * a forward-plus/reverse-minus product), which is *not* the same claim as a
 * confirmed off-target. Incomplete evidence gets the warning treatment and the
 * "incomplete pair" wording; only a genuinely off-target pair is shown as
 * destructive. Mirrors the pairing ResultsPanel uses.
 */
function blastVerdict(report, t) {
  if (report.specific === true) return { variant: "secondary", label: t("spec.blastSpecific") }
  if (report.status === "incomplete_pair") return { variant: "warning", label: t("spec.blastStatusIncompletePair") }
  if (report.specific === false) return { variant: "destructive", label: t("spec.blastOffTarget") }
  return { variant: "outline", label: blastStatusLabel(report.status, t) }
}

function SpecSummary({ result, t, language }) {
  if (!result) return null
  const { total_sites, forward_sites, reverse_sites, primer_tm, primer_tm_source, template_length, binding_sites } = result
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

      <div className="rounded-md border bg-muted/20 px-3 py-2 text-[11px] text-muted-foreground">
        {t("spec.iupacModel")} · {t("spec.primerTmSource")}: {primer_tm_source || "—"}
        {result.removed_invalid_characters?.length > 0 && (<> · {t("spec.invalidBases")}: <span className="font-mono">{result.removed_invalid_characters.join(", ")}</span></>)}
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
                  <th className="px-2 py-2 text-center">{t("spec.colSeed")}</th>
                  <th className="px-2 py-2">{t("spec.colMismatchPositions")}</th>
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
                    <td className="px-2 py-1.5 text-center font-mono">{s.three_prime_seed_mismatches ?? "—"}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{s.mismatch_positions?.length ? s.mismatch_positions.join(",") : "—"}</td>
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

function BowtieJobSummary({ job, t, language }) {
  const result = job?.result || job?.output
  if (!result) return null
  const summary = result.summary || {}
  return (
    <div className="space-y-3">
      <SoftwareStatus
        name="Bowtie 1"
        version={result.bowtie_version || "1.3.1"}
        status={t("software.available")}
        details={result.scope === "whole_genome" ? t("spec.bowtieWholeGenome") : t("spec.bowtieWindow")}
        available
        className="border-primary/25 bg-primary/5"
      />
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        <Metric label={t("spec.blastPairs")} value={summary.pair_count || 0} />
        <Metric label={t("spec.bowtieScoredPairs")} value={summary.scored_pairs || 0} />
        <Metric label={t("spec.bowtieWarningPairs")} value={summary.warning_pairs || 0} highlight={summary.warning_pairs > 0} />
        <Metric label={t("design.bowtieOnTarget")} value={summary.on_target_amplicons || 0} />
        <Metric label={t("design.bowtieOffTarget")} value={summary.off_target_amplicons || 0} highlight={summary.off_target_amplicons > 0} />
      </div>
      <div className="space-y-2">
        {(result.reports || []).slice(0, 20).map((report) => {
          const status = report.status === "pass"
          return (
            <div key={report.pair_index} className="rounded-md border p-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{language === "zh" ? "引物对" : "Pair"} {Number(report.pair_index) + 1}</span>
                <Badge variant={status ? "success" : "warning"}>{status ? t("spec.bowtieScored") : t("spec.bowtieWarning")}</Badge>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-6">
                <Metric label={t("spec.bowtieLeftScore")} value={Number(report.left_score || 0).toFixed(1)} />
                <Metric label={t("spec.bowtieRightScore")} value={Number(report.right_score || 0).toFixed(1)} />
                <Metric label={t("spec.bowtiePairScore")} value={Number(report.pair_score || 0).toFixed(1)} />
                <Metric label={t("spec.bowtieDistance")} value={report.amplicons?.[0]?.distance != null ? report.amplicons[0].distance + " bp" : "—"} />
                <Metric label={t("design.bowtieTargetStatus")} value={targetEvidenceLabel(report.target_status, t)} />
                <Metric label={t("design.bowtieThreePrimeSeed")} value={seedEvidenceText(report, "-")} />
              </div>
              <div className="mt-1 text-muted-foreground">
                {report.left_hits?.length || 0} {t("spec.bowtieHits")} · {report.right_hits?.length || 0} {t("spec.bowtieHits")} · {report.amplicons?.length || 0} {t("spec.blastAmplicons")}
              </div>
              {report.amplicons?.[0] && <div className="mt-1 font-mono text-[11px] text-muted-foreground">{report.amplicons[0].seqid}:{report.amplicons[0].start}..{report.amplicons[0].end} · {t("spec.bowtieDivisor")} {report.amplicons[0].divisor}</div>}
            </div>
          )
        })}
      </div>
    </div>
  )
}

function BlastSummary({ job, t, language }) {
  const result = job?.result || job?.output
  if (!result) return null
  const summary = result.summary || {}
  return (
    <div className="space-y-3">
      <SoftwareStatus
        name="NCBI BLAST+"
        version={result.blast_version || "2.17.0+"}
        status={t("software.available")}
        details={t("spec.blastScope")}
        available
        className="border-accent/25 bg-accent/5"
      />
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        <Metric label={t("spec.blastPairs")} value={summary.pair_count || 0} />
        <Metric label={t("spec.blastSpecific")} value={summary.specific_pairs || 0} />
        <Metric label={t("spec.blastOnTargetPairs")} value={summary.on_target_pairs || 0} />
        <Metric label={t("spec.blastOffTarget")} value={summary.off_target_pairs || 0} highlight={summary.off_target_pairs > 0} />
        <Metric label={t("spec.blastIncomplete")} value={summary.incomplete_pairs || 0} highlight={summary.incomplete_pairs > 0} />
      </div>
      <div className="text-[11px] text-muted-foreground">
        {t("spec.blastEvidenceSummary")}: {summary.off_target_hit_pairs || 0} {t("spec.blastOffTargetHits")} · {summary.multiple_binding_site_pairs || 0} {t("spec.blastMultipleBinding")} · {summary.truncated_hit_pairs || 0} {t("spec.blastTruncated")}
      </div>
      {/* The job-level `warnings` list explains *why* evidence is incomplete
          (e.g. a single-strand search can never assemble a product). It is not
          attached to any single pair, so it is reported once for the job. */}
      {Array.isArray(result.warnings) && result.warnings.length > 0 && (
        <div className="rounded-md border border-warning/30 bg-warning/10 p-3 text-xs text-warning">
          <div className="mb-1 flex items-center gap-1.5 font-medium">
            <AlertTriangle className="h-3.5 w-3.5" />
            {t("status.warning")}
          </div>
          <ul className="list-disc space-y-1 pl-4">
            {result.warnings.slice(0, 8).map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}
          </ul>
        </div>
      )}
      <div className="space-y-2">
        {(result.reports || []).slice(0, 20).map((report) => {
          const bindingSites = [
            ...(report.left_hits || []).map((hit) => ({ ...hit, primer: t("spec.blastLeftHits") })),
            ...(report.right_hits || []).map((hit) => ({ ...hit, primer: t("spec.blastRightHits") })),
          ]
          const verdict = blastVerdict(report, t)
          return (
            <div key={report.pair_index} className="rounded-md border p-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{language === "zh" ? "引物对" : "Pair"} {report.pair_index + 1}</span>
                <Badge variant={verdict.variant}>
                  {verdict.label}
                </Badge>
              </div>
              <div className="mt-1 text-muted-foreground">
                {report.left_hits?.length || 0} {t("spec.blastLeftHits")} ({report.left_exact_hit_count ?? "—"} {t("spec.blastExactHits")}) · {report.right_hits?.length || 0} {t("spec.blastRightHits")} ({report.right_exact_hit_count ?? "—"} {t("spec.blastExactHits")}) · {report.amplicons?.length || 0} {t("spec.blastAmplicons")} · {t("spec.blastStatus")}: {blastStatusLabel(report.status, t)}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">
                {t("spec.blastSeed")}: {report.three_prime_seed_mismatch_evidence?.left_hits_with_seed_mismatch || 0} / {report.three_prime_seed_mismatch_evidence?.right_hits_with_seed_mismatch || 0} · {t("spec.blastOffTargetHits")}: {(report.left_off_target_hit_count || 0) + (report.right_off_target_hit_count || 0)} · {t("spec.blastCoverage")}: {report.left_hits?.[0]?.query_coverage ?? "—"}% / {report.right_hits?.[0]?.query_coverage ?? "—"}%
              </div>
              {(report.expected_target || report.on_target_amplicon_count > 0 || report.off_target_amplicon_count > 0) && (
                <div className="mt-1 text-[11px] text-muted-foreground">
                  {t("spec.blastExpectedTarget")}: {report.on_target_amplicon_count || 0} {t("spec.blastOnTargetPairs")} · {report.off_target_amplicon_count || 0} {t("spec.blastOffTarget")}
                </div>
              )}
              {!report.specific && bindingSites.length > 0 && (
                <div className="mt-2 border-t pt-2 text-muted-foreground">
                  <div className="font-medium text-foreground">{t("spec.blastBindingSites")}</div>
                  <div className="mt-1 space-y-0.5 font-mono text-[11px]">
                    {bindingSites.slice(0, 12).map((hit, index) => (
                      <div key={hit.primer + "-" + hit.seqid + "-" + hit.start + "-" + hit.end + "-" + index}>
                        {hit.primer}: {hit.seqid}:{hit.start}..{hit.end} ({hit.strand}, {hit.mismatches} {t("spec.colMismatches")})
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


function LocalPairSummary({ result, t, language }) {
  if (!result) return null
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Metric label={t("spec.localPairCount")} value={result.pair_count || 0} />
        <Metric label={t("spec.localPairPass")} value={result.pass_count || 0} />
        <Metric label={t("spec.localPairWarnings")} value={result.warning_count || 0} highlight={result.warning_count > 0} />
        <Metric label={t("spec.templateLen")} value={(result.template_length || 0) + " bp"} />
      </div>
      <div className="space-y-2">
        {(result.reports || []).map((report) => (
          <div key={report.pair_index} className="rounded-md border p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">{language === "zh" ? "引物对" : "Pair"} {Number(report.pair_index) + 1}</span>
              <Badge variant={report.status === "pass" ? "success" : "warning"}>{report.status}</Badge>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-5">
              <Metric label={t("spec.leftMatches")} value={report.left_match_count || 0} />
              <Metric label={t("spec.rightMatches")} value={report.right_match_count || 0} />
              <Metric label={t("spec.productEvidence")} value={report.product_count || 0} highlight={report.product_count > 1} />
              <Metric label={t("spec.colSeed")} value={(report.left_best_three_prime_seed_mismatches ?? "—") + " / " + (report.right_best_three_prime_seed_mismatches ?? "—")} />
              <Metric label={t("spec.colPosition")} value={report.products?.[0]?.product_size ? report.products[0].product_size + " bp" : "—"} />
            </div>
            {report.warnings?.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">{report.warnings.slice(0, 4).map((warning) => <li key={warning}>{warning}</li>)}</ul>}
          </div>
        ))}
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

function defaultTemplateName() {
  const now = new Date()
  const pad = (value) => String(value).padStart(2, "0")
  return `Template ${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`
}

/**
 * Native <dialog> name prompt for the "save as template" journey. The caller
 * owns the mutation and the resulting status message.
 */
function SaveTemplateDialog({ open, onSave, onCancel, saving, t }) {
  const dialogRef = useRef(null)
  const [name, setName] = useState("")
  const [error, setError] = useState(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) {
      setName(defaultTemplateName())
      setError(null)
      if (typeof dialog.showModal === "function") dialog.showModal()
      else dialog.setAttribute("open", "")
    } else if (!open && (dialog.open || dialog.hasAttribute("open"))) {
      if (typeof dialog.close === "function") dialog.close()
      else dialog.removeAttribute("open")
    }
  }, [open])

  const submit = async () => {
    const trimmed = name.trim()
    if (!trimmed) {
      setError(t("template.nameRequired"))
      return
    }
    setError(null)
    await onSave(trimmed)
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="save-template-title"
      onCancel={(event) => { event.preventDefault(); onCancel?.() }}
      className="fixed left-1/2 top-1/2 m-0 w-[min(92vw,420px)] -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-background p-0 text-foreground shadow-xl backdrop:bg-slate-950/25"
    >
      <div className="space-y-4 p-5">
        <h2 id="save-template-title" className="text-base font-semibold">{t("template.saveTitle")}</h2>
        <FormField label={t("template.nameLabel")}>
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder={t("template.namePlaceholder")} />
        </FormField>
        {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onCancel}>{t("template.cancel")}</Button>
          <Button type="button" onClick={submit} disabled={saving}>{t("template.save")}</Button>
        </div>
      </div>
    </dialog>
  )
}

export default function SpecificityPage({ initialSequence = "" }) {
  const t = useT()
  const { language } = useI18n()
  const specMutation = useLocalSpecificity()
  const saveTemplateMutation = useSaveTemplate()
  const localPairMutation = useLocalPairSpecificity()
  const blastAvailability = useBlastAvailability()
  const blastMutation = useBlastSpecificity()
  const bowtieAvailability = useBowtieAvailability()
  const bowtieMutation = useBowtieSpecificity()
  const { data: genomes = [] } = useGenomes()
  const [blastJobId, setBlastJobId] = useState("")
  const { data: blastJob } = useJob(blastJobId)
  const [blastGenomeId, setBlastGenomeId] = useState("")
  const [blastLeftSeq, setBlastLeftSeq] = useState("")
  const [blastRightSeq, setBlastRightSeq] = useState("")
  const [blastWordSize, setBlastWordSize] = useState(7)
  const [blastMaxMismatches, setBlastMaxMismatches] = useState(0)
  const [blastSiteLimit, setBlastSiteLimit] = useState(100)
  const [blastEvalue, setBlastEvalue] = useState(1000)
  const [blastMinAmplicon, setBlastMinAmplicon] = useState(1)
  const [blastMaxAmplicon, setBlastMaxAmplicon] = useState(5000)
  const [blastThreads, setBlastThreads] = useState(1)
  const [blastMaxHsps, setBlastMaxHsps] = useState(1)
  const [blastQueryCoverage, setBlastQueryCoverage] = useState(100)
  const [blastDust, setBlastDust] = useState("no")
  const [blastStrand, setBlastStrand] = useState("both")
  const [blastStatus, setBlastStatus] = useState(null)
  const [bowtieJobId, setBowtieJobId] = useState("")
  const { data: bowtieJob } = useJob(bowtieJobId)
  const [bowtieGenomeId, setBowtieGenomeId] = useState("")
  const [bowtieSeqid, setBowtieSeqid] = useState("")
  const [bowtiePosition, setBowtiePosition] = useState("")
  const [bowtieExpectedProductSize, setBowtieExpectedProductSize] = useState("")
  const [bowtieLeftSeq, setBowtieLeftSeq] = useState("")
  const [bowtieRightSeq, setBowtieRightSeq] = useState("")
  const [bowtieMaxMismatches, setBowtieMaxMismatches] = useState(2)
  const [bowtieStatus, setBowtieStatus] = useState(null)
  const bowtieAutoRunRef = useRef(false)
  const pendingBowtieAutoRunRef = useRef(false)
  const [localMode, setLocalMode] = useState("single")
  const [primerSeq, setPrimerSeq] = useState("")
  const [localRightSeq, setLocalRightSeq] = useState("")
  const [templateSeq, setTemplateSeq] = useState("")
  const [maxMismatches, setMaxMismatches] = useState(0)
  const [status, setStatus] = useState(null)
  const [saveTemplateOpen, setSaveTemplateOpen] = useState(false)
  const [templateTouched, setTemplateTouched] = useState(false)

  const runCheck = async () => {
    setStatus(null)
    const pInput = sanitizeSequence(primerSeq)
    const tInput = sanitizeSequence(templateSeq)
    const rInput = localMode === "pair" ? sanitizeSequence(localRightSeq) : null
    const pClean = pInput.cleaned
    const tClean = tInput.cleaned
    const rClean = rInput?.cleaned || ""
    const removed = [...new Set([...pInput.removed, ...tInput.removed, ...(rInput?.removed || [])])]
    if (removed.length > 0) {
      setStatus({ type: "error", message: language === "zh" ? "包含不支持的字符：" + removed.join(", ") : "Unsupported characters: " + removed.join(", ") })
      return
    }
    if (pClean.length < 4 || (localMode === "pair" && rClean.length < 4)) {
      setStatus({ type: "error", message: language === "zh" ? "请输入至少 4 bp 的引物序列。" : "Enter primer sequence(s) with at least 4 bp." })
      return
    }
    if (tClean.length < Math.max(pClean.length, rClean.length || 0)) {
      setStatus({ type: "error", message: language === "zh" ? "模板序列短于引物，不可能结合。" : "Template is shorter than primer; binding is impossible." })
      return
    }
    try {
      if (localMode === "pair") {
        await localPairMutation.mutateAsync({
          sequence: tClean,
          pairs: [{ left_sequence: pClean, right_sequence: rClean }],
          maxMismatches,
        })
      } else {
        await specMutation.mutateAsync({
          primerSeq: pClean,
          templateSeq: tClean,
          maxMismatches,
        })
      }
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  const runBlast = async () => {
    setBlastStatus(null)
    const leftInput = sanitizeSequence(blastLeftSeq)
    const rightInput = sanitizeSequence(blastRightSeq)
    const left = leftInput.cleaned
    const right = rightInput.cleaned
    const removed = [...new Set([...leftInput.removed, ...rightInput.removed])]
    if (removed.length > 0) {
      setBlastStatus({ type: "error", message: language === "zh" ? `包含不支持的字符：${removed.join(", ")}` : `Unsupported characters: ${removed.join(", ")}` })
      return
    }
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
    if (blastMinAmplicon > blastMaxAmplicon) {
      setBlastStatus({ type: "error", message: t("spec.blastAmpliconBounds") })
      return
    }
    if (blastWordSize > Math.min(left.length, right.length)) {
      setBlastStatus({ type: "error", message: t("spec.blastWordSizeTooLarge") })
      return
    }
    try {
      const result = await blastMutation.mutateAsync({
        genome_id: blastGenomeId,
        pairs: [{ left_sequence: left, right_sequence: right }],
        max_mismatches: Number(blastMaxMismatches),
        word_size: Number(blastWordSize),
        evalue: Number(blastEvalue),
        site_limit: Number(blastSiteLimit),
        min_amplicon_length: Number(blastMinAmplicon),
        max_amplicon_length: Number(blastMaxAmplicon),
        threads: Number(blastThreads),
        max_hsps: Number(blastMaxHsps),
        query_coverage: Number(blastQueryCoverage),
        dust: blastDust,
        strand: blastStrand,
      })
      setBlastJobId(result.job_id)
    } catch (err) {
      setBlastStatus({ type: "error", message: err.message || String(err) })
    }
  }

  const runBowtie = async () => {
    setBowtieStatus(null)
    const leftInput = sanitizeSequence(bowtieLeftSeq)
    const rightInput = sanitizeSequence(bowtieRightSeq)
    const left = leftInput.cleaned
    const right = rightInput.cleaned
    const removed = [...new Set([...leftInput.removed, ...rightInput.removed])]
    if (removed.length > 0) {
      setBowtieStatus({ type: "error", message: language === "zh" ? `包含不支持的字符：${removed.join(", ")}` : `Unsupported characters: ${removed.join(", ")}` })
      return
    }
    if (!bowtieAvailability.data?.available) {
      setBowtieStatus({ type: "error", message: bowtieAvailability.data?.error || t("spec.bowtieUnavailable") })
      return
    }
    if (!bowtieGenomeId) {
      setBowtieStatus({ type: "error", message: t("spec.bowtieChooseGenome") })
      return
    }
    if (left.length < 8 || right.length < 8) {
      setBowtieStatus({ type: "error", message: t("spec.bowtiePrimerRequired") })
      return
    }
    const position = bowtiePosition === "" ? null : Number(bowtiePosition)
    if (bowtieSeqid && (!Number.isFinite(position) || position < 1)) {
      setBowtieStatus({ type: "error", message: t("spec.bowtiePosition") })
      return
    }
    try {
      const result = await bowtieMutation.mutateAsync({
        genome_id: bowtieGenomeId,
        pairs: [{
          pair_id: 0,
          left_sequence: left,
          right_sequence: right,
          product_size: bowtieExpectedProductSize === "" ? null : Number(bowtieExpectedProductSize),
        }],
        max_mismatches: Number(bowtieMaxMismatches),
        window_size: 10000,
        seqid: bowtieSeqid || null,
        position: bowtieSeqid ? position : null,
        site_limit: 100,
      })
      setBowtieJobId(result.job_id)
    } catch (err) {
      setBowtieStatus({ type: "error", message: err.message || String(err) })
    }
  }

  // Read a Bowtie handoff from a results-panel candidate card. The key is
  // removed immediately so a refresh or remount never replays the analysis.
  useEffect(() => {
    try {
      const stored = sessionStorage.getItem("primer3-bowtie-analysis")
      if (!stored) return
      sessionStorage.removeItem("primer3-bowtie-analysis")
      const data = JSON.parse(stored)
      if (data.left) setBowtieLeftSeq(data.left)
      if (data.right) setBowtieRightSeq(data.right)
      if (data.genome_id) setBowtieGenomeId(String(data.genome_id))
      if (data.coordinate_seqid) setBowtieSeqid(String(data.coordinate_seqid))
      if (data.coordinate_position != null && data.coordinate_position !== "") {
        setBowtiePosition(String(data.coordinate_position))
      }
      pendingBowtieAutoRunRef.current = Boolean(
        data.left && data.right && data.genome_id && data.coordinate_seqid
        && data.coordinate_position != null && data.coordinate_position !== "",
      )
    } catch { /* ignore */ }
  }, [])

  // Auto-run the prefilled Bowtie analysis once, and only when the handoff was
  // complete and Bowtie is actually available. Partial handoffs stay prefilled
  // for the user to finish; unavailable Bowtie is shown as unavailable.
  useEffect(() => {
    if (bowtieAutoRunRef.current || !pendingBowtieAutoRunRef.current) return
    if (!bowtieAvailability.data?.available) return
    if (!bowtieGenomeId || !bowtieSeqid || bowtiePosition === "") return
    if (sanitizeSequence(bowtieLeftSeq).cleaned.length < 8) return
    if (sanitizeSequence(bowtieRightSeq).cleaned.length < 8) return
    bowtieAutoRunRef.current = true
    pendingBowtieAutoRunRef.current = false
    runBowtie()
    // runBowtie closes over the current form state; the refs above make this a
    // single-shot trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bowtieGenomeId, bowtieSeqid, bowtiePosition, bowtieLeftSeq, bowtieRightSeq, bowtieAvailability.data?.available])

  const onExample = () => {
    setPrimerSeq("ATGCGTACGATCGATCGTAGC")
    setBlastLeftSeq("ATGCGTACGATCGATCGTAGC")
    setBlastRightSeq("GCTACGATCGATCGTACGCAT")
    setTemplateTouched(true)
    setTemplateSeq("ATGCATGCATGCATGCATGCGTACGATCGATCGTAGCCATGCATGCATGCATGC")
    setMaxMismatches(1)
  }

  const pLen = useMemo(() => sanitizeSequence(primerSeq).cleaned.length, [primerSeq])
  const tLen = useMemo(() => sanitizeSequence(templateSeq).cleaned.length, [templateSeq])
  const localResult = localMode === "pair" ? localPairMutation.data : specMutation.data
  const localPending = localMode === "pair" ? localPairMutation.isPending : specMutation.isPending

  // Prefill the local template box from the workspace sequence until the user
  // edits it themselves.
  useEffect(() => {
    if (!templateTouched && initialSequence) setTemplateSeq(initialSequence)
  }, [initialSequence, templateTouched])

  const onTemplateChange = (value) => {
    setTemplateTouched(true)
    setTemplateSeq(value)
  }

  const bringTemplateFromDesign = () => {
    setTemplateTouched(false)
    setTemplateSeq(initialSequence || "")
  }

  const openSaveTemplate = () => {
    if (!sanitizeSequence(templateSeq).cleaned) {
      setStatus({ type: "error", message: t("design.noSequence") })
      return
    }
    setStatus(null)
    setSaveTemplateOpen(true)
  }

  const saveTemplate = async (name) => {
    const cleaned = sanitizeSequence(templateSeq).cleaned
    if (!cleaned) {
      setStatus({ type: "error", message: t("design.noSequence") })
      return false
    }
    try {
      await saveTemplateMutation.mutateAsync({ name, sequence: cleaned })
      setSaveTemplateOpen(false)
      setStatus({ type: "success", message: t("template.saved") })
      return true
    } catch (err) {
      setStatus({ type: "error", message: err?.message || t("template.saveFailed") })
      return false
    }
  }

  return (
    <div className="page-shell grid gap-4 lg:grid-cols-[minmax(0,520px)_1fr]">
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Dna className="h-4 w-4 text-primary" />
              {t("spec.bowtieTitle")}
              <SoftwareStatus compact className="ml-auto" name="Bowtie 1" version={bowtieAvailability.data?.version || "1.3.1"} available={bowtieAvailability.isLoading ? null : bowtieAvailability.data?.available === true} />
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-xs text-muted-foreground">{t("spec.bowtieHint")}</p>
            {bowtieAvailability.isLoading ? (
              <SoftwareStatus name="Bowtie 1" version="1.3.1" status={t("software.checking")} available={null} />
            ) : !bowtieAvailability.data?.available ? (
              <>
                <SoftwareStatus name="Bowtie 1" version={bowtieAvailability.data?.version || "1.3.1"} status={t("software.unavailable")} available={false} />
                <div className="rounded-md border border-warning/30 bg-warning/10 p-3 text-xs text-warning">{bowtieAvailability.data?.error || t("spec.bowtieUnavailable")}</div>
              </>
            ) : (
              <SoftwareStatus name="Bowtie 1" version={bowtieAvailability.data.version || "1.3.1"} status={t("software.available")} available />
            )}
            <FormField label={t("spec.blastGenome")}>
              <Select value={bowtieGenomeId} onChange={(event) => setBowtieGenomeId(event.target.value)} disabled={!bowtieAvailability.data?.available}>
                <option value="">{t("spec.bowtieChooseGenome")}</option>
                {genomes.filter((genome) => genome.indexed && genome.genome_id).map((genome) => <option key={genome.genome_id} value={genome.genome_id}>{genome.name || genome.genome_id}</option>)}
              </Select>
            </FormField>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField label={t("spec.bowtieLeftPrimer")}><Input className="mono text-xs" value={bowtieLeftSeq} onChange={(event) => setBowtieLeftSeq(event.target.value)} placeholder="Forward primer" spellCheck={false} /></FormField>
              <FormField label={t("spec.bowtieRightPrimer")}><Input className="mono text-xs" value={bowtieRightSeq} onChange={(event) => setBowtieRightSeq(event.target.value)} placeholder="Reverse primer" spellCheck={false} /></FormField>
            </div>
            <div className="grid gap-3 sm:grid-cols-4">
              <FormField label={t("spec.bowtieMaxMismatches")}><Input type="number" min={0} max={3} value={bowtieMaxMismatches} onChange={(event) => setBowtieMaxMismatches(Math.max(0, Math.min(3, Number(event.target.value) || 0)))} /></FormField>
              <FormField label={t("spec.bowtieSeqid")}><Input value={bowtieSeqid} onChange={(event) => setBowtieSeqid(event.target.value)} placeholder="chr1 (optional)" /></FormField>
              <FormField label={t("spec.bowtiePosition")}><Input type="number" min={1} value={bowtiePosition} onChange={(event) => setBowtiePosition(event.target.value)} placeholder="1-based" /></FormField>
              <FormField label={t("spec.bowtieExpectedProductSize")}><Input type="number" min={1} value={bowtieExpectedProductSize} onChange={(event) => setBowtieExpectedProductSize(event.target.value)} placeholder="optional" /></FormField>
            </div>
            <div className="rounded-md border border-primary/20 bg-primary/5 p-2 text-[11px] text-muted-foreground">{t("spec.bowtieFormula")}</div>
            <Button type="button" className="w-full" onClick={runBowtie} disabled={bowtieMutation.isPending || (bowtieJob && !["completed", "succeeded", "failed", "cancelled", "interrupted"].includes(bowtieJob.status)) || !bowtieAvailability.data?.available}>
              {bowtieMutation.isPending || (bowtieJob && !["completed", "succeeded", "failed", "cancelled", "interrupted"].includes(bowtieJob.status)) ? <><Loader2 className="h-4 w-4 animate-spin" /> {t("spec.bowtieRunning")}</> : <><Dna className="h-4 w-4" /> {t("spec.bowtieRun")}</>}
            </Button>
            {bowtieJob && !bowtieJob.result && bowtieJob.status && <div className="text-xs text-muted-foreground">{t("spec.blastJobStatus")}: {bowtieJob.status}</div>}
            {bowtieJob && ["failed", "cancelled", "interrupted"].includes(bowtieJob.status) && (
              <div className="rounded-md border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive">{t("spec.bowtieJobFailed")}: {bowtieJob.error || t("spec.bowtieUnavailable")}</div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Search className="h-4 w-4 text-primary" />
              {t("spec.blastTitle")}
              <SoftwareStatus compact className="ml-auto" name="NCBI BLAST+" version={blastAvailability.data?.version || "2.17.0+"} available={blastAvailability.isLoading ? null : blastAvailability.data?.available === true} />
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-xs text-muted-foreground">{t("spec.blastHint")}</p>
            {blastAvailability.isLoading ? (
              <SoftwareStatus name="NCBI BLAST+" version="2.17.0+" status={t("software.checking")} available={null} />
            ) : !blastAvailability.data?.available ? (
              <>
                <SoftwareStatus name="NCBI BLAST+" version={blastAvailability.data?.version || "2.17.0+"} status={t("software.unavailable")} available={false} />
                <div className="rounded-md border border-warning/30 bg-warning/10 p-3 text-xs text-warning">{blastAvailability.data?.error || t("spec.blastUnavailable")}</div>
              </>
            ) : (
              <SoftwareStatus name="NCBI BLAST+" version={blastAvailability.data.version || "2.17.0+"} status={t("software.available")} available />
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
              <FormField label={t("spec.blastMaxMismatches")}><Input type="number" min={0} max={5} value={blastMaxMismatches} onChange={(event) => setBlastMaxMismatches(Math.max(0, Math.min(5, Number(event.target.value) || 0)))} /></FormField>
              <FormField label={t("spec.blastWordSize")}><Input type="number" min={4} max={20} value={blastWordSize} onChange={(event) => setBlastWordSize(Math.max(4, Math.min(20, Number(event.target.value) || 7)))} /></FormField>
              <FormField label={t("spec.blastSiteLimit")}><Input type="number" min={1} max={1000} value={blastSiteLimit} onChange={(event) => setBlastSiteLimit(Math.max(1, Math.min(1000, Number(event.target.value) || 100)))} /></FormField>
              <FormField label={t("spec.blastEvalue")}><Input type="number" min={0.000001} max={1000000} step="any" value={blastEvalue} onChange={(event) => setBlastEvalue(Math.max(0.000001, Math.min(1000000, Number(event.target.value) || 1000)))} /></FormField>
            </div>
            <details className="rounded-md border bg-muted/10 px-3 py-2">
              <summary className="cursor-pointer text-xs font-medium">{t("spec.blastMoreOptions")}</summary>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <FormField label={t("spec.blastMinAmplicon")}><Input type="number" min={1} max={100000} value={blastMinAmplicon} onChange={(event) => setBlastMinAmplicon(Math.max(1, Math.min(100000, Number(event.target.value) || 1)))} /></FormField>
                <FormField label={t("spec.blastMaxAmplicon")}><Input type="number" min={1} max={100000} value={blastMaxAmplicon} onChange={(event) => setBlastMaxAmplicon(Math.max(1, Math.min(100000, Number(event.target.value) || 5000)))} /></FormField>
                <FormField label={t("spec.blastThreads")}><Input type="number" min={1} max={16} value={blastThreads} onChange={(event) => setBlastThreads(Math.max(1, Math.min(16, Number(event.target.value) || 1)))} /></FormField>
                <FormField label={t("spec.blastMaxHsps")}><Input type="number" min={1} max={10} value={blastMaxHsps} onChange={(event) => setBlastMaxHsps(Math.max(1, Math.min(10, Number(event.target.value) || 1)))} /></FormField>
                <FormField label={t("spec.blastQueryCoverage")}><Input type="number" min={90} max={100} step="any" value={blastQueryCoverage} onChange={(event) => setBlastQueryCoverage(Math.max(90, Math.min(100, Number(event.target.value) || 100)))} /></FormField>
                <FormField label={t("spec.blastDust")}><Select value={blastDust} onChange={(event) => setBlastDust(event.target.value)}><option value="no">no</option><option value="yes">yes</option></Select></FormField>
                <FormField label={t("spec.blastStrand")}><Select value={blastStrand} onChange={(event) => setBlastStrand(event.target.value)}><option value="both">both</option><option value="plus">plus</option><option value="minus">minus</option></Select></FormField>
              </div>
            </details>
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

             <FormField label={t("spec.localMode")}>
               <Select value={localMode} onChange={(event) => setLocalMode(event.target.value)}>
                 <option value="single">{t("spec.localSingle")}</option>
                 <option value="pair">{t("spec.localPair")}</option>
               </Select>
             </FormField>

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

            {localMode === "pair" && (
              <FormField label={t("spec.rightPrimerSeq")}>
                <Textarea className="mono min-h-[70px] text-sm" spellCheck={false} value={localRightSeq} onChange={(event) => setLocalRightSeq(event.target.value)} />
              </FormField>
            )}

            <FormField label={t("spec.templateSeq")}>
              <div className="flex items-center justify-end gap-1">
                {initialSequence && (
                  <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={bringTemplateFromDesign}>
                    {t("spec.bringFromDesign")}
                  </Button>
                )}
                <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={openSaveTemplate}>
                  <Save className="h-3.5 w-3.5" />
                  {t("spec.saveAsTemplate")}
                </Button>
              </div>
              <Textarea
                className="mono min-h-[140px] text-sm"
                placeholder={language === "zh" ? "粘贴模板 DNA 序列..." : "Paste template DNA sequence..."}
                spellCheck={false}
                value={templateSeq}
                onChange={(e) => onTemplateChange(e.target.value)}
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
                disabled={localPending}
              >
                {localPending ? (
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
        {bowtieStatus && (
          <StatusMessage type={bowtieStatus.type} onDismiss={() => setBowtieStatus(null)}>
            {bowtieStatus.message}
          </StatusMessage>
        )}
      </div>

      {/* Results */}
      <div className="min-w-0">
        {bowtieJob?.result && (
          <Card className="mb-4">
            <CardHeader><CardTitle className="text-base">{t("spec.bowtieResults")}</CardTitle></CardHeader>
            <CardContent><BowtieJobSummary job={bowtieJob} t={t} language={language} /></CardContent>
          </Card>
        )}
        <Card>
          <CardHeader>
            <CardTitle>{language === "zh" ? "检查结果" : "Results"}</CardTitle>
          </CardHeader>
          <CardContent>
            {localPending ? (
              <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
                <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                {t("spec.checking")}
              </div>
            ) : localResult ? (
              <div className="space-y-4">
                {localMode === "pair" ? <LocalPairSummary result={localResult} t={t} language={language} /> : <SpecSummary result={localResult} t={t} language={language} />}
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
      <SaveTemplateDialog
        open={saveTemplateOpen}
        onSave={saveTemplate}
        onCancel={() => setSaveTemplateOpen(false)}
        saving={saveTemplateMutation.isPending}
        t={t}
      />
    </div>
  )
}
