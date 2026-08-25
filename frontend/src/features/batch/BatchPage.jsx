import { useState, useRef, useMemo } from "react"
import {
  Upload,
  FileText,
  Play,
  Download,
  CheckCircle2,
  XCircle,
  Loader2,
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  ListStart,
  FileSpreadsheet,
} from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import NumberRangeInput from "@/shared/components/forms/NumberRangeInput"
import { Select } from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { useT } from "@/shared/lib/i18n"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import { useSubmitBatch, useBatchJob, downloadExport } from "@/shared/api/hooks"
import { cn } from "@/lib/utils"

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

function StatusBadge({ status }) {
  const config = {
    ok: { cls: "bg-emerald-100 text-emerald-800", Icon: CheckCircle2 },
    error: { cls: "bg-red-100 text-red-800", Icon: XCircle },
    pending: { cls: "bg-muted text-muted-foreground", Icon: Loader2 },
    running: { cls: "bg-blue-100 text-blue-800", Icon: Loader2 },
  }
  const c = config[status] || config.pending
  const Icon = c.Icon
  return (
    <Badge className={cn("gap-1 border-transparent", c.cls)}>
      <Icon className={cn("h-3 w-3", status === "running" && "animate-spin")} />
      {status}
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
      isError ? "border-red-200 bg-red-50/50" : "bg-background",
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
          <div className="space-y-1">
            {row.pairs.map((pair) => (
              <div key={pair.pair_id} className="rounded border bg-muted/20 p-2 text-xs">
                <div className="mb-1 flex items-center justify-between">
                  <span className="font-semibold">#{pair.pair_id + 1}</span>
                  <Badge className={cn(
                    "text-[10px]",
                    pair.quality === "excellent" && "bg-emerald-100 text-emerald-800",
                    pair.quality === "good" && "bg-emerald-100 text-emerald-700",
                    pair.quality === "acceptable" && "bg-amber-100 text-amber-800",
                    pair.quality === "poor" && "bg-red-100 text-red-800",
                  )}>
                    {t(`pair.quality.${pair.quality}`)}
                  </Badge>
                  <span className="text-muted-foreground">{pair.product_size} bp</span>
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
  const fileRef = useRef(null)
  const [inputMode, setInputMode] = useState("file") // "file" | "text"
  const [file, setFile] = useState(null)
  const [textInput, setTextInput] = useState("")
  const [jobId, setJobId] = useState(null)
  const [taskMode, setTaskMode] = useState("pick_pcr_primers")
  const [numReturn, setNumReturn] = useState(5)
  const [primerSize, setPrimerSize] = useState("18-20-27")
  const [primerTm, setPrimerTm] = useState("56-60-64")
  const [primerGc, setPrimerGc] = useState("30-70")
  const [productSize, setProductSize] = useState("80-400")

  const submitBatch = useSubmitBatch()
  const { data: jobData } = useBatchJob(jobId)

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

  function parseRangeValue(value, fallback) {
    const parts = String(value || "").split(/[-,，\s]+/).filter(Boolean).map(Number).filter(Number.isFinite)
    return [parts[0] ?? fallback[0], parts[parts.length - 1] ?? fallback[1]]
  }

  function buildDesignParams() {
    const [productMin, productMax] = parseRangeValue(productSize, [80, 400])
    const [primerSizeMin, primerSizeOpt, primerSizeMax] = String(primerSize || "18-20-27").split(/[-,，\s]+/).filter(Boolean).map(Number)
    const [tmMin, tmOpt, tmMax] = String(primerTm || "56-60-64").split(/[-,，\s]+/).filter(Boolean).map(Number)
    const [gcMin, gcMax] = parseRangeValue(primerGc, [30, 70])
    return {
      global_args: {
        PRIMER_TASK: taskMode,
        PRIMER_NUM_RETURN: Number(numReturn) || 5,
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
    try {
      const params = buildDesignParams()
      let payload
      if (inputMode === "file" && file) {
        payload = { file, params }
      } else if (inputMode === "text" && parsedDesigns.length > 0) {
        payload = { designs: parsedDesigns, params }
      } else {
        return
      }
      const res = await submitBatch.mutateAsync(payload)
      setJobId(res.job_id)
    } catch (err) {
      // mutation error state will reflect this
      console.error("Batch submit failed:", err)
    }
  }

  function handleFileChange(e) {
    const f = e.target.files?.[0]
    if (f) setFile(f)
  }

  function canSubmit() {
    if (submitBatch.isPending) return false
    if (inputMode === "file") return !!file
    return parsedDesigns.length > 0
  }

  return (
    <div className="grid gap-4 p-6 lg:grid-cols-[minmax(0,420px)_1fr]">
      {/* Left: Input panel */}
      <div className="space-y-4">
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
                <div className="grid gap-1.5"><Label className="text-xs">{t("design.taskMode")}</Label><Select value={taskMode} onChange={(event) => setTaskMode(event.target.value)}><option value="pick_pcr_primers">{t("design.task.pickPcr")}</option><option value="generic">{t("design.task.generic")}</option><option value="pick_pcr_primers_and_hybridization_probe">{t("design.task.pickProbe")}</option><option value="pick_left_only">{t("design.task.leftOnly")}</option><option value="pick_right_only">{t("design.task.rightOnly")}</option></Select></div>
                <div className="grid gap-1.5"><Label className="text-xs">{t("design.numReturn")}</Label><Input type="number" min={1} max={100} value={numReturn} onChange={(event) => setNumReturn(event.target.value)} /></div>
              </div>
              <div className="grid gap-2">
                <div className="grid gap-1.5"><Label className="text-xs">{t("design.productSize")}</Label><NumberRangeInput pair value={productSize} onChange={setProductSize} min={40} max={1000000} /></div>
                <div className="grid gap-1.5"><Label className="text-xs">{t("design.primerSize")}</Label><NumberRangeInput value={primerSize} onChange={setPrimerSize} min={10} max={50} /></div>
                <div className="grid gap-1.5"><Label className="text-xs">{t("design.primerTm")}</Label><NumberRangeInput value={primerTm} onChange={setPrimerTm} min={30} max={80} step={0.5} /></div>
                <div className="grid gap-1.5"><Label className="text-xs">{t("design.primerGc")}</Label><NumberRangeInput pair value={primerGc} onChange={setPrimerGc} min={0} max={100} /></div>
              </div>
              <p className="text-[11px] leading-relaxed text-muted-foreground">{t("batch.parametersHint")}</p>
            </div>

            {/* File input */}
            {inputMode === "file" && (
              <div className="grid gap-2">
                <Label className="text-xs">{t("batch.uploadCsv")}</Label>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".csv,.tsv,.tab,.txt"
                  onChange={handleFileChange}
                  className="hidden"
                />
                <div className="flex gap-2">
                  <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()} className="flex-1">
                    <Upload className="h-4 w-4" />
                    {t("batch.chooseFile")}
                  </Button>
                </div>
                <div className="text-xs text-muted-foreground">
                  {file ? file.name : t("batch.noFileChosen")}
                </div>
                <p className="text-[11px] text-muted-foreground">{t("batch.csvFormat")}</p>
              </div>
            )}

            {/* Text input */}
            {inputMode === "text" && (
              <div className="grid gap-2">
                <Label className="text-xs">{t("batch.pasteSequences")}</Label>
                <Textarea
                  className="mono min-h-[160px] text-xs"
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

            {submitBatch.isError && (
              <div className="rounded-md border border-red-200 bg-red-50 p-2 text-xs text-red-700">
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
                <div className="grid grid-cols-4 gap-2 text-center text-xs">
                  <div className="rounded-md border bg-muted/30 p-2">
                    <div className="text-[10px] uppercase text-muted-foreground">{t("batch.total")}</div>
                    <div className="font-mono text-lg font-semibold">{summary.total_rows}</div>
                  </div>
                  <div className="rounded-md border bg-emerald-50 p-2">
                    <div className="text-[10px] uppercase text-emerald-700">{t("batch.successful")}</div>
                    <div className="font-mono text-lg font-semibold text-emerald-700">{summary.successful_rows}</div>
                  </div>
                  <div className="rounded-md border bg-red-50 p-2">
                    <div className="text-[10px] uppercase text-red-700">{t("batch.failed")}</div>
                    <div className="font-mono text-lg font-semibold text-red-700">{summary.failed_rows}</div>
                  </div>
                  <div className="rounded-md border bg-blue-50 p-2">
                    <div className="text-[10px] uppercase text-blue-700">{t("batch.pairsFound")}</div>
                    <div className="font-mono text-lg font-semibold text-blue-700">{summary.total_pairs}</div>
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
              <div className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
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
