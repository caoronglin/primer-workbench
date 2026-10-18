import { useState } from "react"
import { ChevronDown, ChevronRight, CircleAlert, Clock3, Copy, Gauge, RefreshCw, XCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Select } from "@/components/ui/select"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import ConfirmDialog from "@/shared/components/feedback/ConfirmDialog"
import { useT, useI18n } from "@/shared/lib/i18n"
import { isActiveJobStatus, normalizeJobStatus, useCancelJob, useJobDetails, useJobHistory, useJobQueueStatus } from "./useJobHistory"

const STATUS_OPTIONS = ["pending", "queued", "running", "completed", "failed", "cancelled", "interrupted"]
const JOB_TYPE_OPTIONS = ["outward_design", "primer_design", "genome_upload", "genome_resource_install", "genome_scan_cds", "gene_cds_extract", "annotation_upload", "specificity_check", "batch_design", "promoter_design", "export"]
const JOB_TYPE_KEYS = { outward_design: "outward.title", primer_design: "jobs.type.primerDesign", design: "jobs.type.primerDesign", genome_upload: "jobs.type.genomeUpload", genome_resource_install: "jobs.type.genomeResourceInstall", genome_scan_cds: "jobs.type.genomeScanCds", gene_cds_extract: "jobs.type.geneCdsExtract", annotation_upload: "jobs.type.annotationUpload", specificity_check: "jobs.type.specificityCheck", batch_design: "jobs.type.batchDesign", promoter_design: "jobs.type.promoterDesign", export: "jobs.type.export" }
const RAW_VALUE_LIMIT = 12_000

export function formatJobType(jobType, t) {
  const normalized = String(jobType || "").trim().toLowerCase()
  if (!normalized) return t("jobs.unknownType")
  const translated = t(JOB_TYPE_KEYS[normalized] || "jobs.unknownType")
  return translated !== t("jobs.unknownType") ? translated : normalized.replace(/_/g, " ")
}
export function serializeJobValue(value) {
  if (value == null) return ""
  if (typeof value === "string") return value
  try { return JSON.stringify(value, null, 2) } catch { return String(value) }
}
export function hasJobDetails(job) {
  return Boolean(job?.has_result || job?.has_error || job?.has_metadata || job?.result != null || job?.error || Object.keys(job?.metadata || {}).length > 0)
}
export function formatDuration(startedAt, completedAt, t) {
  if (!startedAt || !completedAt) return "—"
  const milliseconds = new Date(completedAt).getTime() - new Date(startedAt).getTime()
  if (!Number.isFinite(milliseconds) || milliseconds < 0) return "—"
  const seconds = Math.round(milliseconds / 1000)
  if (seconds < 60) return t("jobs.durationSeconds", { count: seconds })
  const minutes = Math.floor(seconds / 60)
  const remainder = seconds % 60
  return remainder ? t("jobs.durationMinutesSeconds", { minutes, seconds: remainder }) : t("jobs.durationMinutes", { count: minutes })
}
function formatDate(value, language) {
  if (!value) return "—"
  try { return new Intl.DateTimeFormat(language === "zh" ? "zh-CN" : "en-US", { dateStyle: "short", timeStyle: "short" }).format(new Date(value)) } catch { return String(value) }
}
function statusVariant(status) {
  const normalized = normalizeJobStatus(status)
  if (["completed", "succeeded"].includes(normalized)) return "success"
  if (normalized === "failed") return "destructive"
  if (["cancelled", "interrupted"].includes(normalized)) return "warning"
  return isActiveJobStatus(normalized) ? "accent" : "secondary"
}
function statusLabel(status, t) { return t("status." + (normalizeJobStatus(status) || "pending")) }
function progressValue(job) { const percent = Number(job?.progress?.percent); return Number.isFinite(percent) ? Math.max(0, Math.min(100, percent)) : undefined }

