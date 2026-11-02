import { parseFastaRecords, sanitizeSequence } from "@/shared/lib/sequence-utils"
import { useEffect, useRef, useState } from "react"
import { useForm, useWatch } from "react-hook-form"
import { useMutation } from "@tanstack/react-query"
import { RotateCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import FormField from "@/shared/components/forms/FormField"
import ContextHelp from "@/shared/components/feedback/ContextHelp"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { apiClient } from "@/shared/api/client"
import { useGenomes, useGenome, useJob } from "@/shared/api/hooks"
import { useCancelJob, isTerminalJobStatus } from "@/features/jobs/useJobHistory"
import { useRetryAfter } from "@/shared/hooks/useRetryAfter"
import { useT } from "@/shared/lib/i18n"

export default function OutwardDesignPage({ initialSequence = "", onSequenceChange }) {
  const t = useT()
  const retryAfter = useRetryAfter()
  const { register, control, handleSubmit, getValues, setValue } = useForm({ defaultValues: {
    source: "pasted", sequence: initialSequence, template_id: "", seqid: "", confirmed: false,
    operation: "delete", start: 0, end: 100, forward_window: 60, reverse_window: 60,
    forward_tail: "", reverse_tail: "", product_size_range: "", num_return: 3,
  } })
  const source = useWatch({ control, name: "source" })
  const templateId = useWatch({ control, name: "template_id" })
  const operation = useWatch({ control, name: "operation" })
  const genomes = useGenomes()
  const genome = useGenome(source === "template" ? templateId : null)
  const templateSeqids = Array.isArray(genome.data?.seqids) ? genome.data.seqids : []
  // The genome payload exposes only a whole-genome total_length, no per-seqid
  // lengths. A single-sequence genome is therefore its own circular template;
  // with several seqids the circle length stays unknown and the UI stays
  // permissive rather than guessing.
  const templateLength = templateSeqids.length === 1 && Number(genome.data?.total_length) > 0
    ? Number(genome.data.total_length)
    : null
  const [jobId, setJobId] = useState(null)
  const [inputError, setInputError] = useState(null)
  const [copyState, setCopyState] = useState(null)
  const [downloadUrl, setDownloadUrl] = useState(null)
  const controller = useRef(null)
  const submitting = useRef(false)
  const job = useJob(jobId)
  const cancel = useCancelJob()
  const mutation = useMutation({ mutationFn: ({ payload, signal }) => apiClient.post("/api/v1/cloning/outward-design/jobs", payload, { signal }) })
  // A failed status poll is not a running job. Treating it as terminal keeps
  // the form usable instead of disabling every control forever.
  const jobPollFailed = Boolean(job.isError)
  const running = mutation.isPending || Boolean(jobId && !jobPollFailed && !isTerminalJobStatus(job.data?.status))
  const report = job.data?.status === "completed" ? job.data.result : null
  const error = mutation.error?.message || (job.data?.status === "failed" ? job.data.error : null) || cancel.error?.message
  const resetCancel = cancel.reset
  const resetMutation = mutation.reset
  const fasta = report?.pairs?.flatMap((pair) => [
    `>pair_${pair.pair_id + 1}_forward\n${pair.forward.oligo}`,
    `>pair_${pair.pair_id + 1}_reverse\n${pair.reverse.oligo}`,
  ]).join("\n")
  useEffect(() => {
    if (initialSequence === getValues("sequence")) return
    controller.current?.abort()
    setValue("sequence", initialSequence)
    setValue("source", "pasted")
    setJobId(null)
    setCopyState(null)
    setInputError(null)
    resetCancel?.()
    resetMutation()
  }, [initialSequence, getValues, setValue, resetCancel, resetMutation])
  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => {
    if (!fasta) { setDownloadUrl(null); return }
    const url = URL.createObjectURL(new Blob([`${fasta}\n`], { type: "text/plain;charset=utf-8" }))
    setDownloadUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [fasta])
  async function run(values) {
    if (running || submitting.current || retryAfter.isBlocked()) return
    const records = values.source === "pasted" ? parseFastaRecords(values.sequence) : []
    if (records.length > 1) { setInputError(t("outward.oneRecord")); return }
    if (values.operation === "delete") {
      // Bound the delete interval to the real circle: an endpoint outside the
      // template can never be a valid 0-based half-open interval. When the
      // template length cannot be known from current data, stay permissive.
      const circleLength = values.source === "pasted"
        ? (records[0]?.sequence.length || sanitizeSequence(values.sequence).cleaned.length)
        : templateLength
      const start = Number(values.start)
      const end = Number(values.end)
      if (circleLength && (!Number.isInteger(start) || !Number.isInteger(end)
        || start < 0 || start >= circleLength || end < 0 || end > circleLength)) {
        setInputError(t("outward.deleteRangeExceedsTemplate", { length: circleLength }))
        return
      }
    }
    setInputError(null)
    submitting.current = true
    controller.current?.abort()
    const current = new AbortController()
    controller.current = current
    setJobId(null)
    setCopyState(null)
    resetCancel?.()
    const payload = {
      operation: values.operation, start: Number(values.start),
      ...(values.operation === "delete" ? { end: Number(values.end) } : {}),
      ...(values.source === "pasted" ? { sequence: records[0]?.sequence || values.sequence.replace(/\s/g, "") } : { template_id: values.template_id, ...(values.seqid ? { seqid: values.seqid } : {}) }),
      forward_window: Number(values.forward_window), reverse_window: Number(values.reverse_window),
      forward_tail: values.forward_tail, reverse_tail: values.reverse_tail,
      product_size_range: values.product_size_range, num_return: Number(values.num_return),
    }
    try {
      const result = await mutation.mutateAsync({ payload, signal: current.signal })
      if (!current.signal.aborted) setJobId(result.job_id)
    } catch (error) {
      retryAfter.deferRetry(error)
      // Mutation errors remain visible.
    }
    finally { submitting.current = false }
  }
  function changed() {
    if (running) return
    setJobId(null)
    setCopyState(null)
    setInputError(null)
    mutation.reset()
    resetCancel?.()
  }
  async function copy() {
    try { await navigator.clipboard.writeText(fasta); setCopyState("copied") }
    catch { setCopyState("failed") }
  }
  const templates = Array.isArray(genomes.data) ? genomes.data : genomes.data?.genomes || []
  const seqids = templateSeqids
  const endpointMax = templateLength ?? 499999
  const startMax = templateLength ? Math.max(0, templateLength - 1) : 499999
  const numeric = (name, min, max) => <Input id={`outward-${name}`} type="number" min={min} max={max} step="1" required {...register(name)} />
  return <div className="space-y-5 p-4 md:p-6">
    <h1 className="flex items-center gap-2 text-xl font-semibold"><RotateCw className="h-5 w-5 text-primary" />{t("outward.title")}</h1>
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,480px)_1fr]">
      <Card className="min-w-0"><CardHeader><CardTitle className="flex items-center justify-between text-base">{t("outward.input")}<ContextHelp helpId="outward-input" title={t("outward.title")}><p>{t("outward.help")}</p><p>{t("help.coordinateShort")}</p></ContextHelp></CardTitle></CardHeader>
        <CardContent><form onSubmit={handleSubmit(run)} onChange={changed} className="space-y-4">
          <fieldset disabled={running} className="min-w-0 space-y-4">
            <FormField label={t("outward.source")} htmlFor="outward-source"><select id="outward-source" className="h-10 w-full rounded-md border bg-background px-3 text-sm" {...register("source")}><option value="pasted">{t("outward.pasted")}</option><option value="template">{t("outward.saved")}</option></select></FormField>
            {source === "pasted" ? <FormField label={t("outward.sequence")} htmlFor="outward-sequence"><Textarea id="outward-sequence" className="min-h-40 font-mono text-sm" maxLength={600000} required {...register("sequence", { onChange: (event) => onSequenceChange?.(event.target.value) })} /></FormField> : <>
              <FormField label={t("outward.saved")} htmlFor="outward-template"><select id="outward-template" required className="h-10 w-full rounded-md border bg-background px-3 text-sm" {...register("template_id")}><option value="">{t("outward.choose")}</option>{templates.map((item) => <option key={item.genome_id} value={item.genome_id}>{item.display_name || item.name || item.filename || item.genome_id} · {item.genome_id.slice(0, 8)}</option>)}</select></FormField>
              <FormField label={t("outward.seqid")} htmlFor="outward-seqid"><select id="outward-seqid" required={seqids.length > 1} className="h-10 w-full rounded-md border bg-background px-3 text-sm" {...register("seqid")}><option value="">{t("outward.choose")}</option>{seqids.map((id) => <option key={id} value={id}>{id}</option>)}</select></FormField>
              {(genomes.error || genome.error) && <StatusMessage type="error">{(genomes.error || genome.error).message}</StatusMessage>}
            </>}
            <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" required {...register("confirmed")} />{t("outward.confirm")}</label>
            <FormField label={t("outward.operation")} htmlFor="outward-operation"><select id="outward-operation" className="h-10 w-full rounded-md border bg-background px-3 text-sm" {...register("operation")}><option value="delete">{t("outward.delete")}</option><option value="linearize">{t("outward.linearize")}</option></select></FormField>
            <div className="grid grid-cols-2 gap-3"><FormField label={t("outward.start")} htmlFor="outward-start">{numeric("start", 0, startMax)}</FormField>{operation === "delete" && <FormField label={t("outward.end")} htmlFor="outward-end">{numeric("end", 0, endpointMax)}</FormField>}</div>
            <p className="text-xs text-muted-foreground">0-based · [start, end)</p>
            <div className="grid grid-cols-2 gap-3"><FormField label={t("outward.forwardWindow")} htmlFor="outward-forward_window">{numeric("forward_window", 20, 5000)}</FormField><FormField label={t("outward.reverseWindow")} htmlFor="outward-reverse_window">{numeric("reverse_window", 20, 5000)}</FormField></div>
            <details><summary className="min-h-11 cursor-pointer py-2 text-sm">{t("outward.options")}</summary><div className="space-y-3 pt-2">
              {["forward_tail", "reverse_tail", "product_size_range"].map((name) => <FormField key={name} label={t(`outward.${name}`)} htmlFor={`outward-${name}`}><Input id={`outward-${name}`} maxLength={name === "product_size_range" ? 64 : 200} placeholder={name === "product_size_range" ? "400-600" : "ACGT…"} {...register(name)} /></FormField>)}
              <FormField label={t("outward.count")} htmlFor="outward-num_return">{numeric("num_return", 1, 10)}</FormField>
            </div></details>
            <Button type="submit" disabled={retryAfter.remainingSeconds > 0}>{t("outward.run")}</Button>
          </fieldset>
          {retryAfter.remainingSeconds > 0 && <p role="status" className="text-sm text-muted-foreground">{t("jobs.retryAfter", { count: retryAfter.remainingSeconds })}</p>}
          {running && <div className="flex items-center gap-3"><span role="status" className="text-sm">{t("outward.running")}</span>{jobId && <Button type="button" variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate(jobId)}>{t("cancel")}</Button>}</div>}
        </form></CardContent>
      </Card>
      <Card className="min-w-0"><CardHeader><CardTitle className="text-base">{t("outward.results")}</CardTitle></CardHeader><CardContent className="space-y-4">
        {inputError && <StatusMessage type="error">{inputError}</StatusMessage>}
        {error && <StatusMessage type="error">{error}</StatusMessage>}
        {jobPollFailed && <StatusMessage type="error">
          <p>{t("job.pollFailed")}</p>
          <Button type="button" size="sm" variant="outline" className="mt-2" onClick={() => job.refetch()}>{t("job.retryPoll")}</Button>
        </StatusMessage>}
        {job.data && ["cancelled", "interrupted"].includes(job.data.status) && <StatusMessage type="warning">{t(`outward.${job.data.status}`)}</StatusMessage>}
        {!report && !running && !error && !jobPollFailed && <p className="text-sm text-muted-foreground">{t("outward.empty")}</p>}
        {report && <>
          <p className="text-sm">{t("outward.retained")}: {report.transformation.retained_length} bp · {report.coordinate_system}</p>
          <StatusMessage type="warning">{t("outward.evidence")}</StatusMessage>
          {report.warnings?.map((warning, index) => <StatusMessage type="warning" key={index}>{warning}</StatusMessage>)}
          {report.pairs.length === 0 && <p role="status">{t("outward.noPairs")}</p>}
          {report.pairs.map((pair) => <div key={pair.pair_id} className="min-w-0 space-y-3 rounded-lg border p-3">
            <p className="text-sm font-medium">#{pair.pair_id + 1} · {pair.amplicon_length} bp · {t(pair.covers_whole_backbone ? "outward.full" : "outward.partial")}</p>
            {["forward", "reverse"].map((side) => <div key={side} className="space-y-1 text-xs"><p className="font-medium">{t(`outward.${side}`)} · Tm {pair[side].tm.toFixed(1)} °C · GC {pair[side].gc_percent.toFixed(1)}%</p><code className="block break-all rounded bg-muted p-2 text-sm">{pair[side].oligo}</code><p>{t("outward.binding")}: [{pair[side].backbone_start}, {pair[side].backbone_end})</p></div>)}
            <details><summary className="min-h-11 cursor-pointer py-2 text-xs">{t("outward.mapping")}</summary><pre className="overflow-x-auto text-xs">{JSON.stringify({ amplicon: pair.amplicon_segments, forward: pair.forward.original_segments, reverse: pair.reverse.original_segments }, null, 2)}</pre></details>
          </div>)}
          {fasta && <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" onClick={copy}>{t(copyState === "copied" ? "copied" : "copy")}</Button>{downloadUrl && <Button variant="outline" asChild><a href={downloadUrl} download="outward-primers.fasta">{t("download")} FASTA</a></Button>}</div>}
          {copyState === "failed" && <StatusMessage type="error">{t("geneCds.copyFailed")}</StatusMessage>}
        </>}
      </CardContent></Card>
    </div>
  </div>
}
