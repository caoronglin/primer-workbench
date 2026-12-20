import { useEffect, useState } from "react"
import { FlaskConical, Play, AlertTriangle, Info, Loader2, Database } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Select } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import NumberRangeInput from "@/shared/components/forms/NumberRangeInput"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import AlertDialog from "@/shared/components/feedback/AlertDialog"
import { useT } from "@/shared/lib/i18n"
import { useMethylationDesign, useGenomes, useGenome, useGenomeRegion } from "@/shared/api/hooks"
import { validateSequenceText } from "@/shared/lib/sequence-utils"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"

// NumberRangeInput stores a slot-positional value: clearing a slot leaves it in
// place as an empty segment ("-20-27" = min unset, opt 20, max 27). Split by
// position and return `undefined` for an unset slot so `?? fallback` applies to
// that slot alone; compacting the array first would slide opt into min and max
// into opt and silently rewrite the Primer3 parameters (W2 review finding #11;
// see the contract comment in shared/components/forms/NumberRangeInput.jsx).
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

function parsePair(value, fallback) {
  const slots = splitRangeSlots(value)
  return [slots[0] ?? fallback[0], slots[1] ?? fallback[1]]
}

function parseTriple(value, fallback) {
  const slots = splitRangeSlots(value)
  return [slots[0] ?? fallback[0], slots[1] ?? fallback[1], slots[2] ?? fallback[2]]
}

function parseRegion(value) {
  const parts = String(value || "").split(/[-,，\s]+/).filter(Boolean).map(Number)
  if (parts.length < 2 || parts.some(Number.isNaN) || parts[0] < 0 || parts[1] < 1) return null
  return { start: parts[0], length: parts[1] }
}

function ContextLine({ context, side, t }) {
  const data = context?.[side]
  if (!data) return null
  return (
    <div className="text-[11px] leading-relaxed text-muted-foreground">
      <span className="font-medium text-foreground">{side === "left" ? "F" : "R"}</span>
      {" · "}{t("methylation.cpgSites")}: {data.cpg_sites?.length ? data.cpg_sites.join(", ") : "—"}
      {" · "}{t("methylation.nonCpgC")}: {data.non_cpg_c_count ?? 0}
      {data.three_prime_cpg && <span className="ml-1 text-primary">· {t("methylation.threePrimeMatch")}</span>}
    </div>
  )
}

function PairCard({ pair, t, label }) {
  return (
    <div className="rounded-md border bg-background p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold">
          {label}
          <Badge variant="outline">{pair.product_size} bp</Badge>
        </div>
        <span className="text-xs text-muted-foreground">Tm {Number(pair.left_tm).toFixed(1)} / {Number(pair.right_tm).toFixed(1)}°C</span>
      </div>
      <div className="space-y-1 font-mono text-xs break-all">
        <div><span className="text-muted-foreground">F: </span>{pair.left_seq}</div>
        <div><span className="text-muted-foreground">R: </span>{pair.right_seq}</div>
      </div>
      <div className="mt-2 space-y-0.5 border-t pt-2">
        <ContextLine context={pair.methylation_context} side="left" t={t} />
        <ContextLine context={pair.methylation_context} side="right" t={t} />
      </div>
    </div>
  )
}

function ToggleText({ checked, t }) {
  return <span className="text-xs text-muted-foreground">{checked ? t("common.enabled") : t("common.disabled")}</span>
}

const METHYLATION_DRAFT_DEFAULTS = { sequence: "", mode: "bsp", targetRegion: "", referenceGenomeId: "", referenceSeqid: "", referencePosition: 5000, referenceUpstream: 500, referenceDownstream: 500, autoCpgIsland: true, cpgWindowSize: 200, cpgWindowShift: 1, cpgMinGc: 50, cpgMinObsExp: 0.6, maxIslands: 5, numReturn: 3, primerSize: "18-20-27", primerTm: "56-60-64", primerGc: "30-70", productSize: "80-400", mspDistance: 3, mspTmDifference: 5, allowRelaxed: false }