function CopyButton({ value, label, t }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => { try { await navigator.clipboard?.writeText(value); setCopied(true); window.setTimeout(() => setCopied(false), 1500) } catch { setCopied(false) } }
  return <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={copy} aria-label={label}><Copy className="mr-1 h-3.5 w-3.5" aria-hidden="true" />{copied ? t("copied") : t("copy")}</Button>
}
function formatHistorySummary(value, t) {
  if (!value) return ""
  if (typeof value === "string") return value
  if (typeof value !== "object") return String(value)
  const labels = {
    pair_count: t("jobs.pairCount"),
    row_count: t("jobs.rowCount"),
    item_count: t("jobs.itemCount"),
    report_count: t("jobs.reportCount"),
    result_count: t("jobs.resultCount"),
  }
  return Object.entries(value)
    .filter(([key, item]) => key !== "kind" && item != null)
    .map(([key, item]) => (labels[key] || key.replace(/_/g, " ")) + ": " + item)
    .join(" · ")
}

function RawDetail({ label, value, t }) {
  const [open, setOpen] = useState(false)
  const fullText = serializeJobValue(value)
  const text = fullText.slice(0, RAW_VALUE_LIMIT)
  const id = "job-raw-" + label.replace(/\s+/g, "-").toLowerCase()
  return <div className="rounded border bg-muted/10"><button type="button" className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-xs font-medium hover:bg-muted/30" onClick={() => setOpen((current) => !current)} aria-expanded={open} aria-controls={id}><span>{label}</span>{open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}</button>{open && <div id={id} className="space-y-2 border-t p-3"><div className="flex justify-end"><CopyButton value={text} label={t("jobs.copyRawData")} t={t} /></div><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed">{text}</pre>{fullText.length > RAW_VALUE_LIMIT && <p className="text-xs text-muted-foreground">{t("jobs.rawDataTruncated")}</p>}</div>}</div>
}
function JobDetails({ job, summary, language, t }) {
  if (!job) return <p className="text-sm text-muted-foreground">{t("jobs.loadingDetails")}</p>
  const hasRaw = job.result != null || job.error || Object.keys(job.metadata || {}).length > 0
  return <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(16rem,0.7fr)]"><div className="min-w-0 space-y-3"><div><div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{t("jobs.summary")}</div><p className="mt-1 whitespace-pre-wrap break-words text-sm">{formatHistorySummary(job.result_summary || job.summary || summary.summary, t) || job.progress?.message || "—"}</p></div>{job.error && <div><div className="text-[11px] font-semibold uppercase tracking-wide text-destructive">{t("jobs.error")}</div><p className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words rounded border border-destructive/20 bg-destructive/5 p-3 text-sm">{job.error}</p></div>}</div><dl className="min-w-0 grid grid-cols-2 gap-x-4 gap-y-2 text-xs"><div><dt className="text-muted-foreground">{t("jobs.created")}</dt><dd>{formatDate(job.created_at, language)}</dd></div><div><dt className="text-muted-foreground">{t("jobs.started")}</dt><dd>{formatDate(job.started_at, language)}</dd></div><div><dt className="text-muted-foreground">{t("jobs.completed")}</dt><dd>{formatDate(job.completed_at, language)}</dd></div><div><dt className="text-muted-foreground">{t("jobs.duration")}</dt><dd>{formatDuration(job.started_at, job.completed_at, t)}</dd></div></dl>{hasRaw && <div className="min-w-0 space-y-2 lg:col-span-2"><div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{t("jobs.rawDetails")}</div>{job.result != null && <RawDetail label={t("jobs.result")} value={job.result} t={t} />}{Object.keys(job.metadata || {}).length > 0 && <RawDetail label={t("jobs.metadata")} value={job.metadata} t={t} />}</div>}</div>
}
function JobCard({ job: summary, expanded, onToggle, onCancel, cancelling, language, t }) {
  const status = normalizeJobStatus(summary.status) || "pending"
  const active = isActiveJobStatus(status)
  const percent = progressValue(summary)
  const expandable = hasJobDetails(summary)
  const detailsId = "job-details-" + summary.job_id
  const detailsQuery = useJobDetails(summary.job_id, { enabled: expanded && expandable })
  const label = summary.label || formatJobType(summary.job_type, t)
  return <article className="border-b p-4 last:border-0"><div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between"><div className="min-w-0 space-y-1"><div className="flex flex-wrap items-center gap-2"><Badge variant={statusVariant(status)}>{statusLabel(status, t)}</Badge><span className="text-xs text-muted-foreground">{formatJobType(summary.job_type, t)}</span></div><h2 className="truncate font-medium" title={label}>{label}</h2><p className="line-clamp-2 text-sm text-muted-foreground">{formatHistorySummary(summary.summary, t) || summary.progress?.message || t("jobs.noSummary")}</p><div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground"><span>{t("jobs.created")}: {formatDate(summary.created_at, language)}</span><span>{t("jobs.duration")}: {formatDuration(summary.started_at, summary.completed_at, t)}</span><code className="max-w-[16rem] truncate" title={summary.job_id}>{summary.job_id || "—"}</code>{summary.job_id && <CopyButton value={summary.job_id} label={t("jobs.copyJobId")} t={t} />}</div></div><div className="flex shrink-0 items-center gap-2">{active && <Button type="button" variant="outline" size="sm" className="text-danger hover:text-danger" onClick={onCancel} disabled={cancelling}><XCircle className="h-3.5 w-3.5" />{cancelling ? t("jobs.cancelling") : t("jobs.cancel")}</Button>}{expandable && <Button type="button" variant="outline" size="sm" onClick={onToggle} aria-expanded={expanded} aria-controls={detailsId} aria-label={expanded ? t("jobs.hideDetailsFor", { label }) : t("jobs.showDetailsFor", { label })}>{expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}{expanded ? t("jobs.hideDetails") : t("jobs.details")}</Button>}</div></div><div className="mt-3 flex items-center gap-2"><ProgressBar value={percent} label={t("jobs.progress")} variant={status === "failed" ? "error" : status === "completed" ? "success" : "primary"} className="min-w-[72px] flex-1" /><span className="w-9 text-right font-mono text-[10px] text-muted-foreground">{percent == null ? "—" : Math.round(percent) + "%"}</span></div>{expanded && expandable && <section id={detailsId} className="mt-4 border-t pt-4" aria-label={t("jobs.details")}>{detailsQuery.isError ? <StatusMessage type="error">{detailsQuery.error?.message || t("jobs.loadDetailsError")}</StatusMessage> : <JobDetails job={detailsQuery.data} summary={summary} language={language} t={t} />}</section>}</article>
}

