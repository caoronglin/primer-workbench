import { useState, useCallback, useRef, useEffect } from "react"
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
import SoftwareStatus from "@/shared/components/feedback/SoftwareStatus"
import AlertDialog from "@/shared/components/feedback/AlertDialog"
import {
  useUploadGenome, useGenome, useGenomes, useUploadGenomeSupportingFiles, useRenameGenome,
  useJob, useReferenceResources, useInstallReferenceResource, useLocalDataCatalog,
} from "@/shared/api/hooks"
import { useCancelJob } from "@/features/jobs/useJobHistory"
import { formatBytes, MAX_GENOME_UPLOAD_SIZE, validateUploadFile } from "@/shared/lib/upload-utils"

function formatNumber(n) {
  if (n == null) return "—"
  return new Intl.NumberFormat().format(n)
}




function Metric({ label, value }) {
  return (
    <div className="rounded-md border bg-background/70 px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-1 whitespace-nowrap font-mono text-sm font-semibold text-foreground">{value}</div>
    </div>
  )
}

function InfoRow({ label, children }) {
  return (
    <div className="min-w-0 rounded-md border bg-muted/20 px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-1 min-w-0 text-xs font-medium text-foreground">{children}</div>
    </div>
  )
}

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

function sequenceIdSummary(seqids, t) {
  if (!Array.isArray(seqids) || seqids.length === 0) return "—"
  const visible = seqids.slice(0, 4).map((seqid) => String(seqid)).join(", ")
  const remaining = seqids.length - Math.min(seqids.length, 4)
  return remaining > 0 ? visible + " " + t("genome.moreSequenceIds", { count: remaining }) : visible
}

