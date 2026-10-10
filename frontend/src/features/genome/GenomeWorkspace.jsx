import { useState, useCallback, useRef, useEffect } from "react"
import { useQueryClient } from "@tanstack/react-query"
import {
  Upload, Dna, FileUp, FolderSearch,
  Loader2, CheckCircle2, X, Pencil,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { useT, useI18n } from "@/shared/lib/i18n"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import {
  useUploadGenome, useGenome, useGenomes, useUploadGenomeSupportingFiles, useRenameGenome, useDeleteGenome,
  useJob, useReferenceResources, useInstallReferenceResource, useLocalDataCatalog,
  genomeJobErrorMessage, queryKeys,
} from "@/shared/api/hooks"
import { useCancelJob } from "@/features/jobs/useJobHistory"
import { formatBytes, MAX_GENOME_UPLOAD_SIZE, validateUploadFile } from "@/shared/lib/upload-utils"
import GenomeLibraryPanel from "./GenomeLibraryPanel"

// Accepted bio-file extensions. BGZF (`.bgz` / `.bgzf`) is a block-level gzip
// variant that the backend can seek inside without expanding the whole payload,
// so it is accepted everywhere plain gzip (`.gz`) is accepted. Keep the
// `accept` attributes and the client-side validation on these single sources.
export const GENOME_FASTA_EXTENSIONS = [
  ".fasta", ".fa", ".fna", ".fnn", ".ffn", ".fas",
  ".fasta.gz", ".fa.gz", ".fna.gz", ".gz",
  ".bgz", ".bgzf",
]
export const ANNOTATION_EXTENSIONS = [
  ".gff", ".gff3", ".gtf", ".bed",
  ".gff.gz", ".gff3.gz", ".gtf.gz", ".bed.gz", ".gz",
  ".bgz", ".bgzf",
]
export const GENOME_FASTA_ACCEPT = GENOME_FASTA_EXTENSIONS.join(",")
export const ANNOTATION_ACCEPT = ANNOTATION_EXTENSIONS.join(",")

/** Human-readable upload type for the reference card (gzip / BGZF / plain). */
export function uploadTypeLabel(name, t) {
  const lower = String(name || "").toLowerCase()
  if (lower.endsWith(".bgz") || lower.endsWith(".bgzf")) return t("genome.uploadTypeFastaBgzf")
  if (lower.endsWith(".gz")) return t("genome.uploadTypeFastaGzip")
  return t("genome.uploadTypeFasta")
}

function formatNumber(n) {
  if (n == null) return "—"
  return new Intl.NumberFormat().format(n)
}

/**
 * Human-readable upload stage. ``finalizing`` is intentionally indeterminate:
 * it covers "upload complete, server is validating and storing the payload" and
 * no honest percentage exists for that work. ``indexing`` is driven by the
 * tracked job's real indexer progress. Both stages run in the backend scheduler
 * now, so a stall must not look like a failure and a refresh no longer throws
 * the upload away (the job id is persisted and polling resumes).
 */
function uploadStageLabel(progress, t) {
  if (progress?.message) return progress.message
  if (progress?.phase === "finalizing") return t("genome.finalizing")
  if (progress?.phase === "indexing") return t("genome.indexing")
  if (progress?.phase === "supporting") return t("genome.supportingFiles")
  if (progress?.retrying) {
    return t("upload.chunkRetrying", {
      index: progress.chunkIndex,
      count: progress.chunkCount,
      attempt: progress.attempt,
      attempts: progress.maxAttempts,
    })
  }
  return t("genome.uploading")
}




function Metric({ label, value, detail }) {
  return (
    <div className="min-w-0 rounded-lg border bg-background/80 px-3 py-3 shadow-xs">
      <div className="truncate text-xs font-medium uppercase tracking-wide text-muted-foreground" title={label}>{label}</div>
      <div className="mt-1 truncate font-mono text-sm font-semibold tabular-nums text-foreground" title={value}>{value}</div>
      {detail && <div className="mt-1 truncate text-xs text-muted-foreground" title={detail}>{detail}</div>}
    </div>
  )
}

function AssetTile({ label, value, detail, available, status }) {
  return (
    <div className="min-w-0 rounded-lg border bg-background/70 p-3">
      <div className="flex items-center justify-between gap-2">
        <div className="truncate text-xs font-medium uppercase tracking-wide text-muted-foreground" title={label}>{label}</div>
        <Badge variant={available ? "success" : "outline"} className="shrink-0 px-2 py-0.5 text-xs">{status}</Badge>
      </div>
      <div className="mt-1.5 truncate font-mono text-xs font-medium text-foreground" title={value}>{value || "—"}</div>
      {detail && <div className="mt-1 truncate text-xs text-muted-foreground" title={detail}>{detail}</div>}
    </div>
  )
}

function CapabilityRow({ title, detail, status, available, error = false }) {
  return (
    <div className="flex min-w-0 items-start gap-2.5 rounded-lg border bg-background/65 px-3 py-2.5">
      <span className={cn("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", error ? "bg-destructive" : available ? "bg-success" : "bg-muted-foreground/55")} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-xs font-medium text-foreground" title={title}>{title}</span>
          <Badge variant={error ? "destructive" : available ? "success" : "outline"} className="shrink-0 px-2 py-0.5 text-xs">{status}</Badge>
        </div>
        <div className="mt-0.5 truncate text-xs text-muted-foreground" title={detail}>{detail}</div>
      </div>
    </div>
  )
}

// Keyed separately from the index-progress key: a reference install and an
// index build are different jobs and a stale record from one must never be
// read as the other.
const RESOURCE_INSTALL_STORAGE_KEY = "primer3-genome-resource-install-v1"

const INDEXER_NAMES = {
  samtools: "samtools",
  seqkit: "SeqKit",
  python: "Python",
}

const INDEXER_VERSION_FALLBACKS = {
  samtools: "1.x",
  seqkit: "2.x",
}

function indexerAttribution(genomeInfo, t) {
  const key = String(genomeInfo.index_tool || genomeInfo.index_backend || "python").toLowerCase()
  return {
    name: INDEXER_NAMES[key] || genomeInfo.index_tool || genomeInfo.index_backend || "FASTA indexer",
    version: genomeInfo.index_tool_version || INDEXER_VERSION_FALLBACKS[key] || t("genome.versionUnknown"),
  }
}

function sequenceIdGroups(seqids) {
  const values = Array.isArray(seqids) ? seqids.map((seqid) => String(seqid)) : []
  const chromosomeLike = values.filter((seqid) => /^chr/i.test(seqid))
  return {
    values,
    preview: values.slice(0, 12),
    chromosomeLike,
    otherCount: Math.max(0, values.length - chromosomeLike.length),
  }
}

function specificityIndexState(status, t) {
  if (status === "ready") return { label: t("genome.indexReady"), available: true, error: false }
  if (status === "error") return { label: t("genome.indexError"), available: false, error: true }
  if (status === "unavailable") return { label: t("genome.indexUnavailable"), available: false, error: false }
  return { label: t("genome.indexNotPrepared"), available: false, error: false }
}

export function GenomeOverviewCard({ genomeInfo, t }) {
  const hasAnnotation = Boolean(genomeInfo.has_gff || genomeInfo.has_bed || genomeInfo.has_repeat)
  const isBundled = Boolean(genomeInfo.is_demo_resource || genomeInfo.resource_id)
  const indexer = indexerAttribution(genomeInfo, t)
  const sequenceGroups = sequenceIdGroups(genomeInfo.seqids)
  const uploadType = uploadTypeLabel(genomeInfo.name, t)
  const specificityIndexes = genomeInfo.specificity_indexes || {}
  const annotationFormats = [genomeInfo.has_gff && "GFF/GTF", genomeInfo.has_bed && "BED", genomeInfo.has_repeat && t("genome.repeatAnnotationShort")].filter(Boolean)
  const averageLength = genomeInfo.sequence_count > 0 && genomeInfo.total_length > 0
    ? formatNumber(Math.round(genomeInfo.total_length / genomeInfo.sequence_count)) + " bp"
    : "—"
  const indexerDetail = [indexer.name, indexer.version, genomeInfo.index_format].filter(Boolean).join(" · ")
  const sourceLabel = isBundled ? t("genome.sourceBundled") : t("genome.sourceUpload")
  const annotationDetail = hasAnnotation
    ? [annotationFormats.join(" · "), t("genome.annotationFeatureCount", { count: formatNumber(genomeInfo.features_count) })].filter(Boolean).join(" · ")
    : t("genome.noAttachedFiles")
  const annotationFilenames = genomeInfo.annotation_filenames || {}
  const annotationFeatureCounts = genomeInfo.annotation_feature_counts || {}
  const annotationFormatsByKind = genomeInfo.annotation_formats || {}
  const annotationAssets = [
    { key: "gff", label: "GFF/GTF", filename: annotationFilenames.gff, format: annotationFormatsByKind.gff, count: annotationFeatureCounts.gff },
    { key: "bed", label: "BED", filename: annotationFilenames.bed, format: annotationFormatsByKind.bed, count: annotationFeatureCounts.bed },
    { key: "repeat", label: t("genome.repeatAnnotationShort"), filename: annotationFilenames.repeat, format: annotationFormatsByKind.repeat, count: annotationFeatureCounts.repeat },
  ].filter((asset) => asset.filename)
  if (!annotationAssets.length) {
    annotationAssets.push({
      key: "legacy",
      label: t("genome.annotationFile"),
      filename: genomeInfo.annotation_filename,
      format: annotationFormats.join(" · "),
      count: genomeInfo.features_count,
    })
  }
  const specificityIndexItems = [
    { key: "bowtie", label: t("genome.bowtieIndex") },
    { key: "blast", label: t("genome.blastIndex") },
  ]

  return (
    <Card className="overflow-hidden border-primary/20 bg-background shadow-sm">
      <CardHeader className="border-b bg-primary/5 px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <CardTitle className="flex items-center gap-2 text-base">
              <Dna className="h-4 w-4 shrink-0 text-primary" />
              {t("genome.overviewTitle")}
            </CardTitle>
            <div className="mt-2 truncate font-mono text-sm font-semibold" title={genomeInfo.name}>{genomeInfo.name}</div>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              <span>{sourceLabel}</span>
              <span aria-hidden="true">·</span>
              <span>{uploadType}</span>
              {genomeInfo.index_backend && <><span aria-hidden="true">·</span><span>{indexerDetail}</span></>}
            </div>
          </div>
          <Badge variant="success" className="shrink-0 gap-1">
            <CheckCircle2 className="h-3 w-3" />
            {t("genome.indexed")}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4 p-4 sm:p-5">
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
          <Metric label={t("genome.sequences")} value={formatNumber(genomeInfo.sequence_count)} detail={t("genome.chromosomeLikeCount", { count: sequenceGroups.chromosomeLike.length })} />
          <Metric label={t("genome.totalBases")} value={formatNumber(genomeInfo.total_length) + " bp"} detail={uploadType} />
          <Metric label={t("genome.gcPercent")} value={genomeInfo.gc_percent == null ? "—" : Number(genomeInfo.gc_percent).toFixed(1) + "%"} detail={t("genome.sequenceComposition")} />
          <Metric label={t("genome.fileSize")} value={formatBytes(genomeInfo.file_size)} detail={sourceLabel} />
          <Metric label={t("genome.averageSequenceLength")} value={averageLength} detail={t("genome.perSequence")} />
          <Metric label={t("genome.featuresCount")} value={formatNumber(genomeInfo.features_count)} detail={annotationFormats.join(" · ") || t("genome.noAttachedFiles")} />
        </div>

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.15fr)_minmax(18rem,0.85fr)]">
          <section className="rounded-xl border bg-muted/[0.18] p-3 sm:p-4" aria-labelledby="reference-assets-title">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h3 id="reference-assets-title" className="text-sm font-semibold text-foreground">{t("genome.referenceAssets")}</h3>
              <Badge variant="outline" className="shrink-0 px-1.5 py-0 text-xs">{sourceLabel}</Badge>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <AssetTile label="FASTA" value={genomeInfo.name} detail={[formatBytes(genomeInfo.file_size), uploadType].join(" · ")} available status={t("genome.indexed")} />
              <AssetTile label={t("genome.faiFile")} value={genomeInfo.fai_filename} detail={indexerDetail} available={Boolean(genomeInfo.has_fai)} status={genomeInfo.has_fai ? t("genome.attached") : t("genome.noAttachedFiles")} />
              {annotationAssets.map((asset) => (
                <AssetTile
                  key={asset.key}
                  label={asset.label}
                  value={asset.filename}
                  detail={asset.filename
                    ? [asset.format, t("genome.annotationFeatureCount", { count: formatNumber(asset.count ?? 0) })].filter(Boolean).join(" · ")
                    : t("genome.noAttachedFiles")}
                  available={Boolean(asset.filename)}
                  status={asset.filename ? t("genome.attached") : t("genome.noAttachedFiles")}
                />
              ))}
              <AssetTile label={t("genome.indexEngine")} value={indexer.name} detail={[indexer.version, genomeInfo.index_format, genomeInfo.index_fallback_reason].filter(Boolean).join(" · ")} available={Boolean(genomeInfo.indexed)} status={t("genome.indexed")} />
            </div>
          </section>

          <section className="rounded-xl border bg-muted/[0.18] p-3 sm:p-4" aria-labelledby="analysis-readiness-title">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h3 id="analysis-readiness-title" className="text-sm font-semibold text-foreground">{t("genome.analysisReadiness")}</h3>
              <span className="text-xs text-muted-foreground">{t("genome.currentReference")}</span>
            </div>
            <div className="space-y-2">
              <CapabilityRow title={t("genome.coordinateLookup")} detail={indexerDetail || t("genome.indexed")} status={t("genome.indexReady")} available={Boolean(genomeInfo.indexed)} />
              <CapabilityRow title={t("genome.annotationLayer")} detail={annotationDetail} status={hasAnnotation ? t("genome.attached") : t("genome.noAttachedFiles")} available={hasAnnotation} />
              {specificityIndexItems.map(({ key, label }) => {
                const index = specificityIndexes[key] || {}
                const state = specificityIndexState(index.status || "not_prepared", t)
                return <CapabilityRow key={key} title={label} detail={index.version ? t("genome.indexVersion", { version: index.version }) : t("genome.specificityIndexes")} status={state.label} available={state.available} error={state.error} />
              })}
            </div>
          </section>
        </div>

        <section className="rounded-xl border border-dashed bg-muted/[0.12] p-3 sm:p-4" aria-labelledby="sequence-catalog-title">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 id="sequence-catalog-title" className="text-sm font-semibold text-foreground">{t("genome.sequenceCatalog")}</h3>
              <p className="mt-0.5 text-xs text-muted-foreground">{sequenceGroups.values.length > 0 ? t("genome.sequenceCatalogHint", { visible: sequenceGroups.preview.length, remaining: Math.max(0, sequenceGroups.values.length - sequenceGroups.preview.length) }) : t("genome.noSequenceIds")}</p>
            </div>
            <div className="flex flex-wrap justify-end gap-1.5 text-xs">
              <Badge variant="secondary" className="px-1.5 py-0">{t("genome.chromosomeLikeCount", { count: sequenceGroups.chromosomeLike.length })}</Badge>
              <Badge variant="outline" className="px-1.5 py-0">{t("genome.otherSequenceCount", { count: sequenceGroups.otherCount })}</Badge>
            </div>
          </div>
          {sequenceGroups.preview.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{sequenceGroups.preview.map((seqid) => <span key={seqid} className="max-w-full truncate rounded-md border bg-background px-2 py-1 font-mono text-xs text-foreground" title={seqid}>{seqid}</span>)}</div>}
        </section>

        <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-lg border bg-background/70 px-3 py-2 text-xs">
          <span className="shrink-0 font-medium uppercase tracking-wide text-muted-foreground">{t("genome.referenceId")}</span>
          <span className="min-w-0 flex-1 truncate font-mono text-foreground" title={genomeInfo.genome_id}>{genomeInfo.genome_id}</span>
        </div>
      </CardContent>
    </Card>
  )
}