export function QueueSummary({ queue, isPending, isError, t }) {
  const priorities = queue?.priorities || {}
  const metrics = [
    [t("jobs.queueRunning"), queue?.running ?? "—"],
    [t("jobs.queueQueued"), queue?.queued ?? "—"],
    [t("jobs.queueCapacity"), queue?.capacity ?? "—"],
    [t("jobs.queueOldestWait"), queue ? t("jobs.queueSeconds", { count: Number(queue.oldest_queued_wait_seconds || 0).toFixed(1) }) : "—"],
    [t("jobs.queueDeduplicated"), queue?.submissions?.deduplicated ?? "—"],
  ]
  return <Card><CardHeader className="pb-3"><CardTitle className="flex items-center gap-2 text-base"><Gauge className="h-4 w-4 text-primary" />{t("jobs.queueTitle")}</CardTitle><CardDescription>{t("jobs.queueDescription")}</CardDescription></CardHeader><CardContent className="space-y-3">{isPending ? <p className="text-sm text-muted-foreground">{t("loading")}</p> : isError ? <p className="text-sm text-muted-foreground">{t("jobs.queueUnavailable")}</p> : <><dl className="grid grid-cols-2 gap-2 sm:grid-cols-5">{metrics.map(([label, value]) => <div key={label} className="rounded-md border bg-muted/10 px-3 py-2"><dt className="text-[11px] text-muted-foreground">{label}</dt><dd className="mt-0.5 text-sm font-semibold tabular-nums">{value}</dd></div>)}</dl><div className="flex flex-wrap gap-2">{["interactive", "normal", "background"].map((priority) => <Badge key={priority} variant="outline">{t(`jobs.priority.${priority}`)} · {priorities[priority]?.running || 0} {t("jobs.queueRunningShort")} / {priorities[priority]?.queued || 0} {t("jobs.queueQueuedShort")}</Badge>)}</div></>}</CardContent></Card>
}

