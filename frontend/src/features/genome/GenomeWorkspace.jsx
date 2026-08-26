import { useState, useCallback, useRef, useEffect } from "react"
import {
  Upload, Dna, FileUp, FolderSearch, ChevronLeft, ChevronRight,
  Loader2, CheckCircle2, X, Copy, Check, Target, Info, Pencil,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { useT, useI18n } from "@/shared/lib/i18n"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import AlertDialog from "@/shared/components/feedback/AlertDialog"
import FormField from "@/shared/components/forms/FormField"
import {
  useUploadGenome, useGenome, useGenomes, useUploadGenomeSupportingFiles, useRenameGenome,
  useGenomeFeatures, useDesignPromoter, useJob, useReferenceResources, useInstallReferenceResource, useLocalDataCatalog,
} from "@/shared/api/hooks"

function formatBytes(n) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

function formatNumber(n) {
  if (n == null) return "—"
  return new Intl.NumberFormat().format(n)
}

function strandBadge(strand) {
  if (strand === "+") {
    return <Badge variant="outline" className="font-mono text-[10px] px-1 py-0 h-5">+</Badge>
  }
  if (strand === "-") {
    return <Badge variant="secondary" className="font-mono text-[10px] px-1 py-0 h-5">-</Badge>
  }
  return <Badge variant="outline" className="text-[10px] h-5">{strand}</Badge>
}

function PrimerPairCard({ pair, index, t }) {
  const [copied, setCopied] = useState(null)
  const copySeq = (label, seq) => {
    try {
      navigator.clipboard.writeText(seq)
      setCopied(label)
      setTimeout(() => setCopied(null), 1500)
    } catch {
      // Clipboard access can be unavailable in restricted browser contexts.
    }
  }
  const qualityColors = {
    excellent: "bg-emerald-100 text-emerald-800 border-emerald-200",
    good: "bg-sky-100 text-sky-800 border-sky-200",
    acceptable: "bg-amber-100 text-amber-800 border-amber-200",
    poor: "bg-red-100 text-red-800 border-red-200",
  }
  return (
    <div className="rounded-lg border bg-card p-3">
      <div className="mb-2 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold">#{index + 1}</span>
          {pair.quality && (
            <span className={cn("rounded border px-1.5 py-0.5 text-[10px] font-medium capitalize",
              qualityColors[pair.quality] || qualityColors.poor)}>
              {pair.quality}
            </span>
          )}
          <span className="text-xs text-muted-foreground">{pair.product_size} bp</span>
        </div>
        <span className="font-mono text-[10px] text-muted-foreground">
          pen {pair.pair_penalty != null ? Number(pair.pair_penalty).toFixed(2) : "—"}
        </span>
      </div>
      <div className="space-y-2">
        {[
          { label: t("pair.leftPrimer"), seq: pair.left_seq, tm: pair.left_tm, gc: pair.left_gc, key: "L" },
          { label: t("pair.rightPrimer"), seq: pair.right_seq, tm: pair.right_tm, gc: pair.right_gc, key: "R" },
        ].map((p) => (
          <div key={p.key} className="rounded border bg-muted/20 p-2">
            <div className="mb-1 flex items-center justify-between text-[11px] text-muted-foreground">
              <span>{p.label}</span>
              <span className="flex items-center gap-2 font-mono">
                {p.tm != null && <span>Tm {Number(p.tm).toFixed(1)}°C</span>}
                {p.gc != null && <span>GC {Number(p.gc).toFixed(0)}%</span>}
                <button
                  type="button"
                  onClick={() => copySeq(p.key, p.seq)}
                  className="ml-1 inline-flex h-5 w-5 items-center justify-center rounded hover:bg-muted"
                  title={t("copy")}
                >
                  {copied === p.key ? <Check className="h-3 w-3 text-success" /> : <Copy className="h-3 w-3" />}
                </button>
              </span>
            </div>
            <div className="break-all font-mono text-xs">{p.seq}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

function Metric({ label, value }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="text-sm font-semibold">{value}</div>
    </div>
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

  // Features state
  const [page, setPage] = useState(1)
  const [pageSize] = useState(20)
  const [minLength, setMinLength] = useState(0)
  const [strandFilter, setStrandFilter] = useState("")
  const [selectedFeature, setSelectedFeature] = useState(null)

  // Promoter config
  const [promoterUpstream, setPromoterUpstream] = useState(2000)
  const [promoterDownstream, setPromoterDownstream] = useState(200)
  const [promoterJobId, setPromoterJobId] = useState(null)
  const [promoterResult, setPromoterResult] = useState(null)

  // Indexing state is persisted so a refresh can resume polling the Host job.
  const [indexJobId, setIndexJobId] = useState(() => {
    try {
      const raw = window.localStorage.getItem("primer3-genome-index-progress-v1")
      return raw ? JSON.parse(raw)?.jobId || null : null
    } catch { return null }
  })
  const [resourceJobId, setResourceJobId] = useState(null)

  const uploadMutation = useUploadGenome()
  const supportingFilesMutation = useUploadGenomeSupportingFiles()
  const renameMutation = useRenameGenome()
  const { data: genomeInfo, refetch: refetchGenome } = useGenome(genomeId)
  const { data: genomesList } = useGenomes()
  const { data: referenceResources = [] } = useReferenceResources()
  const installResourceMutation = useInstallReferenceResource()
  const localDataMutation = useLocalDataCatalog()
  const promoterMutation = useDesignPromoter()

  const featuresQuery = useGenomeFeatures(genomeId, {
    page, pageSize, featureType: "gff", minLength, strand: strandFilter || undefined,
  })

  // Job queries are refetched by TanStack Query and receive an AbortSignal so
  // changing the job id or unmounting this page cancels stale requests.
  const { data: indexJob } = useJob(indexJobId)
  const { data: resourceJob } = useJob(resourceJobId)
  const { data: promoterJob } = useJob(promoterJobId)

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
    setUploadProgress({ percent: 0, phase: "supporting" })
    supportingFilesMutation.mutateAsync({
      genomeId,
      annotation: supportFiles.annotation,
      fai: supportFiles.fai,
      uploadProgress: (event) => setUploadProgress({ percent: event.percent, phase: "supporting" }),
    }).then(() => {
      setSupportFiles({ annotation: null, fai: null })
      setUploadProgress(null)
      setStatus({ type: "success", message: t("genome.supportingUploaded") })
      refetchGenome()
    }).catch((err) => {
      supportUploadStartedRef.current = false
      setUploadProgress(null)
      setStatus({ type: "error", message: err.message || String(err) })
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

  useEffect(() => {
    if (promoterJob?.status === "completed") {
      setPromoterResult(promoterJob.result)
      setPromoterJobId(null)
    } else if (promoterJob?.status === "failed") {
      setStatus({ type: "error", message: promoterJob.error || "Promoter design failed" })
      setPromoterJobId(null)
    }
  }, [promoterJob?.status, promoterJob?.result, promoterJob?.error])

  const handleFile = useCallback(async (file) => {
    if (!file) return
    const operationId = uploadGenerationRef.current + 1
    uploadGenerationRef.current = operationId
    const isCurrentOperation = () => uploadGenerationRef.current === operationId

    setStatus(null)
    setPromoterResult(null)
    setSelectedFeature(null)
    setIndexJobId(null)
    setUploadProgress({ percent: 0, phase: "uploading" })
    try {
      const result = await uploadMutation.mutateAsync({
        file,
        uploadProgress: (e) => {
          if (isCurrentOperation()) setUploadProgress({ percent: e.percent, phase: "uploading" })
        },
      })
      if (!isCurrentOperation()) return

      const idxJobId = result.index_job?.job_id
      setUploadProgress(idxJobId ? { percent: 0, phase: "indexing", jobId: idxJobId, message: t("genome.indexingStarted") } : null)
      setGenomeId(result.genome_id)
      try {
        window.localStorage.setItem("primer3-current-genome", result.genome_id)
      } catch {
        // Persisting the recent genome is optional when storage is unavailable.
      }
      if (idxJobId) setIndexJobId(idxJobId)
    } catch (err) {
      if (!isCurrentOperation()) return
      setUploadProgress(null)
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }, [uploadMutation, t])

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
    if (file) {
      supportUploadStartedRef.current = false
      setSupportFiles((previous) => ({ ...previous, [kind]: file }))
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

  const designPromoter = async (feature) => {
    if (!genomeId) return
    setPromoterResult(null)
    setStatus(null)
    setSelectedFeature(feature)
    try {
      const res = await promoterMutation.mutateAsync({
        genome_id: genomeId,
        feature_id: feature.feature_id,
        upstream: promoterUpstream,
        downstream: promoterDownstream,
      })
      setPromoterJobId(res.job_id)
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  const designPromoterForSelection = async () => {
    if (selectedFeature) designPromoter(selectedFeature)
  }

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

  const features = featuresQuery.data?.items || []
  const totalFeatures = featuresQuery.data?.total || 0
  const totalPages = featuresQuery.data?.total_pages || 0
  const isDesigning = promoterJobId != null
  const designerProgress = promoterJob?.progress?.percent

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
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={onDrop}
                >
                  <Upload className="mb-2 h-8 w-8 text-muted-foreground" />
                  <div className="text-sm">{t("genome.dragDrop")}</div>
                  <div className="mt-1 text-[11px] text-muted-foreground">{t("genome.uploadFormats")}</div>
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
                <div className="space-y-2">
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Loader2 className="h-3 w-3 animate-spin" />
                    {uploadProgress?.message || (uploadProgress?.phase === "indexing" ? t("genome.indexing") : uploadProgress?.phase === "supporting" ? t("genome.supportingFiles") : t("genome.uploading"))}
                    {uploadProgress?.percent != null && ` (${Math.round(uploadProgress.percent)}%)`}
                  </div>
                  <ProgressBar value={uploadProgress?.percent ?? null} />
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
                          setGenomeId(null); setPromoterResult(null); setSelectedFeature(null); setIndexJobId(null)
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
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <Metric label={t("genome.sequences")} value={formatNumber(genomeInfo.sequence_count)} />
                    <Metric label={t("genome.totalBases")} value={formatNumber(genomeInfo.total_length)} />
                    <Metric label={t("genome.gcPercent")} value={`${(genomeInfo.gc_percent ?? 0).toFixed(1)}%`} />
                    <Metric label={t("genome.fileSize")} value={formatBytes(genomeInfo.file_size)} />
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
                    {genomeInfo.has_gff || genomeInfo.has_bed || genomeInfo.has_fai ? (
                      <div className="mt-2 flex flex-wrap gap-1 text-[10px]">
                        {genomeInfo.has_gff && <Badge variant="secondary">GFF/GTF</Badge>}
                        {genomeInfo.has_bed && <Badge variant="secondary">BED</Badge>}
                        {genomeInfo.has_fai && <Badge variant="secondary">FAI</Badge>}
                      </div>
                    ) : null}
                  </div>
                  {genomeInfo.features_count > 0 && (
                    <div className="mt-2 border-t pt-2 text-[11px] text-muted-foreground">
                      {t("genome.featuresCount")}: <span className="font-mono font-semibold text-foreground">{formatNumber(genomeInfo.features_count)}</span>
                    </div>
                  )}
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
                        setPromoterResult(null)
                        setSelectedFeature(null)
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

          {/* Promoter config panel */}
          {selectedFeature && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Target className="h-4 w-4" />
                  {t("genome.designPromoter")}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="rounded border bg-muted/20 p-2 text-xs">
                  <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{t("genome.selectedCds")}</div>
                  <div className="font-mono">{selectedFeature.feature_id}</div>
                  <div className="mt-0.5 flex items-center gap-1.5 text-muted-foreground">
                    <span className="font-mono">{selectedFeature.seqid}:{selectedFeature.start}-{selectedFeature.end}</span>
                    {strandBadge(selectedFeature.strand)}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <FormField label={t("genome.promoterUpstream")}>
                    <Input
                      type="number" min={0} max={50000} step={100}
                      value={promoterUpstream}
                      onChange={(e) => setPromoterUpstream(Number(e.target.value) || 2000)}
                    />
                  </FormField>
                  <FormField label={t("genome.promoterDownstream")}>
                    <Input
                      type="number" min={0} max={5000} step={50}
                      value={promoterDownstream}
                      onChange={(e) => setPromoterDownstream(Number(e.target.value) || 200)}
                    />
                  </FormField>
                </div>

                <Button
                  type="button"
                  className="w-full"
                  onClick={designPromoterForSelection}
                  disabled={isDesigning}
                >
                  {isDesigning ? (
                    <><Loader2 className="h-4 w-4 animate-spin" /> {t("genome.designing")}</>
                  ) : (
                    <><Dna className="h-4 w-4" /> {t("genome.designPromoter")}</>
                  )}
                </Button>

                {isDesigning && promoterJob?.progress && (
                  <div className="space-y-1">
                    <ProgressBar value={designerProgress} />
                    <div className="text-[11px] text-muted-foreground">{promoterJob.progress.message}</div>
                  </div>
                )}
              </CardContent>
            </Card>
          )}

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
            <>
              {/* Promoter results */}
              {promoterResult && (
                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex items-center justify-between text-base">
                      <span className="flex items-center gap-2">
                        <Dna className="h-4 w-4 text-primary" />
                        {t("genome.promoterRegion")}
                      </span>
                      <Button variant="ghost" size="sm" className="h-7 w-7 p-0" onClick={() => { setPromoterResult(null); setSelectedFeature(null) }}>
                        <X className="h-4 w-4" />
                      </Button>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {promoterResult.promoter_region && (
                      <div className="rounded-md border bg-muted/20 p-3 text-xs">
                        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                          <Metric label={t("genome.colSeqid")} value={promoterResult.promoter_region.seqid} />
                          <Metric label={t("common.bp")} value={formatNumber(promoterResult.promoter_region.length)} />
                          <Metric label={t("genome.colStrand")} value={promoterResult.promoter_region.strand} />
                          <Metric label={t("sequence.gcContent")} value={`${(promoterResult.promoter_region.gc_percent ?? 0).toFixed(1)}%`} />
                        </div>
                        <div className="mt-2 font-mono text-[11px] text-muted-foreground">
                          {t("genome.regionInfo", {
                            seqid: promoterResult.promoter_region.seqid,
                            start: promoterResult.promoter_region.start,
                            end: promoterResult.promoter_region.end,
                            length: promoterResult.promoter_region.length,
                            strand: promoterResult.promoter_region.strand,
                          })}
                        </div>
                      </div>
                    )}

                    <div className="text-sm font-medium">
                      {t("genome.primerPairsFound", { count: promoterResult.pair_count })}
                    </div>

                    {promoterResult.pair_count > 0 ? (
                      <div className="grid gap-2 sm:grid-cols-2">
                        {promoterResult.pairs.map((p, i) => (
                          <PrimerPairCard key={i} pair={p} index={i} t={t} />
                        ))}
                      </div>
                    ) : (
                      <div className="rounded border border-warning/30 bg-warning/10 p-3 text-xs text-warning-foreground">
                        {language === "zh"
                          ? "未找到符合条件的引物。尝试放宽参数或调整上下游区域。"
                          : "No primers found with current constraints. Try relaxing parameters or adjusting upstream/downstream ranges."}
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}

              {/* Features table */}
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Dna className="h-4 w-4" />
                    {t("genome.featureBrowser")}
                    {totalFeatures > 0 && (
                      <Badge variant="secondary">{formatNumber(totalFeatures)}</Badge>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex flex-wrap items-end gap-2">
                    <FormField label={t("genome.minOrfLength")} className="w-36">
                      <Input
                        type="number" min={30} step={30}
                        value={minLength}
                        onChange={(e) => { setMinLength(Number(e.target.value) || 300); setPage(1) }}
                      />
                    </FormField>
                    <FormField label={t("genome.strandFilter")} className="w-36">
                      <select
                        className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm outline-none focus:border-primary focus:ring-1 focus:ring-primary"
                        value={strandFilter}
                        onChange={(e) => { setStrandFilter(e.target.value); setPage(1) }}
                      >
                        <option value="">{t("genome.strandAll")}</option>
                        <option value="+">{t("genome.strandPlus")}</option>
                        <option value="-">{t("genome.strandMinus")}</option>
                      </select>
                    </FormField>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => { setPage(1); featuresQuery.refetch() }}
                    >
                      {t("apply")}
                    </Button>
                  </div>

                  {featuresQuery.isLoading ? (
                    <div className="flex items-center justify-center py-10 text-sm text-muted-foreground">
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" /> {t("loading")}
                    </div>
                  ) : features.length === 0 ? (
                    <div className="flex flex-col items-center justify-center py-10 text-center text-sm text-muted-foreground">
                      <Info className="mb-2 h-8 w-8 text-muted-foreground/40" />
                      {t("genome.noFeatures")}
                    </div>
                  ) : (
                    <>
                      <div className="overflow-x-auto rounded-md border">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="border-b bg-muted/50 text-left text-[11px] uppercase tracking-wide text-muted-foreground">
                              <th className="px-2 py-2">{t("genome.colSeqid")}</th>
                              <th className="px-2 py-2">{t("genome.colStart")}</th>
                              <th className="px-2 py-2">{t("genome.colEnd")}</th>
                              <th className="px-2 py-2">{t("genome.colStrand")}</th>
                              <th className="px-2 py-2 text-right">{t("genome.colLength")}</th>
                              <th className="px-2 py-2 text-center">{t("genome.colFrame")}</th>
                              <th className="px-2 py-2 text-right">{t("genome.colAaLen")}</th>
                              <th className="px-2 py-2" />
                            </tr>
                          </thead>
                          <tbody>
                            {features.map((f) => {
                              const fLen = f.length_nt ?? (f.end - f.start + 1)
                              const isSelected = selectedFeature?.feature_id === f.feature_id
                              return (
                                <tr
                                  key={f.feature_id}
                                  className={cn(
                                    "border-b last:border-0 transition-colors",
                                    isSelected ? "bg-primary/5" : "hover:bg-muted/30",
                                  )}
                                >
                                  <td className="max-w-[120px] truncate px-2 py-1.5 font-mono" title={f.seqid}>{f.seqid}</td>
                                  <td className="px-2 py-1.5 font-mono">{formatNumber(f.start)}</td>
                                  <td className="px-2 py-1.5 font-mono">{formatNumber(f.end)}</td>
                                  <td className="px-2 py-1.5">{strandBadge(f.strand)}</td>
                                  <td className="px-2 py-1.5 text-right font-mono">{formatNumber(fLen)}</td>
                                  <td className="px-2 py-1.5 text-center font-mono">{f.frame}</td>
                                  <td className="px-2 py-1.5 text-right font-mono">{formatNumber(f.length_aa ?? Math.floor(fLen / 3))}</td>
                                  <td className="px-2 py-1.5 text-right">
                                    <Button
                                      variant={isSelected ? "default" : "ghost"}
                                      size="sm"
                                      className="h-7 px-2"
                                      onClick={() => {
                                        setSelectedFeature(f)
                                        setPromoterResult(null)
                                      }}
                                    >
                                      <Target className="h-3 w-3" />
                                    </Button>
                                  </td>
                                </tr>
                              )
                            })}
                          </tbody>
                        </table>
                      </div>

                      {totalPages > 1 && (
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-muted-foreground">
                            {t("genome.pagination", { page, total: totalPages })}
                          </span>
                          <div className="flex items-center gap-1">
                            <Button
                              variant="outline" size="sm" className="h-7"
                              disabled={page <= 1}
                              onClick={() => setPage((p) => Math.max(1, p - 1))}
                            >
                              <ChevronLeft className="h-3 w-3" /> {t("genome.prevPage")}
                            </Button>
                            <Button
                              variant="outline" size="sm" className="h-7"
                              disabled={page >= totalPages}
                              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                            >
                              {t("genome.nextPage")} <ChevronRight className="h-3 w-3" />
                            </Button>
                          </div>
                        </div>
                      )}
                    </>
                  )}
                </CardContent>
              </Card>
            </>
          ) : (
            <Card>
              <CardContent className="flex flex-col items-center justify-center py-16 text-center text-sm text-muted-foreground">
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
