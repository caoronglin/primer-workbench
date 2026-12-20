import { useEffect, useState, useRef, useMemo } from "react"
import {
  Upload,
  FileText,
  Play,
  Download,
  CheckCircle2,
  XCircle,
  X,
  Loader2,
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  ListStart,
  FileSpreadsheet,
  Clock,
} from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import NumberRangeInput from "@/shared/components/forms/NumberRangeInput"
import { Select } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Badge } from "@/components/ui/badge"
import { useT } from "@/shared/lib/i18n"
import { parseRegions, regionsToPairs } from "@/shared/lib/regions"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useSubmitBatch, useBatchJob, useGenomes, downloadExport } from "@/shared/api/hooks"
import { isActiveJobStatus, normalizeJobStatus } from "@/features/jobs/useJobHistory"
import { cn } from "@/lib/utils"
import { useRetryAfter } from "@/shared/hooks/useRetryAfter"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"
import { formatBytes, validateUploadFile } from "@/shared/lib/upload-utils"

/**
 * Parse text input (FASTA, plain sequences, or name,sequence CSV lines).
 * Returns array of {name, sequence}.
 */
function parseSequenceText(text) {
  const designs = []
  let currentName = null
  let currentSeq = []

  const flush = () => {
    const seq = currentSeq.join("").replace(/\s/g, "").toUpperCase()
    if (seq) {
      designs.push({ name: currentName || `seq_${designs.length + 1}`, sequence: seq })
    }
    currentName = null
    currentSeq = []
  }

  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line) continue
    if (line.startsWith(">")) {
      if (currentName !== null || currentSeq.length) flush()
      currentName = line.slice(1).trim() || null
    } else if (!currentName && !currentSeq.length && line.includes(",")) {
      const parts = line.split(",")
      const potentialName = parts[0].trim()
      const potentialSeq = parts.slice(1).join(",").replace(/\s/g, "").toUpperCase()
      if (potentialSeq.length > 3 && /^[ACGTNRYWSMKHBVD]+$/i.test(potentialSeq)) {
        designs.push({ name: potentialName || `seq_${designs.length + 1}`, sequence: potentialSeq })
        continue
      }
      currentSeq.push(line)
    } else {
      currentSeq.push(line)
    }
  }
  flush()
  return designs
}

// Presentation tones for the status badge. The status vocabulary and its
// active/terminal classification come from the shared jobs module
// (`@/features/jobs/useJobHistory`, mirroring JobHistoryPage); the batch result
// rows additionally use the local `ok`/`error` tokens, aliased below.
const STATUS_BADGE_TONES = {
  success: { cls: "bg-[var(--success-soft)] text-[var(--success)]", Icon: CheckCircle2, spin: false },
  destructive: { cls: "bg-[var(--danger-soft)] text-[var(--danger)]", Icon: XCircle, spin: false },
  warning: { cls: "bg-[var(--warn-soft)] text-[var(--warn)]", Icon: AlertTriangle, spin: false },
  running: { cls: "bg-[var(--accent-soft)] text-[var(--accent-strong)]", Icon: Loader2, spin: true },
  pending: { cls: "bg-muted text-muted-foreground", Icon: Clock, spin: false },
}
const STATUS_BADGE_LABEL_KEYS = { ok: "batch.successful" }

function statusBadgeTone(status) {
  if (["ok", "completed", "succeeded"].includes(status)) return "success"
  if (["error", "failed"].includes(status)) return "destructive"
  if (["cancelled", "interrupted"].includes(status)) return "warning"
  // pending/queued count as active for polling but must not spin like running.
  if (isActiveJobStatus(status) && status !== "pending" && status !== "queued") return "running"
  return "pending"
}

function StatusBadge({ status }) {
  const t = useT()
  const normalized = normalizeJobStatus(status) || "pending"
  const tone = STATUS_BADGE_TONES[statusBadgeTone(normalized)] || STATUS_BADGE_TONES.pending
  const Icon = tone.Icon
  const label = t(STATUS_BADGE_LABEL_KEYS[normalized] || `status.${normalized}`)
  return (
    <Badge className={cn("gap-1 border-transparent", tone.cls)}>
      <Icon className={cn("h-3 w-3", tone.spin && "animate-spin")} />
      {label === `status.${normalized}` ? normalized : label}
    </Badge>
  )
}

