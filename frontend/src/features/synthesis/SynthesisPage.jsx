import { useState } from "react"
import { AlertTriangle, CheckCircle2, Dna, FlaskConical, Loader2, Play, Save, XCircle } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Select } from "@/components/ui/select"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useT } from "@/shared/lib/i18n"
import { useJob, useSaveSynthesisTemplate, useSynthesisOptimize } from "@/shared/api/hooks"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"

const DRAFT_DEFAULTS = {
  inputKind: "protein",
  sequence: "",
  seed: "7",
  maxHomopolymer: "",
  avoidEnzymes: "",
  avoidPatterns: "",
}

// The optimiser can run for tens of seconds on a long CDS, so the UI has to
// keep the finished report on screen while a new run is queued rather than
// blanking it — a user comparing two constraints needs both.
const TERMINAL = new Set(["completed", "succeeded", "failed", "cancelled", "interrupted"])

/**
 * Renders a failed run with a cause the user can act on.
 *
 * `Job.error` is a plain string on the wire, so `error.message` is always
 * undefined — reading it as an object silently produced a generic "job failed"
 * for every failure. `error_code` is what separates "your constraints are
 * impossible" from "the solver ran out of time": the first is a request the
 * user can revise, the second is a limit they can raise. A run with no code is
 * something unexpected, and it says so rather than borrowing either label.
 */
function JobFailure({ job, t }) {
  const code = job.error_code
  const heading =
    code === "synthesis_infeasible"
      ? t("synthesis.jobInfeasible")
      : code === "synthesis_timeout"
        ? t("synthesis.jobTimeout")
        : t("synthesis.jobFailed")
  return (
    <StatusMessage variant="error">
      <div className="space-y-1">
        <p className="font-medium">{heading}</p>
        {job.error ? <p className="text-sm text-muted-foreground break-words">{job.error}</p> : null}
      </div>
    </StatusMessage>
  )
}

function enzymeList(raw) {
  return [...new Set(raw.split(/[\s,]+/).map((name) => name.trim()).filter(Boolean))]
}

function patternList(raw) {
  return [...new Set(raw.split(/[\s,]+/).map((item) => item.trim().toUpperCase()).filter(Boolean))]
}

function StatusIcon({ satisfied }) {
  return satisfied ? (
    <CheckCircle2 className="size-4 shrink-0 text-[color:var(--success)]" aria-hidden="true" />
  ) : (
    <XCircle className="size-4 shrink-0 text-[color:var(--danger)]" aria-hidden="true" />
  )
}

function ConstraintRow({ status, t }) {
  return (
    <li className="flex items-start gap-2 text-sm">
      <StatusIcon satisfied={status.satisfied_after} />
      <div className="min-w-0">
        <p className="font-medium">
          {status.name}
          <span className="ml-2 text-xs text-muted-foreground">
            {t("synthesis.constraintBeforeAfter", {
              before: status.violations_before,
              after: status.violations_after,
            })}
          </span>
        </p>
        {status.detail ? <p className="text-xs text-muted-foreground">{status.detail}</p> : null}
      </div>
    </li>
  )
}

function SaveTemplate({ jobId, t }) {
  const save = useSaveSynthesisTemplate()
  const [name, setName] = useState("")
  const [saved, setSaved] = useState(null)

  const submit = (event) => {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) return
    save.mutate(
      { jobId, name: trimmed },
      { onSuccess: (payload) => setSaved(payload?.name || trimmed) },
    )
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2 border-t pt-4">
      <FormField label={t("synthesis.templateName")} htmlFor="synthesis-template-name">
        <Input
          id="synthesis-template-name"
          value={name}
          onChange={(event) => {
            setName(event.target.value)
            setSaved(null)
          }}
          className="w-56"
        />
      </FormField>
      <Button type="submit" disabled={!name.trim() || save.isPending} data-testid="synthesis-save-template">
        {save.isPending ? (
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        ) : (
          // Beside a text label, so the icon is decoration rather than the
          // control's only content.
          <Save className="size-4" aria-hidden="true" />
        )}
        {t("synthesis.saveTemplate")}
      </Button>
      {saved ? (
        <span className="text-sm text-muted-foreground" data-testid="synthesis-template-saved">
          {t("synthesis.templateSaved", { name: saved })}
        </span>
      ) : null}
      {save.isError ? <StatusMessage variant="error">{save.error?.message}</StatusMessage> : null}
    </form>
  )
}

