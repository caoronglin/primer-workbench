import { useRef, useState } from "react"
import { Copy, RotateCcw, Upload, Play, Wand2, FileSearch } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { useI18n } from "@/shared/lib/i18n"
import SequenceMetrics from "@/shared/components/data-display/SequenceMetrics"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import FormField from "@/shared/components/forms/FormField"
import { apiClient } from "@/shared/api/client"
import { sanitizeSequence } from "@/shared/lib/sequence-utils"
import { reverseComplement as clientRC } from "@/shared/lib/sequence-utils"

/**
 * Sequence preparation page — paste/upload sequences, view metrics,
 * filter/clean, reverse complement.
 */
export default function SequencePrepPage({ initialSequence = "", onSequenceChange }) {
  const { t, language } = useI18n()
  const [sequence, setSequence] = useState(initialSequence)
  const [metrics, setMetrics] = useState(null)
  const [filterPreview, setFilterPreview] = useState(null)
  const [status, setStatus] = useState({ type: "info", message: t("status.waiting") })
  const [rcOutput, setRcOutput] = useState("")
  const [loading, setLoading] = useState(false)
  const fileRef = useRef(null)

  function updateSequence(value) {
    setSequence(value)
    setFilterPreview(null)
    onSequenceChange?.(value)
  }

  async function handleAnalyze() {
    const cleaned = sanitizeSequence(sequence).cleaned
    if (!cleaned) {
      setStatus({ type: "error", message: t("error.invalidSequence") })
      return
    }
    setLoading(true)
    setStatus({ type: "info", message: language === "zh" ? "正在分析序列..." : "Analyzing sequence..." })
    try {
      const data = await apiClient.post("/api/analyze", { sequence: cleaned, window_size: 60 })
      setMetrics(data)
      setStatus({ type: "success", message: language === "zh" ? "序列分析完成。" : "Sequence analysis complete." })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    } finally {
      setLoading(false)
    }
  }

  async function handleFilter() {
    setLoading(true)
    try {
      const data = await apiClient.post("/api/sequence/filter", { sequence })
      const removedCount = (data.original_length || 0) - (data.filtered_length || 0)
      setFilterPreview({ ...data, removed_count: removedCount })
      setStatus({
        type: removedCount ? "warning" : "success",
        message: language === "zh"
          ? `过滤预览：移除 ${removedCount} 个非 DNA 字符。`
          : `Filter preview: removed ${removedCount} non-DNA character(s).`,
      })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    } finally {
      setLoading(false)
    }
  }

  function applyFilter() {
    if (!filterPreview) return
    const filteredSequence = filterPreview.filtered_sequence ?? filterPreview.sequence ?? ""
    updateSequence(filteredSequence)
    setFilterPreview(null)
    setStatus({
      type: "success",
      message: language === "zh" ? `已应用过滤：${filterPreview.filtered_length} bp。` : `Applied filter: ${filterPreview.filtered_length} bp.`,
    })
  }

  function handleReverseComplement() {
    const cleaned = sanitizeSequence(sequence).cleaned
    if (!cleaned) {
      setStatus({ type: "error", message: t("error.invalidSequence") })
      return
    }
    // Use client-side util (instant, no server needed)
    setRcOutput(clientRC(cleaned))
    setStatus({ type: "success", message: t("sequence.reverseComplement") })
  }

  async function handleUpload(e) {
    const file = e.target.files?.[0]
    if (!file) return
    const fd = new FormData()
    fd.append("file", file)
    setLoading(true)
    setStatus({ type: "info", message: language === "zh" ? `正在上传 ${file.name}...` : `Uploading ${file.name}...` })
    try {
      const data = await apiClient.postForm("/api/v1/sequence/upload", fd)
      const first = data.records?.[0]
      if (!first) throw new Error(language === "zh" ? "文件中没有可用序列。" : "No usable sequences in file.")
      const cleaned = sanitizeSequence(first.sequence).cleaned
      updateSequence(cleaned)
      setStatus({
        type: "success",
        message: language === "zh"
          ? `已导入 ${file.name}：${data.count || 0} 条序列。`
          : `Imported ${file.name}: ${data.count || 0} record(s).`,
      })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    } finally {
      setLoading(false)
      if (fileRef.current) fileRef.current.value = ""
    }
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text)
      setStatus({ type: "success", message: t("copied") })
    } catch {
      setStatus({ type: "error", message: language === "zh" ? "复制失败" : "Copy failed" })
    }
  }

  function reset() {
    updateSequence("")
    setMetrics(null)
    setFilterPreview(null)
    setRcOutput("")
    setStatus({ type: "info", message: t("status.waiting") })
  }

  return (
    <div className="grid gap-4 p-6 lg:grid-cols-[1fr_340px]">
      <div className="space-y-4">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>{t("nav.sequence-prep")}</CardTitle>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()} disabled={loading}>
                <Upload className="h-4 w-4" /> {t("sequence.uploadFile")}
              </Button>
              <input ref={fileRef} type="file" accept=".fa,.fasta,.fastq,.fq,.txt,.seq" className="hidden" onChange={handleUpload} />
              <Button variant="ghost" size="sm" onClick={reset} disabled={loading}>
                <RotateCcw className="h-4 w-4" /> {t("reset")}
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <FormField label={language === "zh" ? "DNA 序列" : "DNA sequence"}>
              <Textarea
                className="mono min-h-[220px] resize-y text-sm"
                placeholder={t("sequence.placeholder")}
                value={sequence}
                onChange={(e) => updateSequence(e.target.value)}
                spellCheck={false}
              />
            </FormField>

            <div className="flex flex-wrap gap-2">
              <Button onClick={handleAnalyze} disabled={loading || !sequence.trim()}>
                <Play className="h-4 w-4" /> {t("analyze")}
              </Button>
              <Button variant="outline" onClick={handleFilter} disabled={loading || !sequence.trim()}>
                <FileSearch className="h-4 w-4" /> {t("sequence.filterPreview")}
              </Button>
              <Button variant="outline" onClick={handleReverseComplement} disabled={loading || !sequence.trim()}>
                <Wand2 className="h-4 w-4" /> {t("sequence.reverseComplement")}
              </Button>
            </div>
          </CardContent>
        </Card>

        {filterPreview && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{t("sequence.filterPreview")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="grid grid-cols-3 gap-3 text-sm">
                <div>
                  <div className="text-xs text-muted-foreground">{language === "zh" ? "原始长度" : "Original"}</div>
                  <div className="font-semibold">{filterPreview.original_length}</div>
                </div>
                <div>
                  <div className="text-xs text-muted-foreground">{language === "zh" ? "过滤后" : "Filtered"}</div>
                  <div className="font-semibold">{filterPreview.filtered_length}</div>
                </div>
                <div>
                  <div className="text-xs text-muted-foreground">{language === "zh" ? "移除数" : "Removed"}</div>
                  <div className="font-semibold">{filterPreview.removed_count}</div>
                </div>
              </div>
              {filterPreview.removed_characters?.length > 0 && (
                <div className="text-xs text-muted-foreground">
                  {language === "zh" ? "移除字符" : "Removed characters"}: {filterPreview.removed_characters.join(" ")}
                </div>
              )}
              <Button size="sm" onClick={applyFilter}>{t("apply")}</Button>
            </CardContent>
          </Card>
        )}

        {rcOutput && (
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="text-base">{t("sequence.reverseComplement")}</CardTitle>
              <Button variant="ghost" size="sm" onClick={() => copyText(rcOutput)}>
                <Copy className="h-4 w-4" /> {t("copy")}
              </Button>
            </CardHeader>
            <CardContent>
              <div className="dna-sequence rounded-md border bg-muted/50 p-3 text-xs">{rcOutput}</div>
            </CardContent>
          </Card>
        )}
      </div>

      <div className="space-y-4">
        {status.message && (
          <StatusMessage type={status.type} onDismiss={() => setStatus({ type: "info", message: "" })}>
            {status.message}
          </StatusMessage>
        )}

        <Card>
          <CardHeader>
            <CardTitle className="text-base">{language === "zh" ? "序列指标" : "Sequence metrics"}</CardTitle>
          </CardHeader>
          <CardContent>
            <SequenceMetrics metrics={metrics} sequence={sequence} />
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
