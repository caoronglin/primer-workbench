import { useState } from "react"
import {
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Clock3,
  RefreshCw,
  XCircle,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Select } from "@/components/ui/select"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import ConfirmDialog from "@/shared/components/feedback/ConfirmDialog"
import { useT, useI18n } from "@/shared/lib/i18n"
import {
  isActiveJobStatus,
  normalizeJobStatus,
  useCancelJob,
  useJobHistory,
} from "./useJobHistory"

const STATUS_OPTIONS = [
  "pending",
  "running",
  "completed",
  "failed",
  "cancelled",
  "interrupted",
]

const JOB_TYPE_OPTIONS = [
  "genome_upload",
  "specificity_check",
  "batch_design",
  "promoter_design",
  "export",
]

const JOB_TYPE_KEYS = {
  genome_upload: "jobs.type.genomeUpload",
  specificity_check: "jobs.type.specificityCheck",
  batch_design: "jobs.type.batchDesign",
  promoter_design: "jobs.type.promoterDesign",
  export: "jobs.type.export",
}

export function formatJobType(jobType, t) {
  const normalized = String(jobType || "").trim().toLowerCase()
  if (!normalized) return t("jobs.unknownType")
  const translated = t(JOB_TYPE_KEYS[normalized] || "jobs.unknownType")
  if (translated !== t("jobs.unknownType")) return translated
  return normalized.replace(/_/g, " ")
}