export function GenomeOverviewCard({ genomeInfo, t }) {
  const hasAnnotation = Boolean(genomeInfo.has_gff || genomeInfo.has_bed)
  const isBundled = Boolean(genomeInfo.is_demo_resource || genomeInfo.resource_id)
  const indexer = indexerAttribution(genomeInfo, t)
  const uploadType = String(genomeInfo.name || "").toLowerCase().endsWith(".gz")
    ? t("genome.uploadTypeFastaGzip")
    : t("genome.uploadTypeFasta")
  const specificityIndexes = genomeInfo.specificity_indexes || {}
  const specificityIndexItems = [
    { key: "bowtie", label: t("genome.bowtieIndex") },
    { key: "blast", label: t("genome.blastIndex") },
  ]

  return (
    <Card className="overflow-hidden border-primary/20">
      <CardHeader className="border-b bg-primary/5 px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <CardTitle className="flex items-center gap-2 text-base">
              <Dna className="h-4 w-4 shrink-0 text-primary" />
              {t("genome.overviewTitle")}
            </CardTitle>
            <div className="mt-2 truncate font-mono text-sm font-semibold" title={genomeInfo.name}>{genomeInfo.name}</div>
          </div>
          <Badge variant="success" className="shrink-0 gap-1">
            <CheckCircle2 className="h-3 w-3" />
            {t("genome.indexed")}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4 p-5">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-5">
          <Metric label={t("genome.sequences")} value={formatNumber(genomeInfo.sequence_count)} />
          <Metric label={t("genome.totalBases")} value={formatNumber(genomeInfo.total_length) + " bp"} />
          <Metric label={t("genome.gcPercent")} value={genomeInfo.gc_percent == null ? "—" : Number(genomeInfo.gc_percent).toFixed(1) + "%"} />
          <Metric label={t("genome.fileSize")} value={formatBytes(genomeInfo.file_size)} />
          <Metric label={t("genome.featuresCount")} value={formatNumber(genomeInfo.features_count)} />
        </div>

        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
          <InfoRow label={t("genome.uploadType")}>
            <span className="rounded border bg-background px-2 py-1 font-mono text-[11px]">{uploadType}</span>
          </InfoRow>
          <InfoRow label={t("genome.source")}>
            {isBundled ? t("genome.sourceBundled") : t("genome.sourceUpload")}
          </InfoRow>
          <InfoRow label={t("genome.sequenceIds")}>
            <span className="block truncate font-mono text-[11px]" title={Array.isArray(genomeInfo.seqids) ? genomeInfo.seqids.join(", ") : ""}>{sequenceIdSummary(genomeInfo.seqids, t)}</span>
          </InfoRow>
          <InfoRow label={t("genome.annotationSummary")}>
            <div className="flex flex-wrap gap-1.5">
              {genomeInfo.has_gff && <Badge variant="secondary" className="text-[10px]">GFF/GTF</Badge>}
              {genomeInfo.has_bed && <Badge variant="secondary" className="text-[10px]">BED</Badge>}
              {genomeInfo.has_fai && <Badge variant="secondary" className="text-[10px]">FAI</Badge>}
              {!hasAnnotation && !genomeInfo.has_fai && <span className="text-muted-foreground">{t("genome.noAttachedFiles")}</span>}
            </div>
          </InfoRow>
          <InfoRow label={genomeInfo.index_backend ? t("genome.indexSummary") : t("genome.indexStatus")}>
            {genomeInfo.index_backend ? (
              <SoftwareStatus
                compact
                name={indexer.name}
                version={indexer.version}
                status={t("genome.indexed")}
                details={genomeInfo.index_format || undefined}
                available
              />
            ) : t("genome.indexed")}
          </InfoRow>
          <InfoRow label={t("genome.specificityIndexes")}>
            <div className="flex flex-wrap gap-1.5">
              {specificityIndexItems.map(({ key, label }) => {
                const status = specificityIndexes[key]?.status || "not_prepared"
                const statusKey = status === "ready" ? "genome.indexReady" : status === "unavailable" ? "genome.indexUnavailable" : status === "error" ? "genome.indexError" : "genome.indexNotPrepared"
                const variant = status === "ready" ? "success" : status === "error" ? "destructive" : status === "unavailable" ? "warning" : "outline"
                const version = specificityIndexes[key]?.version
                return <Badge key={key} variant={variant} className="gap-1 text-[10px]" title={version || undefined}>{label}: {t(statusKey)}{version ? ` · ${version}` : ""}</Badge>
              })}
            </div>
          </InfoRow>
          <InfoRow label={t("genome.referenceId")}>
            <span className="block truncate font-mono text-[11px]" title={genomeInfo.genome_id}>{genomeInfo.genome_id}</span>
          </InfoRow>
        </div>

        {(genomeInfo.annotation_filename || genomeInfo.fai_filename) && (
          <div className="rounded-md border border-dashed bg-muted/15 px-3 py-2.5 text-[11px]">
            <div className="mb-1 font-semibold text-foreground">{t("genome.attachedFiles")}</div>
            <div className="grid gap-1 text-muted-foreground sm:grid-cols-2">
              {genomeInfo.annotation_filename && <div className="truncate" title={genomeInfo.annotation_filename}>{t("genome.annotationFile")}: <span className="font-mono text-foreground">{genomeInfo.annotation_filename}</span></div>}
              {genomeInfo.fai_filename && <div className="truncate" title={genomeInfo.fai_filename}>{t("genome.faiFile")}: <span className="font-mono text-foreground">{genomeInfo.fai_filename}</span></div>}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export default function GenomeWorkspace() {
  const t = useT()
  const { language } = useI18n()
  const fileInputRef = useRef(null)
  const annotationInputRef = useRef(null)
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
  const [supportFiles, setSupportFiles] = useState({ annotation: null, fai: null })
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
  const [resourceJobId, setResourceJobId] = useState(null)

  const uploadMutation = useUploadGenome()
  const cancelJobMutation = useCancelJob()
  const supportingFilesMutation = useUploadGenomeSupportingFiles()
  const renameMutation = useRenameGenome()
  const { data: genomeInfo, refetch: refetchGenome } = useGenome(genomeId)
  const { data: genomesList } = useGenomes()
  const { data: referenceResources = [] } = useReferenceResources()
  const installResourceMutation = useInstallReferenceResource()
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
      setUploadProgress(null)
      setIndexJobId(null)
      refetchGenome()
      return
    }

    if (indexJob.status === "failed" || indexJob.status === "cancelled" || indexJob.status === "interrupted") {
      setUploadProgress(null)
      setStatus({ type: "error", message: indexJob.error || "Indexing failed" })
      setIndexJobId(null)
      return
    }

    const percent = indexJob.progress?.percent
    setUploadProgress((previous) => {
      if (!previous || previous.phase !== "indexing" || previous.jobId !== indexJobId) return previous
      return percent == null ? previous : { ...previous, percent, message: indexJob.progress?.message || previous.message, stage: indexJob.progress?.stage || "indexing" }
    })
  }, [indexJobId, indexJob, refetchGenome])

  useEffect(() => {
    if (!genomeId || !genomeInfo?.indexed) return
    if (!supportFiles.annotation && !supportFiles.fai) return
    if (supportUploadStartedRef.current) return
    supportUploadStartedRef.current = true
    const controller = new AbortController()
    uploadAbortControllerRef.current = controller
    setUploadProgress({ percent: 0, loaded: 0, total: (supportFiles.annotation?.size || 0) + (supportFiles.fai?.size || 0), phase: "supporting", fileName: [supportFiles.annotation?.name, supportFiles.fai?.name].filter(Boolean).join(" + ") })
    supportingFilesMutation.mutateAsync({
      genomeId,
      annotation: supportFiles.annotation,
      fai: supportFiles.fai,
      signal: controller.signal,
      uploadProgress: (event) => setUploadProgress((previous) => ({ ...previous, ...event, phase: "supporting" })),
    }).then(() => {
      setSupportFiles({ annotation: null, fai: null })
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
      return
    }
    if (["failed", "cancelled", "interrupted"].includes(resourceJob.status)) {
      setStatus({ type: "error", message: resourceJob.error || t("genome.resourceInstallFailed") })
      setResourceJobId(null)
      setUploadProgress(null)
    }
  }, [resourceJobId, resourceJob, t])

  useEffect(() => () => {
    // Prevent an upload that resolves after unmount from mutating page state.
    uploadGenerationRef.current += 1
    uploadAbortControllerRef.current?.abort()
  }, [])


  const handleFile = useCallback(async (file) => {
    if (!file) return
    const validation = validateUploadFile(file, {
      extensions: [".fasta", ".fa", ".fna", ".fnn", ".ffn", ".fas", ".gz"],
      maxBytes: MAX_GENOME_UPLOAD_SIZE,
    })
    if (validation) {
      setStatus({ type: "error", message: validation === "too_large" ? t("upload.fileTooLarge", { size: formatBytes(MAX_GENOME_UPLOAD_SIZE) }) : validation === "empty" ? t("upload.fileEmpty") : t("upload.fileType", { extensions: ".fasta, .fa, .fna, .gz" }) })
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
        uploadProgress: (e) => {
          if (isCurrentOperation()) setUploadProgress((previous) => ({ ...previous, ...e, phase: "uploading", fileName: file.name }))
        },
      })
      if (!isCurrentOperation()) return
      if (uploadAbortControllerRef.current === controller) uploadAbortControllerRef.current = null

      const idxJobId = result.index_job?.job_id
      setUploadProgress(idxJobId ? { percent: 0, phase: "indexing", jobId: idxJobId, fileName: file.name, message: t("genome.indexingStarted") } : null)
      setGenomeId(result.genome_id)
      try {
        window.localStorage.setItem("primer3-current-genome", result.genome_id)
      } catch {
        // Persisting the recent genome is optional when storage is unavailable.
      }
      if (idxJobId) setIndexJobId(idxJobId)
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
    const extensions = kind === "fai" ? [".fai"] : [".gff", ".gff3", ".gtf", ".bed", ".gz"]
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


  const installReference = async (resourceId) => {
    setStatus(null)
    try {
      const result = await installResourceMutation.mutateAsync(resourceId)
      setResourceJobId(result.job_id)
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
        <div className="space-y-4">
          <Card className="border-primary/20 bg-primary/5">
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm"><FolderSearch className="h-4 w-4" />{t("localData.title")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <p className="text-[11px] leading-relaxed text-muted-foreground">{t("localData.hint")}</p>
              <div className="flex gap-2">
                <Input value={localDataDirectory} onChange={(event) => setLocalDataDirectory(event.target.value)} placeholder={t("localData.directoryPlaceholder")} aria-label={t("localData.directory")} />
                <Button type="button" variant="outline" className="shrink-0 gap-1.5 bg-background" onClick={scanLocalData} disabled={localDataMutation.isPending}><FolderSearch className="h-3.5 w-3.5" />{localDataMutation.isPending ? t("localData.scanning") : t("localData.scan")}</Button>
              </div>
              {localDataMutation.data && <div className="space-y-2 text-[11px]">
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

              {referenceResources.length > 0 && !genomeInfo?.indexed && (
                <div className="rounded-md border border-primary/20 bg-primary/5 p-3">
                  <div className="mb-2 text-xs font-semibold">{t("genome.bundledResources")}</div>
                  <div className="space-y-2">
                    {referenceResources.map((resource) => (
                      <div key={resource.id} className="rounded border bg-background/70 p-2">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="truncate text-xs font-medium">{language === "zh" ? resource.name_zh : resource.name}</div>
                            <div className="mt-0.5 text-[10px] leading-relaxed text-muted-foreground">
                              {language === "zh" ? resource.description_zh : resource.description}
                            </div>
                            <div className="mt-1 font-mono text-[10px] text-muted-foreground">FASTA {formatBytes(resource.fasta_size)} · GFF3 {resource.has_annotation ? "included" : "—"}</div>
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 shrink-0 text-xs"
                            disabled={installResourceMutation.isPending || resourceJobId != null}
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
                    <div className="mt-2 space-y-1 text-[10px] text-muted-foreground">
                      <div className="flex items-center gap-1"><Loader2 className="h-3 w-3 animate-spin" />{t("genome.installingResource")}</div>
                      <ProgressBar value={resourceJob?.progress?.percent ?? null} />
                    </div>
                  )}
                </div>
              )}

              {!genomeInfo?.indexed && (
                <div
                  className={cn(
                    "flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center transition-colors",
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
                  <div className="mt-1 text-[11px] text-muted-foreground">{t("genome.uploadFormats")}</div>
                  <div className="mt-1 text-[10px] text-muted-foreground/80">{t("genome.uploadLimitHint")}</div>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".fasta,.fa,.fna,.fnn,.ffn,.fasta.gz,.fa.gz,.fna.gz,.gz"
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
                      <span className="truncate">{uploadProgress?.message || (uploadProgress?.phase === "indexing" ? t("genome.indexing") : uploadProgress?.phase === "supporting" ? t("genome.supportingFiles") : t("genome.uploading"))}</span>
                    </div>
                    {["uploading", "supporting", "indexing"].includes(uploadProgress?.phase) && (
                      <Button type="button" variant="ghost" size="sm" className="-mr-2 -mt-2 h-7 shrink-0 gap-1 px-2 text-[11px] text-destructive" onClick={cancelUpload} disabled={cancelJobMutation.isPending}>
                        <X className="h-3 w-3" />{t("upload.cancel")}
                      </Button>
                    )}
                  </div>
                  {uploadProgress?.fileName && <div className="truncate font-mono text-[10px] text-muted-foreground" title={uploadProgress.fileName}>{uploadProgress.fileName}</div>}
                  <div className="flex items-center gap-2">
                    <ProgressBar value={uploadProgress?.percent ?? null} label={t("upload.progress")} className="flex-1" />
                    {uploadProgress?.percent != null && <span className="w-9 text-right text-[10px] font-medium text-muted-foreground">{Math.round(uploadProgress.percent)}%</span>}
                  </div>
                  {uploadProgress?.loaded != null && uploadProgress?.total > 0 && uploadProgress.phase !== "indexing" && <div className="text-[10px] text-muted-foreground">{formatBytes(uploadProgress.loaded)} / {formatBytes(uploadProgress.total)}</div>}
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
                          autoFocus
                        />
                      ) : (
                        <span className="truncate font-mono">{genomeInfo.name}</span>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {renameOpen ? (
                        <>
                          <Button type="button" variant="outline" size="sm" className="h-7 px-2 text-[11px]" onClick={saveGenomeName} disabled={renameMutation.isPending}>
                            {t("genome.saveName")}
                          </Button>
                          <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-[11px]" onClick={() => setRenameOpen(false)}>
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
                    <div className="mb-2 text-[11px] font-semibold">{t("genome.supportingFiles")}</div>
                    <div className="space-y-2">
                      <button type="button" className="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-[11px] hover:bg-muted/40" onClick={() => annotationInputRef.current?.click()}>
                        <span>{t("genome.annotationFile")}</span>
                        <span className="max-w-[170px] truncate font-mono text-muted-foreground">{supportFiles.annotation?.name || (genomeInfo.annotation_filename || t("genome.chooseFile"))}</span>
                      </button>
                      <input ref={annotationInputRef} type="file" accept=".gff,.gff3,.gtf,.bed,.gff.gz,.gff3.gz,.gtf.gz,.bed.gz" className="hidden" onChange={(event) => onSupportingFileChange("annotation", event)} />
                      <button type="button" className="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-[11px] hover:bg-muted/40" onClick={() => faiInputRef.current?.click()}>
                        <span>{t("genome.faiFile")}</span>
                        <span className="max-w-[170px] truncate font-mono text-muted-foreground">{supportFiles.fai?.name || (genomeInfo.fai_filename || t("genome.chooseFile"))}</span>
                      </button>
                      <input ref={faiInputRef} type="file" accept=".fai" className="hidden" onChange={(event) => onSupportingFileChange("fai", event)} />
                    </div>
                    {(supportFiles.annotation || supportFiles.fai) && (
                      <p className="mt-2 text-[10px] text-muted-foreground">{t("genome.attachAfterIndex")}</p>
                    )}
                  </div>
                </div>
              )}

              {genomesList && genomesList.length > 0 && !genomeInfo && (
                <div className="space-y-1">
                  <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Recent</div>
                  {genomesList.slice(0, 5).map((g) => (
                    <button
                      key={g.genome_id}
                      type="button"
                      onClick={() => {
                        setGenomeId(g.genome_id)
                                                                setIndexJobId(null)
                        try {
                          window.localStorage.setItem("primer3-current-genome", g.genome_id)
                        } catch {
                          // Persisting the recent genome is optional when storage is unavailable.
                        }
                      }}
                      className="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-xs hover:bg-muted/50"
                    >
                      <span className="truncate font-mono">{g.name}</span>
                      <span className="ml-2 shrink-0 text-muted-foreground">
                        {formatNumber(g.sequence_count)} seq
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>


          {status && status.type !== "error" && (
            <StatusMessage type={status.type} onDismiss={() => setStatus(null)}>
              {status.message}
            </StatusMessage>
          )}
          <AlertDialog open={status?.type === "error"} title={t("status.error")} description={status?.message || ""} onClose={() => setStatus(null)} />
        </div>

        {/* Right column */}
        <div className="space-y-4">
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