export default function JobHistoryPage() {
  const t = useT(); const { language } = useI18n()
  const [status, setStatus] = useState(""); const [jobType, setJobType] = useState(""); const [expandedId, setExpandedId] = useState(null); const [cancellingId, setCancellingId] = useState(null); const [notice, setNotice] = useState(null); const [confirmJob, setConfirmJob] = useState(null)
  const { jobs, isPending, isFetching, isError, error, refetch } = useJobHistory({ status, jobType, limit: 50 }); const queueQuery = useJobQueueStatus(); const cancelMutation = useCancelJob()
  const confirmCancel = async () => { const job = confirmJob; if (!job?.job_id) return; setConfirmJob(null); setNotice(null); setCancellingId(job.job_id); try { await cancelMutation.mutateAsync(job.job_id); setNotice({ type: "success", message: t("jobs.cancelSuccess") }) } catch (cancelError) { setNotice({ type: "error", message: cancelError?.message || t("jobs.cancelError") }) } finally { setCancellingId(null) } }
  return <div className="mx-auto max-w-5xl space-y-4 p-4 sm:p-6"><Card><CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between"><div><CardTitle className="flex items-center gap-2 text-lg"><Clock3 className="h-5 w-5 text-primary" />{t("jobs.title")}</CardTitle><CardDescription>{t("jobs.description")}</CardDescription></div><Button type="button" variant="outline" size="sm" onClick={() => { refetch(); queueQuery.refetch() }} disabled={isFetching || queueQuery.isFetching}><RefreshCw className={isFetching ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />{isFetching ? t("jobs.refreshing") : t("jobs.refresh")}</Button></CardHeader><CardContent className="space-y-4">{notice && <StatusMessage type={notice.type} onDismiss={() => setNotice(null)}>{notice.message}</StatusMessage>}{isError && <StatusMessage type="error">{error?.message || t("jobs.loadError")}</StatusMessage>}<div className="grid gap-3 sm:grid-cols-2"><label className="grid gap-1.5 text-xs font-medium"><span>{t("jobs.statusFilter")}</span><Select value={status} onChange={(event) => setStatus(event.target.value)} aria-label={t("jobs.statusFilter")}><option value="">{t("jobs.allStatuses")}</option>{STATUS_OPTIONS.map((value) => <option key={value} value={value}>{statusLabel(value, t)}</option>)}</Select></label><label className="grid gap-1.5 text-xs font-medium"><span>{t("jobs.typeFilter")}</span><Select value={jobType} onChange={(event) => setJobType(event.target.value)} aria-label={t("jobs.typeFilter")}><option value="">{t("jobs.allTypes")}</option>{JOB_TYPE_OPTIONS.map((value) => <option key={value} value={value}>{formatJobType(value, t)}</option>)}</Select></label></div>{(status || jobType) && <Button type="button" variant="ghost" size="sm" onClick={() => { setStatus(""); setJobType("") }}>{t("jobs.clearFilters")}</Button>}</CardContent></Card><QueueSummary queue={queueQuery.data} isPending={queueQuery.isPending} isError={queueQuery.isError} t={t} /><Card><CardContent className="p-0" aria-live="polite">{isPending ? <div className="flex items-center justify-center gap-2 p-10 text-sm text-muted-foreground"><RefreshCw className="h-4 w-4 animate-spin" />{t("loading")}</div> : jobs.length === 0 ? <div className="flex flex-col items-center justify-center gap-2 p-12 text-center text-sm text-muted-foreground"><CircleAlert className="h-8 w-8 opacity-50" /><span>{t("jobs.empty")}</span></div> : <div>{jobs.map((job) => <JobCard key={job.job_id} job={job} expanded={expandedId === job.job_id} onToggle={() => setExpandedId((current) => current === job.job_id ? null : job.job_id)} onCancel={() => job?.job_id && setConfirmJob(job)} cancelling={cancellingId === job.job_id} language={language} t={t} />)}</div>}</CardContent></Card><ConfirmDialog open={Boolean(confirmJob)} title={t("jobs.cancel")} description={t("jobs.cancelConfirm")} onCancel={() => setConfirmJob(null)} onConfirm={confirmCancel} /></div>
}