export function serializeJobValue(value) {
  if (value == null) return ""
  if (typeof value === "string") return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

export function hasJobDetails(job) {
  return job?.result != null || Boolean(job?.error) || Object.keys(job?.metadata || {}).length > 0
}

function formatDate(value, language) {
  if (!value) return "—"
  try {
    return new Intl.DateTimeFormat(language === "zh" ? "zh-CN" : "en-US", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(new Date(value))
  } catch {
    return String(value)
  }
}

function statusVariant(status) {
  const normalized = normalizeJobStatus(status)
  if (["completed", "succeeded"].includes(normalized)) return "success"
  if (normalized === "failed") return "destructive"
  if (["cancelled", "interrupted"].includes(normalized)) return "warning"
  if (isActiveJobStatus(normalized)) return "accent"
  return "secondary"
}

function statusLabel(status, t) {
  const normalized = normalizeJobStatus(status)
  return t("status." + (normalized || "pending"))
}

function progressValue(job) {
  const percent = Number(job?.progress?.percent)
  return Number.isFinite(percent) ? Math.max(0, Math.min(100, percent)) : undefined
}

function DetailBlock({ label, value }) {
  return (
    <div className="space-y-1">
      <div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{label}</div>
      <pre className="max-h-64 overflow-auto rounded border bg-muted/20 p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-words">
        {value}
      </pre>
    </div>
  )
}

function JobRow({ job, expanded, onToggle, onCancel, cancelling, language, t }) {
  const status = normalizeJobStatus(job.status) || "pending"
  const active = isActiveJobStatus(status)
  const percent = progressValue(job)
  const expandable = hasJobDetails(job)

  return (
    <>
      <tr className="border-b align-top last:border-0 hover:bg-muted/20">
        <td className="px-3 py-3">
          <div className="flex min-w-[155px] items-start gap-2">
            {expandable ? (
              <button
                type="button"
                className="mt-0.5 rounded p-0.5 hover:bg-muted"
                onClick={onToggle}
                aria-expanded={expanded}
                aria-label={t("jobs.details")}
              >
                {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
              </button>
            ) : (
              <span className="w-5" aria-hidden="true" />
            )}
            <div className="min-w-0">
              <code className="block truncate text-[11px]" title={job.job_id}>{job.job_id || "—"}</code>
              {job.progress?.message && (
                <div className="mt-1 max-w-[220px] truncate text-[11px] text-muted-foreground" title={job.progress.message}>
                  {job.progress.message}
                </div>
              )}
            </div>
          </div>
        </td>
        <td className="px-3 py-3 text-xs">{formatJobType(job.job_type, t)}</td>
        <td className="px-3 py-3">
          <Badge variant={statusVariant(status)}>{statusLabel(status, t)}</Badge>
        </td>
        <td className="min-w-[120px] px-3 py-3">
          <div className="flex items-center gap-2">
            <ProgressBar
              value={percent}
              label={t("jobs.progress")}
              variant={status === "failed" ? "error" : status === "completed" ? "success" : "primary"}
              className="min-w-[72px] flex-1"
            />
            <span className="w-9 text-right font-mono text-[10px] text-muted-foreground">
              {percent == null ? "—" : Math.round(percent) + "%"}
            </span>
          </div>
        </td>
        <td className="whitespace-nowrap px-3 py-3 text-[11px] text-muted-foreground">{formatDate(job.created_at, language)}</td>
        <td className="whitespace-nowrap px-3 py-3 text-[11px] text-muted-foreground">{formatDate(job.completed_at, language)}</td>
        <td className="px-3 py-3 text-right">
          {active && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="text-danger hover:text-danger"
              onClick={onCancel}
              disabled={cancelling}
            >
              <XCircle className="h-3.5 w-3.5" />
              {cancelling ? t("jobs.cancelling") : t("jobs.cancel")}
            </Button>
          )}
        </td>
      </tr>
      {expanded && expandable && (
        <tr className="border-b bg-muted/10 last:border-0">
          <td colSpan={7} className="px-10 py-4">
            <div className="grid gap-4 md:grid-cols-3">
              {job.result != null && <DetailBlock label={t("jobs.result")} value={serializeJobValue(job.result)} />}
              {job.error && <DetailBlock label={t("jobs.error")} value={job.error} />}
              {Object.keys(job.metadata || {}).length > 0 && (
                <DetailBlock label={t("jobs.metadata")} value={serializeJobValue(job.metadata)} />
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

export default function JobHistoryPage() {
  const t = useT()
  const { language } = useI18n()
  const [status, setStatus] = useState("")
  const [jobType, setJobType] = useState("")
  const [expandedId, setExpandedId] = useState(null)
  const [cancellingId, setCancellingId] = useState(null)
  const [notice, setNotice] = useState(null)
  const [confirmJob, setConfirmJob] = useState(null)
  const { jobs, isPending, isFetching, isError, error, refetch } = useJobHistory({ status, jobType, limit: 50 })
  const cancelMutation = useCancelJob()

  const handleCancel = (job) => {
    if (job?.job_id) setConfirmJob(job)
  }

  const confirmCancel = async () => {
    const job = confirmJob
    if (!job?.job_id) return
    setConfirmJob(null)
    setNotice(null)
    setCancellingId(job.job_id)
    try {
      await cancelMutation.mutateAsync(job.job_id)
      setNotice({ type: "success", message: t("jobs.cancelSuccess") })
    } catch (cancelError) {
      setNotice({ type: "error", message: cancelError?.message || t("jobs.cancelError") })
    } finally {
      setCancellingId(null)
    }
  }

  return (
    <div className="mx-auto max-w-[1500px] space-y-4 p-6">
      <Card>
        <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <CardTitle className="flex items-center gap-2 text-lg">
              <Clock3 className="h-5 w-5 text-primary" />
              {t("jobs.title")}
            </CardTitle>
            <CardDescription>{t("jobs.description")}</CardDescription>
          </div>
          <Button type="button" variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
            <RefreshCw className={isFetching ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
            {isFetching ? t("jobs.refreshing") : t("jobs.refresh")}
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {notice && (
            <StatusMessage type={notice.type} onDismiss={() => setNotice(null)}>
              {notice.message}
            </StatusMessage>
          )}
          {isError && (
            <StatusMessage type="error">
              {error?.message || t("jobs.loadError")}
            </StatusMessage>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1.5 text-xs font-medium">
              <span>{t("jobs.statusFilter")}</span>
              <Select value={status} onChange={(event) => setStatus(event.target.value)} aria-label={t("jobs.statusFilter")}>
                <option value="">{t("jobs.allStatuses")}</option>
                {STATUS_OPTIONS.map((value) => <option key={value} value={value}>{statusLabel(value, t)}</option>)}
              </Select>
            </label>
            <label className="grid gap-1.5 text-xs font-medium">
              <span>{t("jobs.typeFilter")}</span>
              <Select value={jobType} onChange={(event) => setJobType(event.target.value)} aria-label={t("jobs.typeFilter")}>
                <option value="">{t("jobs.allTypes")}</option>
                {JOB_TYPE_OPTIONS.map((value) => <option key={value} value={value}>{formatJobType(value, t)}</option>)}
              </Select>
            </label>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          {isPending ? (
            <div className="flex items-center justify-center gap-2 p-10 text-sm text-muted-foreground">
              <RefreshCw className="h-4 w-4 animate-spin" />
              {t("loading")}
            </div>
          ) : jobs.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 p-12 text-center text-sm text-muted-foreground">
              <CircleAlert className="h-8 w-8 opacity-50" />
              <span>{t("jobs.empty")}</span>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-left">
                <caption className="sr-only">{t("jobs.tableCaption")}</caption>
                <thead className="border-b bg-muted/30 text-[11px] uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-3 py-2.5 font-semibold">{t("jobs.id")}</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">{t("jobs.type")}</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">{t("jobs.status")}</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">{t("jobs.progress")}</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">{t("jobs.created")}</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">{t("jobs.completed")}</th>
                    <th scope="col" className="px-3 py-2.5 text-right font-semibold">{t("jobs.actions")}</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((job) => (
                    <JobRow
                      key={job.job_id}
                      job={job}
                      expanded={expandedId === job.job_id}
                      onToggle={() => setExpandedId((current) => current === job.job_id ? null : job.job_id)}
                      onCancel={() => handleCancel(job)}
                      cancelling={cancellingId === job.job_id}
                      language={language}
                      t={t}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
      <ConfirmDialog
        open={Boolean(confirmJob)}
        title={t("jobs.cancel") }
        description={t("jobs.cancelConfirm")}
        onCancel={() => setConfirmJob(null)}
        onConfirm={confirmCancel}
      />
    </div>
  )
}