function ResultRow({ row }) {
  const [expanded, setExpanded] = useState(false)
  const t = useT()
  const isError = row.status === "error"

  return (
    <div className={cn(
      "rounded-md border",
      isError ? "border-[color-mix(in_srgb,var(--danger)_35%,var(--border))] bg-[var(--danger-soft)]" : "bg-background",
    )}>
      <button
        type="button"
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-muted/30"
        onClick={() => setExpanded((v) => !v)}
      >
        {expanded ? <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />}
        <span className="shrink-0"><StatusBadge status={row.status} /></span>
        <span className="flex-1 truncate font-mono text-xs">{row.name || row.row_id}</span>
        {!isError && (
          <Badge variant="outline" className="text-[10px]">{row.pair_count || 0} {t("batch.pairs")}</Badge>
        )}
        {isError && (
          <span className="truncate text-xs text-red-600 max-w-[300px]">{row.error}</span>
        )}
      </button>
      {expanded && !isError && row.pairs && row.pairs.length > 0 && (
        <div className="border-t px-3 py-2">
          {Number(row.candidate_count) > 0 && (
            <div className="mb-2 text-[11px] text-muted-foreground">{t("design.candidateSummary", { candidate: row.candidate_count, selected: row.pairs.length })}</div>
          )}
          <div className="space-y-1">
            {row.pairs.map((pair) => (
              <div key={pair.pair_id} className="rounded border bg-muted/20 p-2 text-xs">
                <div className="mb-1 flex flex-wrap items-center gap-2">
                  <span className="font-semibold">#{pair.rank ?? (pair.pair_id + 1)}</span>
                  <Badge className={cn(
                    "text-[10px]",
                    pair.quality === "excellent" && "bg-[var(--success-soft)] text-[var(--success)]",
                    pair.quality === "good" && "bg-[var(--success-soft)] text-[var(--success)]",
                    pair.quality === "acceptable" && "bg-[var(--warn-soft)] text-[var(--warn)]",
                    pair.quality === "poor" && "bg-[var(--danger-soft)] text-[var(--danger)]",
                  )}>
                    {t(`pair.quality.${pair.quality}`)}
                  </Badge>
                  <span className="text-muted-foreground">{pair.product_size} bp</span>
                  <span className="text-muted-foreground">{t("quality.designScore")}: {pair.quality_score != null ? Number(pair.quality_score).toFixed(1) : "—"}</span>
                  <span className="text-muted-foreground">{t("design.validationScore")}: {pair.validation_score != null ? Number(pair.validation_score).toFixed(1) : "—"}</span>
                  <span className="text-muted-foreground">{t("quality.mismatchRate")}: {pair.mismatch_rate != null ? `${(Number(pair.mismatch_rate) * 100).toFixed(1)}%` : "—"}</span>
                </div>
                <div className="font-mono text-[11px] break-all">
                  <div><span className="text-muted-foreground">F: </span>{pair.left_seq}</div>
                  <div><span className="text-muted-foreground">R: </span>{pair.right_seq}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export default function BatchPage() {
  const t = useT()
  const retryAfter = useRetryAfter()
  const fileRef = useRef(null)
  const [batchDraft, setBatchDraft] = useDebouncedStorage("primer3-batch-draft-v1", { inputMode: "file", textInput: "", genomeId: "", taskMode: "pick_pcr_primers", primerType: "pair", numReturn: 3, primerSize: "18-20-27", primerTm: "56-60-64", primerGc: "30-70", productSize: "80-400", includedRegions: "", targetRegion: "", excludedRegions: "", autoOptimize: false, explainResults: false, boundaryProtection: false, screenSpecificity: false, specificityMaxMismatches: 0, preferTerminalGc: false })
  const [inputMode, setInputMode] = useState(() => batchDraft.inputMode || "file") // "file" | "text"
  const [file, setFile] = useState(null)
  const [textInput, setTextInput] = useState(() => batchDraft.textInput || "")
  const [genomeId, setGenomeId] = useState(() => batchDraft.genomeId || "")
  const [jobId, setJobId] = useState(() => batchDraft.jobId || null)
  const [uploadProgress, setUploadProgress] = useState(null)
  const [uploadNotice, setUploadNotice] = useState(null)
  const [dragActive, setDragActive] = useState(false)
  const uploadAbortControllerRef = useRef(null)
  const [submitError, setSubmitError] = useState(null)
  const [taskMode, setTaskMode] = useState(() => batchDraft.taskMode || "pick_pcr_primers")
  const [primerType, setPrimerType] = useState(() => batchDraft.primerType || "pair")
  const [numReturn, setNumReturn] = useState(() => batchDraft.numReturn ?? 3)
  const [primerSize, setPrimerSize] = useState(() => batchDraft.primerSize || "18-20-27")
  const [primerTm, setPrimerTm] = useState(() => batchDraft.primerTm || "56-60-64")
  const [primerGc, setPrimerGc] = useState(() => batchDraft.primerGc || "30-70")
  const [productSize, setProductSize] = useState(() => batchDraft.productSize || "80-400")
  const [includedRegions, setIncludedRegions] = useState(() => batchDraft.includedRegions || "")
  const [targetRegion, setTargetRegion] = useState(() => batchDraft.targetRegion || "")
  const [excludedRegions, setExcludedRegions] = useState(() => batchDraft.excludedRegions || "")
  const [autoOptimize, setAutoOptimize] = useState(() => Boolean(batchDraft.autoOptimize))
  const [explainResults, setExplainResults] = useState(() => Boolean(batchDraft.explainResults))
  const [boundaryProtection, setBoundaryProtection] = useState(() => Boolean(batchDraft.boundaryProtection))
  const [screenSpecificity, setScreenSpecificity] = useState(() => Boolean(batchDraft.screenSpecificity))
  const [specificityMaxMismatches, setSpecificityMaxMismatches] = useState(() => batchDraft.specificityMaxMismatches ?? 0)
  const [preferTerminalGc, setPreferTerminalGc] = useState(() => Boolean(batchDraft.preferTerminalGc))

  useEffect(() => {
    setBatchDraft({ inputMode, textInput, genomeId, jobId, taskMode, primerType, numReturn, primerSize, primerTm, primerGc, productSize, includedRegions, targetRegion, excludedRegions, autoOptimize, explainResults, boundaryProtection, screenSpecificity, specificityMaxMismatches, preferTerminalGc })
  }, [inputMode, textInput, genomeId, jobId, taskMode, primerType, numReturn, primerSize, primerTm, primerGc, productSize, includedRegions, targetRegion, excludedRegions, autoOptimize, explainResults, boundaryProtection, screenSpecificity, specificityMaxMismatches, preferTerminalGc, setBatchDraft])

  const submitBatch = useSubmitBatch()
  const { data: jobData } = useBatchJob(jobId)
  const { data: genomes = [] } = useGenomes()

  useEffect(() => () => uploadAbortControllerRef.current?.abort(), [])

  const parsedDesigns = useMemo(() => {
    if (inputMode === "text" && textInput.trim()) {
      return parseSequenceText(textInput)
    }
    return []
  }, [inputMode, textInput])

  const isComplete = jobData?.status === "completed"
  const isFailed = jobData?.status === "failed"

  const progress = jobData?.progress || {}
  const summary = jobData?.batch_summary
  const rows = jobData?.result?.rows || []

  // NumberRangeInput stores a slot-positional value: clearing a slot leaves it in
  // place as an empty segment ("-20-27" = min unset, opt 20, max 27). Split by
  // position and return `undefined` for an unset slot so the fallback applies to
  // that slot alone; compacting the array first would slide opt into min and max
  // into opt and silently rewrite the submitted Primer3 parameters (W2 review
  // finding #11; see shared/components/forms/NumberRangeInput.jsx).
  function splitRangeSlots(value) {
    const text = String(value ?? "")
    if (text.trim() === "") return []
    const segments = text.includes("-") ? text.split("-") : text.split(/[，,\s]+/)
    return segments.map((segment) => {
      const trimmed = String(segment).trim()
      if (trimmed === "") return undefined
      const parsed = Number(trimmed)
      return Number.isFinite(parsed) ? parsed : undefined
    })
  }

  function parseRangeValue(value, fallback) {
    const slots = splitRangeSlots(value)
    return [slots[0] ?? fallback[0], slots[1] ?? fallback[1]]
  }

  function parseTripleRangeValue(value, fallback) {
    const slots = splitRangeSlots(value)
    return [slots[0] ?? fallback[0], slots[1] ?? fallback[1], slots[2] ?? fallback[2]]
  }

  function buildDesignParams() {
    const [productMin, productMax] = parseRangeValue(productSize, [80, 400])
    const [primerSizeMin, primerSizeOpt, primerSizeMax] = parseTripleRangeValue(primerSize, [18, 20, 27])
    const [tmMin, tmOpt, tmMax] = parseTripleRangeValue(primerTm, [56, 60, 64])
    const [gcMin, gcMax] = parseRangeValue(primerGc, [30, 70])
    const states = [includedRegions, targetRegion, excludedRegions].map((value) => parseRegions(value))
    if (states.some((state) => state.invalid)) throw new Error(t("design.regionInputError"))
    if (states[0].regions.length > 1) throw new Error(t("design.singleIncludedRegion"))
    const [included, target, excluded] = states.map((state) => regionsToPairs(state.regions))
    return {
      genome_id: genomeId || null,
      task_mode: taskMode,
      primer_type: primerType,
      included_region: included[0] || null,
      target_region: target.length ? target : null,
      excluded_regions: excluded,
      auto_optimize: autoOptimize,
      boundary_protection: boundaryProtection ? { enabled: true } : null,
      screen_specificity: screenSpecificity,
      specificity_max_mismatches: Number(specificityMaxMismatches) || 0,
      prefer_terminal_gc: preferTerminalGc,
      global_args: {
        PRIMER_TASK: taskMode,
        PRIMER_PICK_LEFT_PRIMER: primerType === "right" ? 0 : 1,
        PRIMER_PICK_RIGHT_PRIMER: primerType === "left" ? 0 : 1,
        PRIMER_PICK_INTERNAL_OLIGO: primerType === "probe" ? 1 : 0,
        PRIMER_EXPLAIN_FLAG: explainResults ? 1 : 0,
        PRIMER_NUM_RETURN: Number(numReturn) || 3,
        PRIMER_MIN_SIZE: primerSizeMin || 18,
        PRIMER_OPT_SIZE: primerSizeOpt || 20,
        PRIMER_MAX_SIZE: primerSizeMax || 27,
        PRIMER_MIN_TM: tmMin || 56,
        PRIMER_OPT_TM: tmOpt || 60,
        PRIMER_MAX_TM: tmMax || 64,
        PRIMER_MIN_GC: gcMin,
        PRIMER_MAX_GC: gcMax,
        PRIMER_PRODUCT_SIZE_RANGE: [[productMin, productMax]],
      },
    }
  }

  async function handleSubmit() {
    if (submitBatch.isPending || retryAfter.isBlocked()) return
    setSubmitError(null)
    setUploadNotice(null)
    const controller = inputMode === "file" ? new AbortController() : null
    uploadAbortControllerRef.current = controller
    try {
      const params = buildDesignParams()
      let payload
      if (inputMode === "file" && file) {
        setUploadProgress({ percent: 0, loaded: 0, total: file.size, fileName: file.name, phase: "uploading" })
        payload = { file, params, signal: controller.signal, uploadProgress: (event) => setUploadProgress((previous) => ({ ...previous, ...event, phase: "uploading", fileName: file.name })) }
      } else if (inputMode === "text" && parsedDesigns.length > 0) {
        payload = { designs: parsedDesigns, params }
      } else {
        return
      }
      const res = await submitBatch.mutateAsync(payload)
      setUploadProgress(null)
      setJobId(res.job_id)
    } catch (err) {
      retryAfter.deferRetry(err)
      if (err?.name === "AbortError") setUploadNotice(t("upload.cancelled"))
      else setSubmitError(err.message || String(err))
    } finally {
      if (uploadAbortControllerRef.current === controller) uploadAbortControllerRef.current = null
    }
  }

  const BATCH_FILE_EXTENSIONS = [".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xlsm"]

  function acceptFile(f) {
    if (!f) return
    const validation = validateUploadFile(f, { extensions: BATCH_FILE_EXTENSIONS })
    if (validation) {
      setSubmitError(validation === "empty" ? t("upload.fileEmpty") : t("upload.fileType", { extensions: BATCH_FILE_EXTENSIONS.join(", ") }))
    } else {
      setSubmitError(null)
      setUploadNotice(t("upload.fileReady", { name: f.name, size: formatBytes(f.size) }))
      setFile(f)
    }
  }

  function handleFileChange(e) {
    const f = e.target.files?.[0]
    if (!f) {
      e.target.value = ""
      return
    }
    acceptFile(f)
    e.target.value = ""
  }

  function handleDrop(e) {
    e.preventDefault()
    setDragActive(false)
    acceptFile(e.dataTransfer?.files?.[0])
  }

  function removeSelectedFile() {
    setFile(null)
    setUploadNotice(null)
    if (fileRef.current) fileRef.current.value = ""
  }

  function cancelUpload() {
    uploadAbortControllerRef.current?.abort()
    uploadAbortControllerRef.current = null
    setUploadProgress(null)
    setUploadNotice(t("upload.cancelled"))
  }

  function canSubmit() {
    if (submitBatch.isPending || retryAfter.remainingSeconds > 0) return false
    if (inputMode === "file") return !!file
    return parsedDesigns.length > 0
  }

  return (
    <div className="page-shell grid min-w-0 gap-4 xl:grid-cols-[minmax(0,400px)_minmax(0,1fr)] xl:gap-5">
      {/* 提交失败用**内联提示条**，不用模态框：
          模态框会挡住输入区，用户想改一个参数得先关掉弹窗再重新找；
          内联提示条就放在页面顶部，改完参数直接再提交。 */}
      {submitError ? (
        <StatusMessage
          type="error"
          title={t("status.error")}
          onDismiss={() => setSubmitError(null)}
        >
          {submitError}
        </StatusMessage>
      ) : null}
      {/* Left: Input panel */}
      <div className="min-w-0 space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <FileSpreadsheet className="h-5 w-5" />
              {t("batch.title")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {/* Input mode selector */}
            <div className="flex gap-2">
              <Button
                variant={inputMode === "file" ? "default" : "outline"}
                size="sm"
                onClick={() => setInputMode("file")}
                className="flex-1"
              >
                <Upload className="h-4 w-4" />
                {t("batch.modeFile")}
              </Button>
              <Button
                variant={inputMode === "text" ? "default" : "outline"}
                size="sm"
                onClick={() => setInputMode("text")}
                className="flex-1"
              >
                <FileText className="h-4 w-4" />
                {t("batch.modeText")}
              </Button>
            </div>

            <div className="rounded-lg border bg-muted/20 p-3 space-y-3">
              <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("batch.parameters")}</div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="grid gap-1.5"><Label htmlFor="batch-task-mode" className="text-xs">{t("design.taskMode")}</Label><Select id="batch-task-mode" value={taskMode} onChange={(event) => setTaskMode(event.target.value)}><option value="pick_pcr_primers">{t("design.task.pickPcr")}</option><option value="generic">{t("design.task.generic")}</option><option value="pick_pcr_primers_and_hybridization_probe">{t("design.task.pickProbe")}</option><option value="pick_left_only">{t("design.task.leftOnly")}</option><option value="pick_right_only">{t("design.task.rightOnly")}</option></Select></div>
                <div className="grid gap-1.5"><Label htmlFor="batch-primer-type" className="text-xs">{t("design.primerType")}</Label><Select id="batch-primer-type" value={primerType} onChange={(event) => setPrimerType(event.target.value)}><option value="pair">{t("design.primerType.pair")}</option><option value="left">{t("design.primerType.left")}</option><option value="right">{t("design.primerType.right")}</option><option value="probe">{t("design.primerType.probe")}</option></Select></div>
                <div className="grid gap-1.5"><Label htmlFor="batch-genome-id" className="text-xs">{t("genome.referenceFiles")}</Label><Select id="batch-genome-id" value={genomeId} onChange={(event) => setGenomeId(event.target.value)}><option value="">{t("genome.noReferenceGenome")}</option>{genomes.map((genome) => <option key={genome.genome_id} value={genome.genome_id}>{genome.name || genome.genome_id}{genome.indexed ? " (" + t("genome.indexed") + ")" : ""}</option>)}</Select></div>
                <div className="grid gap-1.5"><Label htmlFor="batch-num-return" className="text-xs">{t("design.numReturn")}</Label><Input id="batch-num-return" type="number" min={1} max={100} value={numReturn} onChange={(event) => setNumReturn(event.target.value)} /></div>
              </div>
              <div className="grid gap-2 border-t pt-3">
                {[
                  ["autoOptimize", autoOptimize, setAutoOptimize, "design.autoOptimize", "design.autoOptimizeHint"],
                  ["boundaryProtection", boundaryProtection, setBoundaryProtection, "design.boundaryProtection", "design.boundaryProtectionHint"],
                  ["explainResults", explainResults, setExplainResults, "design.explainResults", ""],
                  ["screenSpecificity", screenSpecificity, setScreenSpecificity, "design.screenSpecificity", ""],
                ].map(([key, checked, setter, labelKey, hintKey]) => (
                  <label key={key} className="flex items-start gap-2 rounded border bg-background/60 p-2 text-xs">
                    <Switch checked={checked} onCheckedChange={setter} />
                    <span><span className="font-medium">{t(labelKey)}</span>{hintKey && <span className="mt-0.5 block text-[11px] leading-relaxed text-muted-foreground">{t(hintKey)}</span>}</span>
                  </label>
                ))}
                {screenSpecificity && <div className="grid gap-1.5 sm:max-w-[220px]"><Label htmlFor="batch-max-mismatches" className="text-xs">{t("design.maxMismatches")}</Label><Input id="batch-max-mismatches" type="number" min={0} max={5} value={specificityMaxMismatches} onChange={(event) => setSpecificityMaxMismatches(event.target.value)} /></div>}
              </div>
              <div className="grid gap-2">
                <div className="grid gap-1.5"><Label id="batch-product-size-label" className="text-xs">{t("design.productSize")}</Label><NumberRangeInput pair labelId="batch-product-size-label" value={productSize} onChange={setProductSize} min={40} max={1000000} /></div>
                <div className="grid gap-1.5"><Label id="batch-primer-size-label" className="text-xs">{t("design.primerSize")}</Label><NumberRangeInput labelId="batch-primer-size-label" value={primerSize} onChange={setPrimerSize} min={10} max={50} /></div>
                <div className="grid gap-1.5"><Label id="batch-primer-tm-label" className="text-xs">{t("design.primerTm")}</Label><NumberRangeInput labelId="batch-primer-tm-label" value={primerTm} onChange={setPrimerTm} min={30} max={80} step={0.5} /></div>
                <div className="grid gap-1.5"><Label id="batch-primer-gc-label" className="text-xs">{t("design.primerGc")}</Label><NumberRangeInput pair labelId="batch-primer-gc-label" value={primerGc} onChange={setPrimerGc} min={0} max={100} /></div>
              </div>
              <div className="grid gap-2 border-t pt-3">
                <div className="grid gap-1.5"><Label htmlFor="batch-included-regions" className="text-xs">{t("design.includedRegions")}</Label><Input id="batch-included-regions" value={includedRegions} onChange={(event) => setIncludedRegions(event.target.value)} placeholder="0,500;800,120" /><p className="text-[11px] leading-relaxed text-muted-foreground">{t("design.coordinateHint")}</p></div>
                <div className="grid gap-1.5"><Label htmlFor="batch-target-regions" className="text-xs">{t("design.targetRegions")}</Label><Input id="batch-target-regions" value={targetRegion} onChange={(event) => setTargetRegion(event.target.value)} placeholder="100,50" /><p className="text-[11px] leading-relaxed text-muted-foreground">{t("design.coordinateHint")}</p></div>
                <div className="grid gap-1.5"><Label htmlFor="batch-excluded-regions" className="text-xs">{t("design.excludedRegions")}</Label><Input id="batch-excluded-regions" value={excludedRegions} onChange={(event) => setExcludedRegions(event.target.value)} placeholder="300,40;700,30" /><p className="text-[11px] leading-relaxed text-muted-foreground">{t("design.coordinateHint")}</p></div>
              </div>
              <label htmlFor="batch-terminal-gc" className="flex items-start gap-2 rounded border bg-background/60 p-2 text-xs">
                <Switch id="batch-terminal-gc" checked={preferTerminalGc} onCheckedChange={setPreferTerminalGc} />
                <span><span className="font-medium">{t("design.terminalGc")}</span><span className="mt-0.5 block text-[11px] leading-relaxed text-muted-foreground">{t("design.terminalGcHint")}</span></span>
              </label>
              <p className="text-[11px] leading-relaxed text-muted-foreground">{t("batch.parametersHint")}</p>
            </div>

            {/* File input */}
            {inputMode === "file" && (
              <div className="grid gap-2">
                <Label id="batch-upload-label" className="text-xs">{t("batch.uploadCsv")}</Label>
                <input
                  ref={fileRef}
                  id="batch-file-input"
                  type="file"
                  accept=".csv,.tsv,.tab,.txt,.xlsx,.xlsm"
                  onChange={handleFileChange}
                  className="hidden"
                />
                <div
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileRef.current?.click() } }}
                  onClick={() => fileRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setDragActive(true) }}
                  onDragLeave={() => setDragActive(false)}
                  onDrop={handleDrop}
                  className={cn(
                    "group relative flex min-h-[132px] cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-4 text-center transition-colors",
                    dragActive ? "border-primary bg-primary/5 text-primary" : "border-muted-foreground/30 hover:border-primary/50 hover:bg-muted/20",
                  )}
                >
                  <div className={cn("flex h-11 w-11 items-center justify-center rounded-full bg-background/70 shadow-sm", dragActive ? "text-primary" : "text-muted-foreground")}>
                    <Upload className="h-5 w-5" />
                  </div>
                  <div className="text-sm font-medium">{t("batch.dropHere")}</div>
                  <div className="text-[11px] text-muted-foreground">{t("batch.uploadFormat")}</div>
                  {file && (
                    <div className="absolute inset-x-3 bottom-3 flex items-center justify-between gap-2 rounded-md border bg-background/95 px-3 py-1.5 shadow-sm">
                      <span className="min-w-0 truncate font-mono text-xs" title={file.name}>{file.name}</span>
                      <span className="shrink-0 text-[11px] text-muted-foreground">{formatBytes(file.size)}</span>
                      <button type="button" onClick={(e) => { e.stopPropagation(); removeSelectedFile() }} className="shrink-0 text-muted-foreground hover:text-destructive" aria-label={t("upload.removeFile")} title={t("upload.removeFile")}><X className="h-3.5 w-3.5" /></button>
                    </div>
                  )}
                </div>
                {uploadNotice && <p className="text-[11px] text-primary" role="status">{uploadNotice}</p>}
                <p className="text-[11px] text-muted-foreground">{t("batch.csvFormat")}</p>
              </div>
            )}

            {/* Text input */}
            {inputMode === "text" && (
              <div className="grid gap-2">
                <Label htmlFor="batch-paste-sequences" className="text-xs">{t("batch.pasteSequences")}</Label>
                <Textarea
                  id="batch-paste-sequences"
                  className="mono min-h-[160px] text-xs"
                  aria-label={t("batch.pasteSequences")}
                  placeholder={">seq1\nACGTACGTACGT...\n>seq2\nGCTAGCTAGCTA...\n\nor one per line:\nseq1,ACGTACGT...\nACGTACGT..." }
                  value={textInput}
                  onChange={(e) => setTextInput(e.target.value)}
                  spellCheck={false}
                />
                {parsedDesigns.length > 0 && (
                  <div className="text-xs text-muted-foreground">
                    {t("batch.sequencesPasted", { count: parsedDesigns.length })}
                  </div>
                )}
                <p className="text-[11px] text-muted-foreground">{t("batch.textHint")}</p>
              </div>
            )}

            {uploadProgress && (
              <div className="space-y-2 rounded-md border border-primary/20 bg-primary/5 p-3" role="status" aria-live="polite">
                <div className="flex items-start justify-between gap-2 text-xs">
                  <span className="min-w-0 truncate text-muted-foreground">{t("batch.uploading")}: {uploadProgress.fileName || file?.name}</span>
                  <Button type="button" variant="ghost" size="sm" className="-mr-2 -mt-2 h-7 shrink-0 gap-1 px-2 text-[11px] text-destructive" onClick={cancelUpload}><X className="h-3 w-3" />{t("upload.cancel")}</Button>
                </div>
                <div className="flex items-center gap-2">
                  <ProgressBar value={uploadProgress.percent ?? null} variant="primary" label={t("upload.progress")} className="flex-1" />
                  {uploadProgress.percent != null && <span className="w-9 text-right text-[10px] font-medium text-muted-foreground">{Math.round(uploadProgress.percent)}%</span>}
                </div>
                {uploadProgress.loaded != null && uploadProgress.total > 0 && <div className="text-[10px] text-muted-foreground">{formatBytes(uploadProgress.loaded)} / {formatBytes(uploadProgress.total)}</div>}
              </div>
            )}

            <Button
              onClick={handleSubmit}
              disabled={!canSubmit()}
              className="w-full gap-2"
            >
              {submitBatch.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Play className="h-4 w-4" />
              )}
              {submitBatch.isPending ? t("batch.processing") : t("batch.run")}
            </Button>

            {retryAfter.remainingSeconds > 0 && <p role="status" className="text-xs text-muted-foreground">{t("jobs.retryAfter", { count: retryAfter.remainingSeconds })}</p>}

            {submitBatch.isError && (
              <div className="rounded-md border border-[color-mix(in_srgb,var(--danger)_35%,var(--border))] bg-[var(--danger-soft)] p-2 text-xs text-[var(--danger)]">
                {submitBatch.error?.message || String(submitBatch.error)}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Right: Progress + results */}
      <div className="min-w-0 space-y-4">
        {/* Progress / status */}
        {jobId && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center justify-between text-base">
                <span>{t("batch.progress")}</span>
                <StatusBadge status={jobData?.status || "pending"} />
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div>
                <div className="mb-1 flex items-center justify-between text-xs text-muted-foreground">
                  <span>{progress.message || ""}</span>
                  <span>{Math.round(progress.percent || 0)}%</span>
                </div>
                <ProgressBar
                  value={progress.percent || 0}
                  variant={isFailed ? "error" : isComplete ? "success" : "primary"}
                />
              </div>

              {isComplete && summary && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-center text-xs">
                  <div className="rounded-md border border-border bg-muted/40 p-2.5">
                    <div className="text-[11px] uppercase tracking-wide text-muted-foreground">{t("batch.total")}</div>
                    <div className="stat-value font-mono text-lg font-semibold text-foreground">{summary.total_rows}</div>
                  </div>
                  <div className="rounded-md border border-[color-mix(in_srgb,var(--success)_30%,var(--border))] bg-[var(--success-soft)] p-2.5">
                    <div className="text-[11px] uppercase tracking-wide text-[var(--success)]">{t("batch.successful")}</div>
                    <div className="stat-value font-mono text-lg font-semibold text-[var(--success)]">{summary.successful_rows}</div>
                  </div>
                  <div className="rounded-md border border-[color-mix(in_srgb,var(--danger)_30%,var(--border))] bg-[var(--danger-soft)] p-2.5">
                    <div className="text-[11px] uppercase tracking-wide text-[var(--danger)]">{t("batch.failed")}</div>
                    <div className="stat-value font-mono text-lg font-semibold text-[var(--danger)]">{summary.failed_rows}</div>
                  </div>
                  <div className="rounded-md border border-[color-mix(in_srgb,var(--accent)_30%,var(--border))] bg-[var(--accent-soft)] p-2.5">
                    <div className="text-[11px] uppercase tracking-wide text-[var(--accent-strong)]">{t("batch.pairsFound")}</div>
                    <div className="stat-value font-mono text-lg font-semibold text-[var(--accent-strong)]">{summary.total_pairs}</div>
                  </div>
                </div>
              )}

              {isComplete && (
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" size="sm" onClick={() => downloadExport(jobId, "csv")} title={t("batch.exportCsv")}>
                    <Download className="h-3.5 w-3.5" />
                    {t("batch.exportCsv")}
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => downloadExport(jobId, "tsv")} title={t("batch.exportTsv")}>
                    <Download className="h-3.5 w-3.5" />
                    {t("batch.exportTsv")}
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => downloadExport(jobId, "xlsx")} title={t("batch.exportXlsx")}>
                    <FileSpreadsheet className="h-3.5 w-3.5" />
                    {t("batch.exportXlsx")}
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => downloadExport(jobId, "json")} title={t("batch.exportJson")}>
                    <FileText className="h-3.5 w-3.5" />
                    {t("batch.exportJson")}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* Results */}
        <Card className="flex flex-col">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <ListStart className="h-4 w-4" />
              {t("batch.results")}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {!jobId && (
              <div className="flex flex-col items-center justify-center py-12 text-center text-sm text-muted-foreground">
                <FileSpreadsheet className="mb-2 h-10 w-10 text-muted-foreground/40" />
                {t("batch.noResults")}
              </div>
            )}
            {isFailed && (
              <div className="rounded-md border border-[color-mix(in_srgb,var(--danger)_35%,var(--border))] bg-[var(--danger-soft)] p-3 text-sm text-[var(--danger)]">
                <AlertTriangle className="mb-1 h-4 w-4" />
                {jobData?.error || "Job failed"}
              </div>
            )}
            {rows.length > 0 && (
              <div className="max-h-[600px] space-y-1.5 overflow-y-auto pr-1">
                {rows.map((row) => (
                  <ResultRow key={row.row_id} row={row} />
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