export default function MethylationDesignPage({ initialSequence = "", onSequenceChange }) {
  const t = useT()
  const mutation = useMethylationDesign()
  const referenceMutation = useGenomeRegion()
  const { data: genomes = [] } = useGenomes()
  const [draft, setDraft] = useDebouncedStorage("primer3-methylation-draft-v1", METHYLATION_DRAFT_DEFAULTS)
  const [sequence, setSequence] = useState(() => initialSequence || draft.sequence || "")
  const [mode, setMode] = useState(() => draft.mode || "bsp")
  const [targetRegion, setTargetRegion] = useState(() => draft.targetRegion || "")
  const [referenceGenomeId, setReferenceGenomeId] = useState(() => draft.referenceGenomeId || "")
  const [referenceSeqid, setReferenceSeqid] = useState(() => draft.referenceSeqid || "")
  const [referencePosition, setReferencePosition] = useState(() => draft.referencePosition ?? 5000)
  const [referenceUpstream, setReferenceUpstream] = useState(() => draft.referenceUpstream ?? 500)
  const [referenceDownstream, setReferenceDownstream] = useState(() => draft.referenceDownstream ?? 500)
  const { data: referenceGenome } = useGenome(referenceGenomeId)
  const indexedGenomes = genomes.filter((genome) => genome.indexed !== false)
  useEffect(() => {
    const firstSeqid = referenceGenome?.seqids?.[0]
    if (firstSeqid && (!referenceSeqid || !referenceGenome.seqids.includes(referenceSeqid))) setReferenceSeqid(firstSeqid)
  }, [referenceGenome, referenceSeqid])
  const [autoCpgIsland, setAutoCpgIsland] = useState(() => draft.autoCpgIsland ?? true)
  const [cpgWindowSize, setCpgWindowSize] = useState(() => draft.cpgWindowSize ?? 200)
  const [cpgWindowShift, setCpgWindowShift] = useState(() => draft.cpgWindowShift ?? 1)
  const [cpgMinGc, setCpgMinGc] = useState(() => draft.cpgMinGc ?? 50)
  const [cpgMinObsExp, setCpgMinObsExp] = useState(() => draft.cpgMinObsExp ?? 0.6)
  const [maxIslands, setMaxIslands] = useState(() => draft.maxIslands ?? 5)
  const [numReturn, setNumReturn] = useState(() => draft.numReturn ?? 3)
  const [primerSize, setPrimerSize] = useState(() => draft.primerSize || "18-20-27")
  const [primerTm, setPrimerTm] = useState(() => draft.primerTm || "56-60-64")
  const [primerGc, setPrimerGc] = useState(() => draft.primerGc || "30-70")
  const [productSize, setProductSize] = useState(() => draft.productSize || "80-400")
  const [mspDistance, setMspDistance] = useState(() => draft.mspDistance ?? 3)
  const [mspTmDifference, setMspTmDifference] = useState(() => draft.mspTmDifference ?? 5)
  const [allowRelaxed, setAllowRelaxed] = useState(() => Boolean(draft.allowRelaxed))

  useEffect(() => {
    setDraft({ sequence, mode, targetRegion, referenceGenomeId, referenceSeqid, referencePosition, referenceUpstream, referenceDownstream, autoCpgIsland, cpgWindowSize, cpgWindowShift, cpgMinGc, cpgMinObsExp, maxIslands, numReturn, primerSize, primerTm, primerGc, productSize, mspDistance, mspTmDifference, allowRelaxed })
  }, [sequence, mode, targetRegion, referenceGenomeId, referenceSeqid, referencePosition, referenceUpstream, referenceDownstream, autoCpgIsland, cpgWindowSize, cpgWindowShift, cpgMinGc, cpgMinObsExp, maxIslands, numReturn, primerSize, primerTm, primerGc, productSize, mspDistance, mspTmDifference, allowRelaxed, setDraft])
  const [status, setStatus] = useState(null)

  useEffect(() => {
    if (initialSequence && initialSequence !== sequence) setSequence(initialSequence)
  }, [initialSequence, sequence])

  function updateSequence(value) {
    setSequence(value)
    onSequenceChange?.(value)
  }

  async function extractReferenceSequence() {
    if (!referenceGenomeId || !referenceSeqid) {
      setStatus({ type: "error", message: t("methylation.referenceRequired") })
      return
    }
    try {
      const data = await referenceMutation.mutateAsync({
        genomeId: referenceGenomeId,
        seqid: referenceSeqid,
        position: Number(referencePosition) || 1,
        upstream: Number(referenceUpstream) || 0,
        downstream: Number(referenceDownstream) || 0,
      })
      updateSequence(data.sequence || "")
      setStatus({ type: "success", message: t("methylation.referenceLoaded") })
    } catch (error) {
      setStatus({ type: "error", message: error.message || t("methylation.referenceError") })
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const validation = validateSequenceText(sequence)
    if (!validation.ok) {
      setStatus({ type: "error", message: t("methylation.invalidSequence") })
      return
    }
    const [primerMin, primerOpt, primerMax] = parseTriple(primerSize, [18, 20, 27])
    const [tmMin, tmOpt, tmMax] = parseTriple(primerTm, [56, 60, 64])
    const [gcMin, gcMax] = parsePair(primerGc, [30, 70])
    const [productMin, productMax] = parsePair(productSize, [80, 400])
    setStatus(null)
    try {
      const result = await mutation.mutateAsync({
        sequence: validation.sequence,
        mode,
        target_region: parseRegion(targetRegion),
        auto_cpg_island: autoCpgIsland,
        cpg_window_size: Number(cpgWindowSize) || 200,
        cpg_window_shift: Number(cpgWindowShift) || 1,
        cpg_min_gc: Number(cpgMinGc),
        cpg_min_obs_exp: Number(cpgMinObsExp),
        max_islands: Number(maxIslands) || 5,
        num_return: Number(numReturn) || 3,
        primer_size_min: primerMin,
        primer_size_opt: primerOpt,
        primer_size_max: primerMax,
        primer_tm_min: tmMin,
        primer_tm_opt: tmOpt,
        primer_tm_max: tmMax,
        primer_gc_min: gcMin,
        primer_gc_max: gcMax,
        product_size_range: [productMin, productMax],
        msp_max_3prime_distance: Number(mspDistance) || 3,
        msp_max_product_tm_difference: Number(mspTmDifference) || 5,
        allow_relaxed_msp_matching: allowRelaxed,
      })
      setStatus({ type: result.status === "ok" ? "success" : "warning", message: result.status === "ok" ? t("methylation.designSuccess") : t("methylation.noPrimers") })
    } catch (error) {
      setStatus({ type: "error", message: error.message || String(error) })
    }
  }

  const result = mutation.data
  const isMsp = mode === "msp"

  return (
    <div className="page-shell space-y-4">
      <Card className="border-primary/40 bg-primary/5 shadow-sm">
        <CardContent className="space-y-3 p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="gap-1 bg-primary text-primary-foreground"><FlaskConical className="h-3.5 w-3.5" />{t("methylation.experimentalBadge")}</Badge>
            <span className="text-sm font-semibold">{t("methylation.title")}</span>
          </div>
          <p className="text-sm leading-relaxed text-foreground">{t("methylation.intro")}</p>
          <p className="text-xs leading-relaxed text-muted-foreground"><span className="font-semibold text-foreground">{t("methylation.sourceLabel")}</span> {t("methylation.citation")}</p>
          <p className="flex items-start gap-2 text-xs leading-relaxed text-muted-foreground"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />{t("methylation.experimentalLimit")}</p>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,460px)_1fr]">
        <div className="min-w-0 space-y-4">
          <Card>
            <CardHeader><CardTitle className="text-base">{t("methylation.inputTitle")}</CardTitle></CardHeader>
            <CardContent>
              <form onSubmit={handleSubmit} className="space-y-4">
                <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-foreground"><Database className="h-3.5 w-3.5 text-primary" />{t("methylation.referenceTitle")}</div>
                  <p className="text-[11px] leading-relaxed text-muted-foreground">{t("methylation.referenceHint")}</p>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <FormField label={t("methylation.referenceGenome")} htmlFor="methylation-reference-genome">
                      <Select id="methylation-reference-genome" value={referenceGenomeId} onChange={(event) => { setReferenceGenomeId(event.target.value); setReferenceSeqid("") }} disabled={indexedGenomes.length === 0}>
                        <option value="">{indexedGenomes.length ? t("methylation.referenceGenomePlaceholder") : t("methylation.referenceNoGenomes")}</option>
                        {indexedGenomes.map((genome) => <option key={genome.genome_id} value={genome.genome_id}>{genome.name || genome.genome_id}</option>)}
                      </Select>
                    </FormField>
                    <FormField label={t("methylation.referenceSeqid")} htmlFor="methylation-reference-seqid">
                      <Select id="methylation-reference-seqid" value={referenceSeqid} onChange={(event) => setReferenceSeqid(event.target.value)} disabled={!referenceGenome?.seqids?.length}>
                        <option value="">{t("methylation.referenceSeqidPlaceholder")}</option>
                        {(referenceGenome?.seqids || []).map((seqid) => <option key={seqid} value={seqid}>{seqid}</option>)}
                      </Select>
                    </FormField>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <FormField label={t("methylation.referencePosition")} htmlFor="methylation-reference-position"><Input id="methylation-reference-position" type="number" min={1} value={referencePosition} onChange={(event) => setReferencePosition(event.target.value)} /></FormField>
                    <FormField label={t("methylation.referenceUpstream")} htmlFor="methylation-reference-upstream"><Input id="methylation-reference-upstream" type="number" min={0} value={referenceUpstream} onChange={(event) => setReferenceUpstream(event.target.value)} /></FormField>
                    <FormField label={t("methylation.referenceDownstream")} htmlFor="methylation-reference-downstream"><Input id="methylation-reference-downstream" type="number" min={0} value={referenceDownstream} onChange={(event) => setReferenceDownstream(event.target.value)} /></FormField>
                  </div>
                  <Button type="button" variant="outline" className="w-full gap-2" onClick={extractReferenceSequence} disabled={referenceMutation.isPending || !referenceGenomeId || !referenceSeqid}>
                    {referenceMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Database className="h-4 w-4" />}
                    {referenceMutation.isPending ? t("methylation.referenceExtracting") : t("methylation.referenceExtract")}
                  </Button>
                </div>

                <FormField label={t("methylation.sequence")} hint={t("methylation.sequenceHint")} htmlFor="methylation-sequence">
                  <Textarea id="methylation-sequence" className="mono min-h-[180px] text-xs" value={sequence} onChange={(event) => updateSequence(event.target.value)} placeholder=">promoter\nACGT..." spellCheck={false} />
                </FormField>

                <div className="grid gap-3 sm:grid-cols-2">
                  <FormField label={t("methylation.mode")} hint={isMsp ? t("methylation.mspHint") : t("methylation.bspHint")} htmlFor="methylation-mode">
                    <Select id="methylation-mode" value={mode} onChange={(event) => setMode(event.target.value)}>
                      <option value="bsp">{t("methylation.modeBsp")}</option>
                      <option value="msp">{t("methylation.modeMsp")}</option>
                    </Select>
                  </FormField>
                  <FormField label={t("methylation.targetRegion")} hint={t("methylation.targetHint")} htmlFor="methylation-target-region">
                    <Input id="methylation-target-region" value={targetRegion} onChange={(event) => setTargetRegion(event.target.value)} placeholder="e.g. 240,30" />
                  </FormField>
                </div>

                <div className="rounded-md border bg-muted/20 p-3 space-y-3">
                  <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("methylation.cpgTitle")}</div>
                  <FormField label={t("methylation.autoCpgIsland")} hint={t("methylation.autoCpgHint")} htmlFor="methylation-auto-cpg">
                    <div className="flex items-center gap-2"><Switch id="methylation-auto-cpg" checked={autoCpgIsland} onCheckedChange={setAutoCpgIsland} /><ToggleText checked={autoCpgIsland} t={t} /></div>
                  </FormField>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <FormField label={t("methylation.windowSize")} htmlFor="methylation-window-size"><Input id="methylation-window-size" type="number" min={50} value={cpgWindowSize} onChange={(event) => setCpgWindowSize(event.target.value)} /></FormField>
                    <FormField label={t("methylation.windowShift")} htmlFor="methylation-window-shift"><Input id="methylation-window-shift" type="number" min={1} value={cpgWindowShift} onChange={(event) => setCpgWindowShift(event.target.value)} /></FormField>
                    <FormField label={t("methylation.minGc")} htmlFor="methylation-min-gc"><Input id="methylation-min-gc" type="number" min={0} max={100} step="any" value={cpgMinGc} onChange={(event) => setCpgMinGc(event.target.value)} /></FormField>
                    <FormField label={t("methylation.minObsExp")} htmlFor="methylation-min-obsexp"><Input id="methylation-min-obsexp" type="number" min={0} step="any" value={cpgMinObsExp} onChange={(event) => setCpgMinObsExp(event.target.value)} /></FormField>
                    <FormField label={t("methylation.maxIslands")} htmlFor="methylation-max-islands"><Input id="methylation-max-islands" type="number" min={1} max={50} value={maxIslands} onChange={(event) => setMaxIslands(event.target.value)} /></FormField>
                  </div>
                </div>

                <div className="rounded-md border bg-muted/20 p-3 space-y-3">
                  <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("methylation.primerTitle")}</div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <FormField label={t("design.numReturn")} htmlFor="methylation-num-return"><Input id="methylation-num-return" type="number" min={1} max={100} value={numReturn} onChange={(event) => setNumReturn(event.target.value)} /></FormField>
                    <FormField label={t("design.productSize")} hint={t("design.productSizeHint")} labelId="methylation-product-size-label"><NumberRangeInput pair labelId="methylation-product-size-label" value={productSize} onChange={setProductSize} min={40} max={1000000} /></FormField>
                    <FormField label={t("design.primerSize")} labelId="methylation-primer-size-label"><NumberRangeInput labelId="methylation-primer-size-label" value={primerSize} onChange={setPrimerSize} min={10} max={50} /></FormField>
                    <FormField label={t("design.primerTm")} labelId="methylation-primer-tm-label"><NumberRangeInput labelId="methylation-primer-tm-label" value={primerTm} onChange={setPrimerTm} min={30} max={80} step={0.5} /></FormField>
                    <FormField label={t("design.primerGc")} labelId="methylation-primer-gc-label"><NumberRangeInput pair labelId="methylation-primer-gc-label" value={primerGc} onChange={setPrimerGc} min={0} max={100} /></FormField>
                  </div>
                </div>

                {isMsp && (
                  <div className="rounded-md border border-warning/50 bg-warning/5 p-3 space-y-3">
                    <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("methylation.mspTitle")}</div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <FormField label={t("methylation.msp3primeDistance")} hint={t("methylation.msp3primeHint")} htmlFor="methylation-msp-distance"><Input id="methylation-msp-distance" type="number" min={1} max={20} value={mspDistance} onChange={(event) => setMspDistance(event.target.value)} /></FormField>
                      <FormField label={t("methylation.mspTmDifference")} hint={t("methylation.mspTmHint")} htmlFor="methylation-msp-tm-difference"><Input id="methylation-msp-tm-difference" type="number" min={0} max={30} step="any" value={mspTmDifference} onChange={(event) => setMspTmDifference(event.target.value)} /></FormField>
                    </div>
                    <FormField label={t("methylation.relaxedMatching")} hint={t("methylation.relaxedHint")} htmlFor="methylation-relaxed-matching">
                      <div className="flex items-center gap-2"><Switch id="methylation-relaxed-matching" checked={allowRelaxed} onCheckedChange={setAllowRelaxed} /><ToggleText checked={allowRelaxed} t={t} /></div>
                    </FormField>
                  </div>
                )}

                <Button type="submit" className="w-full gap-2" disabled={mutation.isPending || !sequence.trim()}>
                  {mutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
                  {mutation.isPending ? t("methylation.designing") : t("methylation.run")}
                </Button>
              </form>
              {status && status.type !== "error" && <div className="mt-4"><StatusMessage type={status.type}>{status.message}</StatusMessage></div>}
              <AlertDialog open={status?.type === "error"} title={t("status.error")} description={status?.message || ""} onClose={() => setStatus(null)} />
              {mutation.isError && <div className="mt-4 rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{mutation.error?.message || t("methylation.requestError")}</div>}
            </CardContent>
          </Card>
        </div>

        <Card className="min-w-0">
          <CardHeader><CardTitle className="flex items-center gap-2 text-base"><FlaskConical className="h-4 w-4 text-primary" />{t("methylation.resultsTitle")}</CardTitle></CardHeader>
          <CardContent className="space-y-4 pt-6">
            {!result && <div className="flex min-h-[260px] items-center justify-center text-center text-sm text-muted-foreground">{t("methylation.emptyResults")}</div>}
            {result && (
              <>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <div className="rounded-md border bg-muted/20 p-2"><div className="text-[10px] text-muted-foreground">{t("sequence.length")}</div><div className="font-mono font-semibold">{result.sequence_length} bp</div></div>
                  <div className="rounded-md border bg-muted/20 p-2"><div className="text-[10px] text-muted-foreground">{t("methylation.cpgCount")}</div><div className="font-mono font-semibold">{result.cpg_count}</div></div>
                  <div className="rounded-md border bg-muted/20 p-2"><div className="text-[10px] text-muted-foreground">{t("methylation.islandCount")}</div><div className="font-mono font-semibold">{result.islands?.length || 0}</div></div>
                  <div className="rounded-md border bg-muted/20 p-2"><div className="text-[10px] text-muted-foreground">{t("methylation.candidateCount")}</div><div className="font-mono font-semibold">{result.mode === "msp" ? result.msp_pair_sets?.length || 0 : result.pairs?.length || 0}</div></div>
                </div>

                {result.conversion && <div className="rounded-md border bg-primary/5 p-3 text-xs leading-relaxed"><div className="mb-1 font-semibold">{t("methylation.conversionTitle")}</div><div>{t("methylation.conversionSummary", { methylated: result.conversion.methylated_cpg_preserved, methylatedConverted: result.conversion.methylated_c_to_t, unmethylatedConverted: result.conversion.unmethylated_c_to_t })}</div></div>}
                {result.islands?.length > 0 && <div className="rounded-md border p-3"><div className="mb-2 text-sm font-semibold">{t("methylation.islandsTitle")}</div><div className="flex flex-wrap gap-2">{result.islands.map((island) => <Badge key={island.start} variant="outline">{island.start},{island.length} · GC {island.gc_percent}% · Obs/Exp {island.obs_exp}</Badge>)}</div></div>}
                {result.warnings?.length > 0 && <div className="space-y-2 rounded-md border border-warning/40 bg-warning/5 p-3 text-xs"><div className="flex items-center gap-2 font-semibold"><AlertTriangle className="h-3.5 w-3.5 text-warning" />{t("methylation.warnings")}</div>{result.warnings.map((warning) => <div key={warning} className="text-muted-foreground">{warning}</div>)}</div>}

                {result.mode === "bsp" && result.pairs?.length > 0 && <div className="space-y-2"><div className="text-sm font-semibold">{t("methylation.bspPairs")}</div>{result.pairs.map((pair) => <PairCard key={pair.pair_id} pair={pair} t={t} label={t("methylation.bspPair")} />)}</div>}
                {result.mode === "msp" && result.msp_pair_sets?.length > 0 && <div className="space-y-3"><div className="text-sm font-semibold">{t("methylation.mspPairs")}</div>{result.msp_pair_sets.map((item) => <div key={item.pair_id} className="space-y-2 rounded-md border p-3"><div className="flex flex-wrap items-center justify-between gap-2 text-xs"><span className="font-semibold">#{item.pair_id + 1} · {t("methylation.sharedSites")}: {item.shared_site_count}</span><Badge variant={item.matched_exactly ? "success" : "warning"}>{item.matched_exactly ? t("methylation.exactMatch") : t("methylation.relaxedMatch")}</Badge><span className="text-muted-foreground">ΔTm {item.product_tm_difference}°C</span></div><div className="grid gap-2 xl:grid-cols-2"><PairCard pair={item.m_pair} t={t} label={t("methylation.mPair")} /><PairCard pair={item.u_pair} t={t} label={t("methylation.uPair")} /></div></div>)}</div>}
                {result.status === "no_primers" && <div className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning/5 p-3 text-sm text-muted-foreground"><AlertTriangle className="h-4 w-4 text-warning" />{result.message || t("methylation.noPrimers")}</div>}
                {result.notes?.length > 0 && <details className="rounded-md border p-3 text-xs"><summary className="cursor-pointer font-semibold">{t("methylation.notesTitle")}</summary><ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">{result.notes.map((note) => <li key={note}>{note}</li>)}</ul></details>}
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