export default function GenomeWorkspace() {
  const t = useT()
  const { language } = useI18n()
  const fileInputRef = useRef(null)
  const annotationInputRef = useRef(null)
  const repeatAnnotationInputRef = useRef(null)
  const faiInputRef = useRef(null)
  const uploadAbortControllerRef = useRef(null)
  const supportUploadStartedRef = useRef(false)
  const [isDragging, setIsDragging] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(() => {
    try {
      const raw = window.localStorage.getItem("primer3-genome-index-progress-v1")
      return raw ? JSON.parse(raw) : null
    } catch { return null }
  })
  const uploadGenerationRef = useRef(0)
  const [genomeId, setGenomeId] = useState(() => {
    try { return window.localStorage.getItem("primer3-current-genome") || null } catch { return null }
  })
  const [status, setStatus] = useState(null)
  const [supportFiles, setSupportFiles] = useState({ annotation: null, repeatAnnotation: null, fai: null })
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameValue, setRenameValue] = useState("")
  const [localDataDirectory, setLocalDataDirectory] = useState("")


  // Indexing state is persisted so a refresh can resume polling the Host job.
  const [indexJobId, setIndexJobId] = useState(() => {
    try {
      const raw = window.localStorage.getItem("primer3-genome-index-progress-v1")
      return raw ? JSON.parse(raw)?.jobId || null : null
    } catch { return null }
  })
  // A reference install runs on the server and can take minutes. Without a
  // persisted id, a page refresh left the job running with nothing tracking
  // it: no progress, no result, and an install button that looked free again.
  // The `terminal` flag is what stops the opposite mistake — a job that already
  // finished before the refresh would otherwise re-select its genome on the
  // next load and take the selection back from whatever the user moved on to.
  // Called once the job has delivered its outcome, so the next page load does
  // not re-claim a finished install.
  const markResourceInstallFinished = useCallback(() => {
    try { window.localStorage.removeItem(RESOURCE_INSTALL_STORAGE_KEY) } catch {
      // Local storage is optional; the install itself is server-authoritative.
    }
  }, [])

  const [resourceJobId, setResourceJobId] = useState(() => {
    try {
      const raw = window.localStorage.getItem(RESOURCE_INSTALL_STORAGE_KEY)
      if (!raw) return null
      const parsed = JSON.parse(raw)
      if (typeof parsed?.jobId !== "string" || !parsed.jobId) return null
      if (parsed.terminal === true) {
        // The job was already finished when the page was last closed. Its
        // result was delivered then; re-delivering it now would override a
        // selection the user has since changed.
        window.localStorage.removeItem(RESOURCE_INSTALL_STORAGE_KEY)
        return null
      }
      return parsed.jobId
    } catch { return null }
  })

  const uploadMutation = useUploadGenome()
  const cancelJobMutation = useCancelJob()
  const supportingFilesMutation = useUploadGenomeSupportingFiles()
  const renameMutation = useRenameGenome()
  const queryClient = useQueryClient()
  const { data: genomeInfo, refetch: refetchGenome } = useGenome(genomeId)
  const { data: genomesList = [], isPending: libraryPending, error: libraryError, refetch: refetchLibrary } = useGenomes()
  const { data: referenceResources = [] } = useReferenceResources()
  const installResourceMutation = useInstallReferenceResource()
  const deleteGenome = useDeleteGenome()
  const localDataMutation = useLocalDataCatalog()

  // Job queries are refetched by TanStack Query and receive an AbortSignal so
  // changing the job id or unmounting this page cancels stale requests.
  const { data: indexJob } = useJob(indexJobId)
  const { data: resourceJob } = useJob(resourceJobId)

  useEffect(() => {
    try {
      if (indexJobId) window.localStorage.setItem("primer3-genome-index-progress-v1", JSON.stringify({ jobId: indexJobId, progress: uploadProgress }))
      else window.localStorage.removeItem("primer3-genome-index-progress-v1")
    } catch {
      // Local storage is optional; indexing itself remains Host-authoritative.
    }
  }, [indexJobId, uploadProgress])

  useEffect(() => {
    if (!indexJobId || !indexJob) return

    if (indexJob.status === "completed" || indexJob.status === "succeeded") {
      // The tracked job now owns finalize *and* indexing, so this result is the
      // only place the published genome id appears: the 202 upload response
      // cannot carry one (the genome does not exist yet when it is sent).
      const finalizedGenomeId = indexJob.result?.genome_id
      if (finalizedGenomeId) {
        setGenomeId(finalizedGenomeId)
        try {
          window.localStorage.setItem("primer3-current-genome", finalizedGenomeId)
        } catch {
          // Persisting the recent genome is optional when storage is unavailable.
        }
      }
      setUploadProgress(null)
      setIndexJobId(null)
      setStatus({ type: "success", message: t("genome.indexedReady") })
      // The upload mutation resolved at 202, before this genome was published.
      queryClient.invalidateQueries({ queryKey: queryKeys.genomes() })
      refetchGenome()
      return
    }

    if (indexJob.status === "failed" || indexJob.status === "cancelled" || indexJob.status === "interrupted") {
      setUploadProgress(null)
      setIndexJobId(null)
      // A failed finalize keeps the staged chunks on the server, so the upload is
      // retryable and must NOT be deleted here. Only an explicit user cancel
      // releases them (see uploadGenomeInChunks).
      setStatus({ type: "error", message: genomeJobErrorMessage(indexJob.error, t) })
      return
    }

    const stage = indexJob.progress?.stage === "indexing" ? "indexing" : "finalizing"
    const percent = indexJob.progress?.percent
    setUploadProgress((previous) => {
      if (!previous || previous.jobId !== indexJobId) return previous
      // Only the tracked stages may be overwritten; an upload that is still
      // transferring chunks keeps its own phase.
      if (previous.phase !== "indexing" && previous.phase !== "finalizing") return previous
      // The job reports coarse stage estimates (10/60/100) and the true indexer
      // percentage inside the indexing stage; show those as they are rather than
      // inventing a smoother curve. Bail out when nothing changed so a poll that
      // returns the same snapshot cannot churn the progress panel.
      const nextPercent = stage === "indexing" ? (percent ?? previous.percent) : 0
      if (previous.phase === stage && previous.percent === nextPercent) return previous
      return { ...previous, phase: stage, percent: nextPercent, stage }
    })
  }, [indexJobId, indexJob, queryClient, refetchGenome, t])

  useEffect(() => {
    if (!genomeId || !genomeInfo?.indexed) return
    if (!supportFiles.annotation && !supportFiles.repeatAnnotation && !supportFiles.fai) return
    if (supportUploadStartedRef.current) return
    supportUploadStartedRef.current = true
    const controller = new AbortController()
    uploadAbortControllerRef.current = controller
    setUploadProgress({ percent: 0, loaded: 0, total: (supportFiles.annotation?.size || 0) + (supportFiles.repeatAnnotation?.size || 0) + (supportFiles.fai?.size || 0), phase: "supporting", fileName: [supportFiles.annotation?.name, supportFiles.repeatAnnotation?.name, supportFiles.fai?.name].filter(Boolean).join(" + ") })
    supportingFilesMutation.mutateAsync({
      genomeId,
      annotation: supportFiles.annotation,
      repeatAnnotation: supportFiles.repeatAnnotation,
      fai: supportFiles.fai,
      signal: controller.signal,
      uploadProgress: (event) => setUploadProgress((previous) => ({ ...previous, ...event, phase: "supporting" })),
    }).then(() => {
      setSupportFiles({ annotation: null, repeatAnnotation: null, fai: null })
      setUploadProgress(null)
      setStatus({ type: "success", message: t("genome.supportingUploaded") })
      refetchGenome()
    }).catch((err) => {
      supportUploadStartedRef.current = false
      setUploadProgress(null)
      if (err?.name === "AbortError") return
      setStatus({ type: "error", message: err.message || String(err) })
    }).finally(() => {
      if (uploadAbortControllerRef.current === controller) uploadAbortControllerRef.current = null
    })
  }, [genomeId, genomeInfo?.indexed, supportFiles, supportingFilesMutation, refetchGenome, t])

  useEffect(() => {
    if (!resourceJobId || !resourceJob) return
    if (resourceJob.status === "completed" || resourceJob.status === "succeeded") {
      const installedGenomeId = resourceJob.result?.genome_id || resourceJob.result?.genome?.genome_id
      if (installedGenomeId) {
        setGenomeId(installedGenomeId)
        try { window.localStorage.setItem("primer3-current-genome", installedGenomeId) } catch { /* optional */ }
      }
      setResourceJobId(null)
      setUploadProgress(null)
      setStatus(null)
      markResourceInstallFinished()
      return
    }
    if (["failed", "cancelled", "interrupted"].includes(resourceJob.status)) {
      // `job.error` is the API error object `{code, message, details, request_id}`;
      // putting the object itself in `message` renders an object as a React
      // child, which throws instead of showing the failure.
      setStatus({ type: "error", message: resourceJob.error?.message || t("genome.resourceInstallFailed") })
      setResourceJobId(null)
      setUploadProgress(null)
      markResourceInstallFinished()
    }
  }, [resourceJobId, resourceJob, t, markResourceInstallFinished])

  useEffect(() => () => {
    // Prevent an upload that resolves after unmount from mutating page state.
    uploadGenerationRef.current += 1
    uploadAbortControllerRef.current?.abort()
  }, [])


  const handleFile = useCallback(async (file) => {
    if (!file) return
    const validation = validateUploadFile(file, {
      extensions: GENOME_FASTA_EXTENSIONS,
      maxBytes: MAX_GENOME_UPLOAD_SIZE,
    })
    if (validation) {
      setStatus({ type: "error", message: validation === "too_large" ? t("upload.fileTooLarge", { size: formatBytes(MAX_GENOME_UPLOAD_SIZE) }) : validation === "empty" ? t("upload.fileEmpty") : t("upload.fileType", { extensions: GENOME_FASTA_EXTENSIONS.join(", ") }) })
      return
    }

    const operationId = uploadGenerationRef.current + 1
    uploadGenerationRef.current = operationId
    uploadAbortControllerRef.current?.abort()
    const controller = new AbortController()
    uploadAbortControllerRef.current = controller
    const isCurrentOperation = () => uploadGenerationRef.current === operationId

    setStatus(null)
    if (indexJobId) cancelJobMutation.mutate(indexJobId)
    setIndexJobId(null)
    setUploadProgress({ percent: 0, loaded: 0, total: file.size, phase: "uploading", fileName: file.name })
    try {
      const result = await uploadMutation.mutateAsync({
        signal: controller.signal,
        file,
        messages: {
          // The chunk uploader runs outside React, so it receives the formatter
          // instead of importing the translation hook.
          chunkFailed: (index, count, detail) => t("upload.chunkFailed", { index, count, message: detail }),
        },
        uploadProgress: (e) => {
          if (isCurrentOperation()) setUploadProgress((previous) => ({ ...previous, ...e, phase: e.phase || "uploading", fileName: file.name }))
        },
      })
      if (!isCurrentOperation()) return
      if (uploadAbortControllerRef.current === controller) uploadAbortControllerRef.current = null

      // Normalised upload contract (see ``normalizeGenomeUploadResult``):
      //   * 202 -> ``job_id`` set, ``genome_id`` unknown until that job completes;
      //   * already-finalized 200 / small-file 200 -> ``genome_id`` set now.
      const finalizeJobId = result?.job_id || null
      if (result?.genome_id) {
        setGenomeId(result.genome_id)
        try {
          window.localStorage.setItem("primer3-current-genome", result.genome_id)
        } catch {
          // Persisting the recent genome is optional when storage is unavailable.
        }
      }
      if (finalizeJobId) {
        setUploadProgress({
          percent: 0,
          phase: "finalizing",
          stage: "finalizing",
          jobId: finalizeJobId,
          fileName: file.name,
        })
        setIndexJobId(finalizeJobId)
      } else {
        setUploadProgress(null)
        if (result?.phase === "finalized") setStatus({ type: "success", message: t("genome.indexedReady") })
      }
    } catch (err) {
      if (!isCurrentOperation()) return
      if (uploadAbortControllerRef.current === controller) uploadAbortControllerRef.current = null
      setUploadProgress(null)
      if (err?.name === "AbortError") {
        setStatus({ type: "info", message: t("upload.cancelled") })
        return
      }
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }, [cancelJobMutation, indexJobId, t, uploadMutation])

  const cancelUpload = useCallback(() => {
    const activeJobId = indexJobId || uploadProgress?.jobId
    uploadGenerationRef.current += 1
    uploadAbortControllerRef.current?.abort()
    uploadAbortControllerRef.current = null
    if (activeJobId) cancelJobMutation.mutate(activeJobId)
    setIndexJobId(null)
    setUploadProgress(null)
    setStatus({ type: "info", message: t("upload.cancelled") })
  }, [cancelJobMutation, indexJobId, t, uploadProgress?.jobId])

  const onDrop = useCallback((e) => {
    e.preventDefault()
    setIsDragging(false)
    const file = e.dataTransfer.files?.[0]
    if (file) handleFile(file)
  }, [handleFile])

  const onFileInputChange = (e) => {
    const file = e.target.files?.[0]
    if (file) handleFile(file)
    e.target.value = ""
  }

  const scanLocalData = async () => {
    try {
      await localDataMutation.mutateAsync(localDataDirectory.trim() || null)
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  const onSupportingFileChange = (kind, event) => {
    const file = event.target.files?.[0] || null
    if (!file) {
      event.target.value = ""
      return
    }
    const extensions = kind === "fai" ? [".fai"] : ANNOTATION_EXTENSIONS
    const validation = validateUploadFile(file, { extensions, maxBytes: MAX_GENOME_UPLOAD_SIZE })
    if (validation) {
      setStatus({ type: "error", message: validation === "too_large" ? t("upload.fileTooLarge", { size: formatBytes(MAX_GENOME_UPLOAD_SIZE) }) : validation === "empty" ? t("upload.fileEmpty") : t("upload.fileType", { extensions: extensions.join(", ") }) })
    } else if (file) {
      uploadAbortControllerRef.current?.abort()
      supportUploadStartedRef.current = false
      setSupportFiles((previous) => ({ ...previous, [kind]: file }))
      setStatus({ type: "info", message: t("upload.fileReady", { name: file.name, size: formatBytes(file.size) }) })
    }
    event.target.value = ""
  }

  const saveGenomeName = async () => {
    if (!genomeId || !renameValue.trim()) return
    try {
      await renameMutation.mutateAsync({ genomeId, name: renameValue.trim() })
      setRenameOpen(false)
      setStatus({ type: "success", message: t("genome.saveName") })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  useEffect(() => {
    setRenameValue(genomeInfo?.name || "")
  }, [genomeInfo?.genome_id, genomeInfo?.name])

  // Persist the canonical ID returned for an older display-name reference so
  // all later workspace actions use the content-addressed genome identifier.
  useEffect(() => {
    const canonicalGenomeId = genomeInfo?.genome_id
    if (!canonicalGenomeId || canonicalGenomeId === genomeId) return
    setGenomeId(canonicalGenomeId)
    try { window.localStorage.setItem("primer3-current-genome", canonicalGenomeId) } catch { /* optional browser storage */ }
  }, [genomeId, genomeInfo?.genome_id])


  const installReference = async (resourceId) => {
    setStatus(null)
    try {
      const result = await installResourceMutation.mutateAsync(resourceId)
      setResourceJobId(result.job_id)
      try { window.localStorage.setItem(RESOURCE_INSTALL_STORAGE_KEY, JSON.stringify({ jobId: result.job_id })) } catch { /* optional storage */ }
      setUploadProgress({ percent: 0, phase: "resource", jobId: result.job_id })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }


  return (
    <div className="p-6">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="flex items-center gap-2 text-xl font-semibold">
          <Dna className="h-5 w-5 text-primary" />
          {t("genome.title")}
        </h1>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,440px)_1fr]">
        {/* Left column */}
        <div className="min-w-0 space-y-4">
          <GenomeLibraryPanel genomes={genomesList} selectedGenomeId={genomeId}
            isPending={libraryPending} error={libraryError} onRetry={refetchLibrary}
            busy={Boolean(uploadMutation.isPending || supportingFilesMutation.isPending || indexJobId || resourceJobId)}
            onSelect={(id) => {
              if (id === genomeId) return
              setGenomeId(id)
              setRenameOpen(false)
              setSupportFiles({ annotation: null, repeatAnnotation: null, fai: null })
              for (const ref of [annotationInputRef, repeatAnnotationInputRef, faiInputRef]) {
                if (ref.current) ref.current.value = ""
              }
              setStatus(null)
              try { window.localStorage.setItem("primer3-current-genome", id) } catch { /* Persistence is optional. */ }
            }}
            onDeleteGenome={deleteGenome.mutate}
            onDeleted={(id) => {
              // Clear any local view of the removed genome so the workspace
              // cannot keep showing annotations for something that is gone.
              if (genomeId === id) {
                setGenomeId("")
                setSupportFiles({ annotation: null, repeatAnnotation: null, fai: null })
                setStatus(null)
                try { window.localStorage.removeItem("primer3-current-genome") } catch { /* Persistence is optional. */ }
              }
              refetchLibrary()
            }} />
          <Card className="border-primary/20 bg-primary/5">
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm"><FolderSearch className="h-4 w-4" />{t("localData.title")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <p className="text-xs leading-relaxed text-muted-foreground">{t("localData.hint")}</p>
              <div className="flex gap-2">
                <Input value={localDataDirectory} onChange={(event) => setLocalDataDirectory(event.target.value)} placeholder={t("localData.directoryPlaceholder")} aria-label={t("localData.directory")} />
                <Button type="button" variant="outline" className="shrink-0 gap-1.5 bg-background" onClick={scanLocalData} disabled={localDataMutation.isPending}><FolderSearch className="h-3.5 w-3.5" />{localDataMutation.isPending ? t("localData.scanning") : t("localData.scan")}</Button>
              </div>
              {localDataMutation.data && <div className="space-y-2 text-xs">
                <div className="truncate text-muted-foreground" title={localDataMutation.data.root}>{t("localData.root")}: {localDataMutation.data.root}</div>
                <div className="flex flex-wrap gap-1.5">{Object.entries(localDataMutation.data.counts || {}).map(([kind, count]) => <span key={kind} className="rounded border bg-background px-1.5 py-0.5">{t("localData.kind." + kind)} {count}</span>)}</div>
                {localDataMutation.data.files?.length > 0 ? <div className="max-h-28 space-y-1 overflow-y-auto rounded border bg-background/60 p-2">{localDataMutation.data.files.slice(0, 12).map((file) => <div key={file.relative_path} className="flex items-center justify-between gap-2"><span className="truncate" title={file.relative_path}>{file.relative_path}</span><span className="shrink-0 text-muted-foreground">{t("localData.kind." + file.kind)}</span></div>)}</div> : <div className="rounded border border-dashed p-2 text-muted-foreground">{t("localData.empty")}</div>}
              </div>}
            </CardContent>
          </Card>

          {/* Upload panel */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <FileUp className="h-4 w-4" />
                {t("genome.uploadFasta")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-xs text-muted-foreground">{t("genome.uploadHint")}</p>

              {referenceResources.length > 0 && (
                <div className="rounded-md border border-primary/20 bg-primary/5 p-3">
                  <div className="mb-2 text-xs font-semibold">{t("genome.bundledResources")}</div>
                  <div className="space-y-2">
                    {referenceResources.map((resource) => (
                      <div key={resource.id} className="rounded border bg-background/70 p-2">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="truncate text-xs font-medium">{language === "zh" ? resource.name_zh : resource.name}</div>
                            <div className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                              {language === "zh" ? resource.description_zh : resource.description}
                            </div>
                            <div className="mt-1 font-mono text-xs text-muted-foreground">FASTA {formatBytes(resource.fasta_size)} · GFF3 {resource.has_annotation ? "included" : "—"}</div>
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 shrink-0 text-xs"
                            disabled={installResourceMutation.isPending || resourceJobId != null || uploadMutation.isPending || supportingFilesMutation.isPending || indexJobId != null}
                            onClick={() => installReference(resource.id)}
                          >
                            {installResourceMutation.isPending && installResourceMutation.variables === resource.id
                              ? <Loader2 className="h-3 w-3 animate-spin" />
                              : t("genome.installResource")}
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                  {resourceJobId && (
                    <div className="mt-2 space-y-1 text-xs text-muted-foreground">
                      <div className="flex items-center gap-1"><Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />{t("genome.installingResource")}</div>
                      <ProgressBar value={resourceJob?.progress?.percent ?? null} />
                    </div>
                  )}
                </div>
              )}

              {!genomeInfo?.indexed && (
                <div
                  className={cn(
                    "flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center transition-colors " +
                      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
                    isDragging ? "border-primary bg-primary/5" : "border-border hover:border-primary/50 hover:bg-muted/30",
                  )}
                  role="button"
                  tabIndex={0}
                  aria-label={t("genome.dragDrop")}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInputRef.current?.click() } }}
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={onDrop}
                >
                  <Upload className="mb-2 h-8 w-8 text-muted-foreground" />
                  <div className="text-sm">{t("genome.dragDrop")}</div>
                  <div className="mt-1 text-xs text-muted-foreground">{t("genome.uploadFormats")}</div>
                  <div className="mt-1 text-xs text-muted-foreground/80">{t("genome.uploadLimitHint")}</div>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept={GENOME_FASTA_ACCEPT}
                    className="hidden"
                    onChange={onFileInputChange}
                  />
                </div>
              )}

              {(uploadMutation.isPending || uploadProgress) ? (
                <div className="space-y-2 rounded-md border border-primary/20 bg-primary/5 p-3" role="status" aria-live="polite">
                  <div className="flex items-start justify-between gap-2 text-xs">
                    <div className="flex min-w-0 items-center gap-2 text-muted-foreground">
                      <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
                      <span className="truncate">{uploadStageLabel(uploadProgress, t)}</span>
                    </div>
                    {["uploading", "supporting", "finalizing", "indexing"].includes(uploadProgress?.phase) && (
                      <Button type="button" variant="ghost" size="sm" className="-mr-2 -mt-2 h-7 shrink-0 gap-1 px-2 text-xs text-destructive" onClick={cancelUpload} disabled={cancelJobMutation.isPending}>
                        <X className="h-3 w-3" />{t("upload.cancel")}
                      </Button>
                    )}
                  </div>
                  {uploadProgress?.fileName && <div className="truncate font-mono text-xs text-muted-foreground" title={uploadProgress.fileName}>{uploadProgress.fileName}</div>}
                  <div className="flex items-center gap-2">
                    <ProgressBar value={uploadProgress?.phase === "finalizing" ? null : (uploadProgress?.percent ?? null)} label={t("upload.progress")} className="flex-1" />
                    {uploadProgress?.percent != null && uploadProgress?.phase !== "finalizing" && <span className="w-9 text-right text-xs font-medium text-muted-foreground">{Math.round(uploadProgress.percent)}%</span>}
                  </div>
                  {uploadProgress?.loaded != null && uploadProgress?.total > 0 && !["indexing", "finalizing"].includes(uploadProgress.phase) && <div className="text-xs text-muted-foreground">{formatBytes(uploadProgress.loaded)} / {formatBytes(uploadProgress.total)}</div>}
                  {uploadProgress?.jobId && ["finalizing", "indexing"].includes(uploadProgress.phase) && (
                    <div className="text-xs text-muted-foreground">{t("genome.jobBackgroundHint")}</div>
                  )}
                </div>
              ) : null}

              {genomeInfo && (
                <div className="rounded-md border bg-muted/20 p-3">
                  <div className="mb-2 flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-1.5 text-xs">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-success" />
                      {renameOpen ? (
                        <Input
                          value={renameValue}
                          onChange={(event) => setRenameValue(event.target.value)}
                          onKeyDown={(event) => { if (event.key === "Enter") saveGenomeName(); if (event.key === "Escape") setRenameOpen(false) }}
                          className="h-7 min-w-0 font-mono text-xs"
                          // Autofocus is intentional: the input only mounts after
                          // the user opens the rename action.
                          // eslint-disable-next-line jsx-a11y/no-autofocus
                          autoFocus
                        />
                      ) : (
                        <span className="truncate font-mono">{genomeInfo.name}</span>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {renameOpen ? (
                        <>
                          <Button type="button" variant="outline" size="sm" className="h-7 px-2 text-xs" onClick={saveGenomeName} disabled={renameMutation.isPending}>
                            {t("genome.saveName")}
                          </Button>
                          <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => setRenameOpen(false)}>
                            {t("genome.cancelRename")}
                          </Button>
                        </>
                      ) : (
                        <Button type="button" variant="ghost" size="sm" className="h-7 w-7 p-0" title={t("genome.rename")} onClick={() => { setRenameValue(genomeInfo.name); setRenameOpen(true) }}>
                          <Pencil className="h-3 w-3" />
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 w-7 p-0"
                        onClick={() => {
                          setGenomeId(null); ; ; setIndexJobId(null)
                          try {
                            window.localStorage.removeItem("primer3-current-genome")
                          } catch {
                            // Storage cleanup is best-effort in restricted browser contexts.
                          }
                        }}
                      >
                        <X className="h-3 w-3" />
                      </Button>
                    </div>
                  </div>

                  <div className="mt-3 border-t pt-3">
                    <div className="mb-2 text-xs font-semibold">{t("genome.supportingFiles")}</div>
                    <div className="space-y-2">
                      <button type="button" className="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-xs hover:bg-muted/40" onClick={() => annotationInputRef.current?.click()}>
                        <span>{t("genome.annotationFile")}</span>
                        <span className="max-w-[170px] truncate font-mono text-muted-foreground">{supportFiles.annotation?.name || (genomeInfo.annotation_filename || t("genome.chooseFile"))}</span>
                      </button>
                      <input ref={annotationInputRef} type="file" accept={ANNOTATION_ACCEPT} className="hidden" onChange={(event) => onSupportingFileChange("annotation", event)} />
                      <button type="button" className="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-xs hover:bg-muted/40" onClick={() => repeatAnnotationInputRef.current?.click()}>
                        <span>{t("genome.repeatAnnotationFile")}</span>
                        <span className="max-w-[170px] truncate font-mono text-muted-foreground">{supportFiles.repeatAnnotation?.name || (genomeInfo.annotation_filenames?.repeat || t("genome.optionalFile"))}</span>
                      </button>
                      <input ref={repeatAnnotationInputRef} type="file" accept={ANNOTATION_ACCEPT} className="hidden" onChange={(event) => onSupportingFileChange("repeatAnnotation", event)} />
                      <button type="button" className="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-xs hover:bg-muted/40" onClick={() => faiInputRef.current?.click()}>
                        <span>{t("genome.faiFile")}</span>
                        <span className="max-w-[170px] truncate font-mono text-muted-foreground">{supportFiles.fai?.name || (genomeInfo.fai_filename || t("genome.chooseFile"))}</span>
                      </button>
                      <input ref={faiInputRef} type="file" accept=".fai" className="hidden" onChange={(event) => onSupportingFileChange("fai", event)} />
                    </div>
                    {(supportFiles.annotation || supportFiles.repeatAnnotation || supportFiles.fai) && (
                      <p className="mt-2 text-xs text-muted-foreground">{t("genome.attachAfterIndex")}</p>
                    )}
                  </div>
                </div>
              )}


            </CardContent>
          </Card>


          {status && (
            <StatusMessage type={status.type} onDismiss={() => setStatus(null)}>
              {status.message}
            </StatusMessage>
          )}
        </div>

        {/* Right column */}
        <div className="min-w-0 space-y-4">
          {genomeInfo?.indexed ? (
            <GenomeOverviewCard genomeInfo={genomeInfo} t={t} />
          ) : genomeId ? (
            <Card>
              <CardContent className="flex min-h-56 items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
                {uploadProgress?.message || t("genome.loading")}
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardContent className="flex min-h-56 flex-col items-center justify-center py-16 text-center text-sm text-muted-foreground">
                <Dna className="mb-3 h-12 w-12 text-muted-foreground/30" />
                {t("genome.noGenome")}
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
