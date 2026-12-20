import { useEffect, useRef, useState } from "react"
import { useMutation } from "@tanstack/react-query"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { useT } from "@/shared/lib/i18n"
import { apiClient } from "@/shared/api/client"
import { useJob } from "@/shared/api/hooks"
import { useCancelJob } from "@/features/jobs/useJobHistory"
import StatusMessage from "@/shared/components/feedback/StatusMessage"

const TERMINAL = new Set(["completed", "failed", "cancelled", "interrupted"])

export default function GeneCdsExtractor({ genomeId, hasAnnotation }) {
  const t = useT()
  const [geneId, setGeneId] = useState("")
  const [transcriptId, setTranscriptId] = useState("")
  const [jobId, setJobId] = useState(null)
  const [copyState, setCopyState] = useState(null)
  const [downloadUrl, setDownloadUrl] = useState(null)
  const [optionsOpen, setOptionsOpen] = useState(false)
  const [detailsOpen, setDetailsOpen] = useState(false)
  const controller = useRef(null)
  const submitting = useRef(false)
  const job = useJob(jobId)
  const cancel = useCancelJob()
  const extract = useMutation({
    mutationFn: ({ payload, signal }) => apiClient.post(
      `/api/v1/genomes/${encodeURIComponent(genomeId)}/cds/extract`, payload, { signal },
    ),
  })
  const report = job.data?.status === "completed" ? job.data.result : null
  // An unreachable status endpoint is not a running job: unlock the form and
  // let the user retry the poll instead of trapping every control.
  const jobPollFailed = Boolean(job.isError)
  const running = extract.isPending || Boolean(jobId && !jobPollFailed && !TERMINAL.has(job.data?.status))
  const error = extract.error?.message ||
    (job.data?.status === "failed" ? job.data.error : null) || cancel.error?.message
  const resetCancel = cancel.reset

  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => {
    if (!report?.fasta) return
    const url = URL.createObjectURL(new Blob([report.fasta], { type: "text/plain;charset=utf-8" }))
    setDownloadUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [report])

  async function run(event) {
    event.preventDefault()
    if (submitting.current || running || !geneId.trim()) return
    submitting.current = true
    controller.current?.abort()
    const current = new AbortController()
    controller.current = current
    setJobId(null)
    setCopyState(null)
    setDownloadUrl(null)
    resetCancel?.()
    try {
      const response = await extract.mutateAsync({
        payload: { gene_id: geneId.trim(), ...(transcriptId.trim() ? { transcript_id: transcriptId.trim() } : {}) },
        signal: current.signal,
      })
      if (!current.signal.aborted) setJobId(response.job_id)
    } catch {
      // useMutation 的 error 状态统一展示请求错误。
    } finally {
      submitting.current = false
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(report.fasta)
      setCopyState("copied")
    } catch {
      setCopyState("failed")
    }
  }

  function update(setter, value) {
    setter(value)
    setJobId(null)
    setDownloadUrl(null)
    setCopyState(null)
    extract.reset()
    resetCancel?.()
  }

  return (
    <Card>
      <CardHeader><CardTitle className="text-base">{t("geneCds.title")}</CardTitle></CardHeader>
      <CardContent className="min-w-0 space-y-3">
        <p className="text-sm text-muted-foreground">{t("geneCds.help")}</p>
        {!hasAnnotation && <StatusMessage type="warning">{t("geneCds.annotationRequired")}</StatusMessage>}
        <form onSubmit={run} className="space-y-3">
          <label className="block space-y-1 text-sm">
            <span>{t("geneCds.geneId")}</span>
            <Input value={geneId} maxLength={256} required disabled={running || !hasAnnotation}
              onChange={(event) => update(setGeneId, event.target.value)} placeholder="Zm00001eb000010" />
          </label>
          <details onToggle={(event) => setOptionsOpen(event.currentTarget.open)}>
            <summary className="min-h-11 cursor-pointer rounded py-2 text-sm text-muted-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
              {t("geneCds.options")}: {transcriptId.trim() || t("geneCds.defaultChoice")}
            </summary>
            {optionsOpen && <label className="block space-y-1 pb-2 text-sm">
              <span>{t("geneCds.transcriptId")}</span>
              <Input value={transcriptId} maxLength={256} aria-label={t("geneCds.transcriptId")} disabled={running || !hasAnnotation}
                onChange={(event) => update(setTranscriptId, event.target.value)} placeholder={t("geneCds.transcriptId")} />
              <span className="block text-xs text-muted-foreground">{t("geneCds.longest")}</span>
            </label>}
          </details>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={running || !hasAnnotation || !geneId.trim()}>{t("geneCds.extract")}</Button>
            {running && jobId && <Button type="button" variant="outline" disabled={cancel.isPending}
              onClick={() => cancel.mutate(jobId)}>{t("cancel")}</Button>}
          </div>
        </form>
        {running && <p role="status" className="text-sm">{t("geneCds.running")}</p>}
        {error && <StatusMessage type="error">{error}</StatusMessage>}
        {jobPollFailed && <StatusMessage type="error">
          <p>{t("job.pollFailed")}</p>
          <Button type="button" size="sm" variant="outline" className="mt-2" onClick={() => job.refetch()}>{t("job.retryPoll")}</Button>
        </StatusMessage>}
        {job.data?.status === "cancelled" && <p role="status">{t("geneCds.cancelled")}</p>}
        {job.data?.status === "interrupted" && <StatusMessage type="warning">{t("geneCds.interrupted")}</StatusMessage>}
        {report && <div className="min-w-0 space-y-2">
          <p className="break-words text-sm">{t("geneCds.selected", {
            transcript: report.transcript_id, count: report.transcript_count, length: report.length, strand: report.strand,
          })}</p>
          <textarea readOnly wrap="off" value={report.fasta} aria-label={t("geneCds.fasta")} rows={6}
            className="w-full min-w-0 rounded border bg-background p-2 font-mono text-xs" />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" onClick={copy}>{t("copy")}</Button>
            {downloadUrl && <a className="text-sm underline" href={downloadUrl}
              download={`${report.transcript_id.replace(/[^a-zA-Z0-9._-]/g, "_")}.cds.fasta`}>{t("download")}</a>}
            {copyState && <span role="status" className="text-sm">{t(copyState === "copied" ? "copied" : "geneCds.copyFailed")}</span>}
          </div>
          <details onToggle={(event) => setDetailsOpen(event.currentTarget.open)}>
            <summary className="min-h-11 cursor-pointer rounded py-2 text-sm text-muted-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">{t("geneCds.details")}</summary>
            {detailsOpen && <div className="space-y-2 text-xs text-muted-foreground">
              <p>{report.selection === "longest_cds" ? t("geneCds.longest") : t("geneCds.explicit")}</p>
              <p className="break-words">{t("geneCds.segments")}: {report.seqid} · {report.segments.map(
                (segment) => `${segment.start}–${segment.end} (phase ${segment.phase ?? "."})`,
              ).join("; ")}</p>
              <p>{t("geneCds.phaseNote")}</p>
            </div>}
          </details>
        </div>}
      </CardContent>
    </Card>
  )
}