function Report({ report, jobId, t }) {
  if (!report) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Dna className="size-4" aria-hidden="true" />
          {t("synthesis.resultTitle")}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-2" data-testid="synthesis-verdict">
          <Badge variant={report.protein_identical ? "success" : "destructive"}>
            {report.protein_identical
              ? t("synthesis.proteinIdentical")
              : t("synthesis.proteinChanged", { ratio: report.protein_identity_ratio })}
          </Badge>
          <Badge variant="outline">{t("synthesis.changedCodons", { n: report.changed_codon_count })}</Badge>
          <Badge variant="outline">{t("synthesis.changedBases", { n: report.changed_nucleotide_count })}</Badge>
          <Badge variant="outline">{t("synthesis.elapsed", { ms: report.elapsed_ms })}</Badge>
        </div>

        {report.warnings?.length ? (
          <div role="alert" className="rounded-md border border-[color:var(--warn)]/40 p-3 text-sm">
            {report.warnings.map((warning) => (
              <p key={warning} className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[color:var(--warn)]" aria-hidden="true" />
                {warning}
              </p>
            ))}
          </div>
        ) : null}

        <ul className="space-y-2" data-testid="synthesis-constraints">
          {report.constraints.map((status) => (
            <ConstraintRow key={status.name} status={status} t={t} />
          ))}
        </ul>

        <div className="space-y-2">
          <p className="text-sm font-medium">{t("synthesis.baselineDna")}</p>
          <p className="break-all rounded-md bg-muted/40 p-2 font-mono text-xs" data-testid="synthesis-baseline">
            {report.baseline_dna}
          </p>
          <p className="text-sm font-medium">{t("synthesis.optimizedDna")}</p>
          <p className="break-all rounded-md bg-muted/40 p-2 font-mono text-xs" data-testid="synthesis-optimized">
            {report.optimized_dna}
          </p>
        </div>

        <div className="rounded-md border border-dashed p-3 text-xs text-muted-foreground space-y-1">
          <p data-testid="synthesis-score">{t("synthesis.scoreRaw", { value: report.objective_score_raw })}</p>
          <p>{report.objective_score_note}</p>
          <p data-testid="synthesis-usage">
            {t("synthesis.usageFrequency", { value: report.objective.mean_codon_usage_frequency })}
          </p>
          <p>{report.objective.interpretation}</p>
          <p className="font-mono">
            {report.objective.codon_table_id} · {report.objective.codon_table_sha256.slice(0, 12)}
          </p>
        </div>

        {report.diff_sites?.length ? (
          <details className="text-sm">
            <summary className="cursor-pointer font-medium">
              {t("synthesis.diffTitle", { n: report.diff_sites.length })}
            </summary>
            <div className="mt-2 max-h-64 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-muted-foreground">
                  <tr>
                    <th className="py-1 pr-2">{t("synthesis.diffCodonIndex")}</th>
                    <th className="py-1 pr-2">{t("synthesis.diffBefore")}</th>
                    <th className="py-1 pr-2">{t("synthesis.diffAfter")}</th>
                    <th className="py-1">{t("synthesis.diffAminoAcid")}</th>
                  </tr>
                </thead>
                <tbody>
                  {report.diff_sites.slice(0, 200).map((site) => (
                    <tr key={site.codon_index}>
                      <td className="py-0.5 pr-2 font-mono">{site.codon_index}</td>
                      <td className="py-0.5 pr-2 font-mono">{site.baseline_codon}</td>
                      <td className="py-0.5 pr-2 font-mono">{site.optimized_codon}</td>
                      <td className="py-0.5">{site.amino_acid}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
        <SaveTemplate jobId={jobId} t={t} />
      </CardContent>
    </Card>
  )
}

export default function SynthesisPage() {
  const t = useT()
  const [draft, setDraft] = useDebouncedStorage("primer3-synthesis-draft-v1", DRAFT_DEFAULTS)
  const [jobId, setJobId] = useState(null)
  const optimize = useSynthesisOptimize()
  const job = useJob(jobId)
  const report = job.data?.status === "completed" ? job.data.result : null

  const update = (key) => (event) => setDraft((previous) => ({ ...previous, [key]: event.target.value }))

  const run = () => {
    const homopolymer = Number.parseInt(draft.maxHomopolymer, 10)
    optimize.mutate(
      {
        input_kind: draft.inputKind,
        sequence: draft.sequence.trim().toUpperCase(),
        genetic_code: "standard",
        seed: draft.inputKind === "protein" ? Number.parseInt(draft.seed, 10) || 0 : null,
        constraints: {
          avoid_enzyme_sites: enzymeList(draft.avoidEnzymes),
          max_homopolymer: Number.isFinite(homopolymer) ? homopolymer : null,
          avoid_patterns: patternList(draft.avoidPatterns),
        },
      },
      { onSuccess: (payload) => setJobId(payload.job_id) },
    )
  }

  const running = optimize.isPending || (jobId && !TERMINAL.has(job.data?.status))
  const seedInvalid = draft.inputKind === "protein" && !Number.isInteger(Number.parseInt(draft.seed, 10))
  const sequenceEmpty = draft.sequence.trim().length === 0

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FlaskConical className="size-4" aria-hidden="true" />
            {t("synthesis.title")}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <FormField label={t("synthesis.inputKind")} htmlFor="synthesis-kind">
            <Select
              id="synthesis-kind"
              value={draft.inputKind}
              onChange={(event) => setDraft((previous) => ({ ...previous, inputKind: event.target.value }))}
            >
              <option value="protein">{t("synthesis.kindProtein")}</option>
              <option value="cds">{t("synthesis.kindCds")}</option>
            </Select>
          </FormField>

          <FormField label={t("synthesis.sequence")} htmlFor="synthesis-sequence">
            <Textarea
              id="synthesis-sequence"
              rows={8}
              value={draft.sequence}
              onChange={update("sequence")}
              placeholder={draft.inputKind === "protein" ? t("synthesis.placeholderProtein") : t("synthesis.placeholderCds")}
            />
          </FormField>

          {draft.inputKind === "protein" ? (
            <FormField
              label={t("synthesis.seed")}
              htmlFor="synthesis-seed"
              hint={t("synthesis.seedHint")}
              error={seedInvalid ? t("synthesis.seedInvalid") : null}
            >
              <Input
                id="synthesis-seed"
                type="number"
                min={0}
                value={draft.seed}
                onChange={update("seed")}
              />
            </FormField>
          ) : null}

          <div className="grid gap-4 md:grid-cols-3">
            <FormField label={t("synthesis.avoidEnzymes")} htmlFor="synthesis-enzymes" hint={t("synthesis.avoidEnzymesHint")}>
              <Input id="synthesis-enzymes" value={draft.avoidEnzymes} onChange={update("avoidEnzymes")} />
            </FormField>
            <FormField label={t("synthesis.maxHomopolymer")} htmlFor="synthesis-homopolymer" hint={t("synthesis.maxHomopolymerHint")}>
              <Input
                id="synthesis-homopolymer"
                type="number"
                min={4}
                max={12}
                value={draft.maxHomopolymer}
                onChange={update("maxHomopolymer")}
              />
            </FormField>
            <FormField label={t("synthesis.avoidPatterns")} htmlFor="synthesis-patterns" hint={t("synthesis.avoidPatternsHint")}>
              <Input id="synthesis-patterns" value={draft.avoidPatterns} onChange={update("avoidPatterns")} />
            </FormField>
          </div>

          <div className="flex items-center gap-2">
            <Button onClick={run} disabled={running || seedInvalid || sequenceEmpty} data-testid="synthesis-run">
              {running ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Play className="size-4" aria-hidden="true" />}
              {t("synthesis.run")}
            </Button>
            {running && job.data?.progress?.message ? (
              <span className="text-sm text-muted-foreground">{job.data.progress.message}</span>
            ) : null}
          </div>

          {optimize.isError ? <StatusMessage variant="error">{optimize.error.message}</StatusMessage> : null}
          {job.data?.status === "failed" ? <JobFailure job={job.data} t={t} /> : null}
          {job.data?.status === "cancelled" ? <StatusMessage variant="warning">{t("synthesis.jobCancelled")}</StatusMessage> : null}
        </CardContent>
      </Card>

      <Report report={report} jobId={jobId} t={t} />
    </div>
  )
}
