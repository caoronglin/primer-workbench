import ContextHelp from "@/shared/components/feedback/ContextHelp"
import { useMemo, useState } from "react"
import { Loader2, Play, Scissors, AlertTriangle, Info } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Select } from "@/components/ui/select"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useT } from "@/shared/lib/i18n"
import { cn } from "@/lib/utils"
import { useCloningDigest, useCloningEnzymes, useGenomes, useGenome } from "@/shared/api/hooks"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"

const DEFAULT_ENZYMES = ["EcoRI", "BamHI", "HindIII", "KpnI", "PstI", "XhoI", "SmaI", "SalI"]
const DRAFT_DEFAULTS = {
  source: "pasted",
  sequence: "",
  templateId: "",
  seqid: "",
  topology: "linear",
  enzymes: DEFAULT_ENZYMES,
  search: "",
}

/**
 * Capability labels. The backend decides which enzymes may present confirmed
 * cut coordinates; this table only names that verdict, so the UI can never
 * imply a verified digest for an enzyme the library does not support.
 */
const CAPABILITY_VARIANT = {
  supported: "success",
  unverified_type_ijs: "warning",
  unavailable_uncharacterised: "outline",
  unverified_geometry: "destructive",
}

// The enzyme list is a `<label>` per row, so the verdict chip is a span: a
// block element there would break the checkbox's accessible name.
const CAPABILITY_CLASS = {
  supported: "border-transparent bg-[color-mix(in_srgb,var(--success)_15%,transparent)] text-[color:var(--success)]",
  unverified_type_ijs: "border-transparent bg-[color-mix(in_srgb,var(--warn)_15%,transparent)] text-[color:var(--warn)]",
  unavailable_uncharacterised: "border-border text-muted-foreground",
  unverified_geometry: "border-transparent bg-[color-mix(in_srgb,var(--danger)_12%,transparent)] text-[color:var(--danger)]",
}

function overhangLabel(enzyme, t) {
  if (!enzyme.overhang) return t("cloning.overhangBlunt")
  const template =
    enzyme.overhang < 0 ? "cloning.overhangFive" : "cloning.overhangThree"
  return t(template, { n: Math.abs(enzyme.overhang) })
}

function capabilityLabel(enzyme, t) {
  switch (enzyme.capability) {
    case "supported":
      return t("cloning.capabilitySupported")
    case "unverified_type_ijs":
      return t("cloning.capabilityTypeIjs")
    case "unavailable_uncharacterised":
      return t("cloning.capabilityUncharacterised")
    default:
      return t("cloning.capabilityUnverified")
  }
}

function EnzymeRow({ enzyme, t }) {
  const plan = enzyme.fragment_plan
  return (
    <div className="rounded-md border bg-background p-3" data-testid="cloning-enzyme-result">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-sm font-semibold">{enzyme.name}</span>
          <span className="font-mono text-xs text-muted-foreground">{enzyme.site}</span>
          {enzyme.elucidate && (
            <span className="font-mono text-xs text-muted-foreground">{enzyme.elucidate}</span>
          )}
        </div>
        <Badge variant={CAPABILITY_VARIANT[enzyme.capability] || "outline"}>
          {capabilityLabel(enzyme, t)}
        </Badge>
      </div>
      <div className="text-xs text-muted-foreground">
        {t("cloning.overhang")}: {overhangLabel(enzyme, t)}
        {enzyme.overhang_sequence ? ` · ${enzyme.overhang_sequence}` : ""}
      </div>
      {enzyme.cut_count === 0 ? (
        <div className="mt-2 text-xs text-muted-foreground">
          {enzyme.capability === "supported" ? t("cloning.noSite") : capabilityLabel(enzyme, t)}
        </div>
      ) : (
        <div className="mt-2 space-y-1 text-xs">
          <div>
            {enzyme.unique_site
              ? t("cloning.uniqueSite")
              : t("cloning.cutCount", { count: enzyme.cut_count })}
          </div>
          <div className="font-mono">
            {t("cloning.cuts")}:{" "}
            {enzyme.cuts
              .map(
                (cut) =>
                  `${cut.recognition_start}–${cut.recognition_end} ${t(
                    cut.orientation === "forward" ? "cloning.forward" : "cloning.reverse",
                  )} top ${cut.top_strand_cut} / bottom ${cut.bottom_strand_cut}`,
              )
              .join("  ·  ")}
          </div>
          <div>
            {t("cloning.fragments")}: {enzyme.fragments.map((fragment) => fragment.length).join(" + ")} bp
            {" = "}
            {plan?.lengths_sum} bp
          </div>
        </div>
      )}
      {enzyme.messages?.map((message) => (
        <div key={message} className="mt-2 flex items-start gap-1 text-xs text-warning">
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{message}</span>
        </div>
      ))}
    </div>
  )
}

export default function CloningCheckPage() {
  const t = useT()
  const digest = useCloningDigest()
  const { data: catalogue, isLoading: catalogueLoading } = useCloningEnzymes()
  const { data: genomes = [] } = useGenomes()
  const [draft, setDraft] = useDebouncedStorage("primer3-cloning-draft-v1", DRAFT_DEFAULTS)
  const [source, setSource] = useState(() => draft.source || "pasted")
  const [sequence, setSequence] = useState(() => draft.sequence || "")
  const [templateId, setTemplateId] = useState(() => draft.templateId || "")
  const [seqid, setSeqid] = useState(() => draft.seqid || "")
  const [topology, setTopology] = useState(() => draft.topology || "linear")
  const [selected, setSelected] = useState(() => draft.enzymes || DEFAULT_ENZYMES)
  const [search, setSearch] = useState("")
  const { data: template } = useGenome(source === "template" ? templateId : "")

  const engine = catalogue?.engine
  const enzymes = useMemo(() => catalogue?.enzymes || [], [catalogue])
  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase()
    if (!needle) return enzymes
    return enzymes.filter(
      (enzyme) =>
        enzyme.name.toLowerCase().includes(needle) ||
        enzyme.site.toLowerCase().includes(needle),
    )
  }, [enzymes, search])

  const selectedSet = new Set(selected)
  const result = digest.data
  const engineUnavailable = engine && engine.available === false
  const canRun =
    !engineUnavailable && selected.length > 0 && (source === "pasted" ? !!sequence.trim() : !!templateId)

  function update(patch) {
    setDraft((previous) => ({ ...previous, ...patch }))
  }

  function toggleEnzyme(name) {
    const next = selectedSet.has(name)
      ? selected.filter((item) => item !== name)
      : [...selected, name]
    setSelected(next)
    update({ enzymes: next })
  }

  function run() {
    const payload = { topology, enzymes: selected }
    if (source === "pasted") {
      payload.sequence = sequence
    } else {
      payload.template_id = templateId
      if (seqid) payload.seqid = seqid
    }
    digest.mutate(payload)
  }

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 p-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Scissors className="h-4 w-4" aria-hidden="true" />
            {t("cloning.title")}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">{t("cloning.intro")}</p>
          <div className="flex items-center gap-1 text-xs text-muted-foreground"><span>0-based · [start, end)</span><ContextHelp helpId="cloning-coordinates" title={t("help.coordinates")}>{t("cloning.coordinateNote")}</ContextHelp></div>

          <FormField label={t("cloning.source")} htmlFor="cloning-source">
            <Select
              id="cloning-source"
              value={source}
              onChange={(event) => {
                setSource(event.target.value)
                update({ source: event.target.value })
              }}
            >
              <option value="pasted">{t("cloning.sourcePasted")}</option>
              <option value="template">{t("cloning.sourceTemplate")}</option>
            </Select>
          </FormField>

          {source === "pasted" ? (
            <FormField
              label={t("cloning.sequence")}
              htmlFor="cloning-sequence"
              hint={t("cloning.sequenceHint")}
            >
              <Textarea
                id="cloning-sequence"
                rows={6}
                value={sequence}
                onChange={(event) => {
                  setSequence(event.target.value)
                  update({ sequence: event.target.value })
                }}
              />
            </FormField>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              <FormField label={t("cloning.template")} htmlFor="cloning-template">
                <Select
                  id="cloning-template"
                  value={templateId}
                  onChange={(event) => {
                    setTemplateId(event.target.value)
                    setSeqid("")
                    update({ templateId: event.target.value, seqid: "" })
                  }}
                >
                  <option value="">—</option>
                  {genomes.map((genome) => (
                    <option key={genome.genome_id} value={genome.genome_id}>
                      {genome.name}
                    </option>
                  ))}
                </Select>
              </FormField>
              <FormField label={t("cloning.seqid")} htmlFor="cloning-seqid">
                <Select
                  id="cloning-seqid"
                  value={seqid}
                  onChange={(event) => {
                    setSeqid(event.target.value)
                    update({ seqid: event.target.value })
                  }}
                >
                  <option value="">—</option>
                  {(template?.seqids || []).map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </Select>
              </FormField>
            </div>
          )}

          <FormField label={t("cloning.topology")} htmlFor="cloning-topology">
            <Select
              id="cloning-topology"
              value={topology}
              onChange={(event) => {
                setTopology(event.target.value)
                update({ topology: event.target.value })
              }}
            >
              <option value="linear">{t("cloning.topologyLinear")}</option>
              <option value="circular">{t("cloning.topologyCircular")}</option>
            </Select>
          </FormField>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("cloning.enzymes")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {engineUnavailable ? (
            <StatusMessage type="error" title={t("cloning.engineUnavailable", { message: engine.error })} />
          ) : (
            <>
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder={t("cloning.enzymeSearch")}
                aria-label={t("cloning.enzymeSearch")}
              />
              <div className="text-xs text-muted-foreground">
                {t("cloning.selectedCount", { count: selected.length })}
              </div>
              <div className="max-h-64 overflow-y-auto rounded border" data-testid="cloning-enzyme-list">
                {catalogueLoading ? (
                  <div className="p-3 text-sm text-muted-foreground">…</div>
                ) : (
                  visible.map((enzyme) => (
                    <label
                      key={enzyme.name}
                      className="flex cursor-pointer items-center gap-2 border-b px-3 py-1.5 text-sm last:border-b-0 hover:bg-muted/50"
                    >
                      <input
                        type="checkbox"
                        checked={selectedSet.has(enzyme.name)}
                        onChange={() => toggleEnzyme(enzyme.name)}
                      />
                      <span className="font-mono">{enzyme.name}</span>
                      <span className="font-mono text-xs text-muted-foreground">{enzyme.site}</span>
                      <span
                        className={cn(
                          "ml-auto rounded border px-2 py-0.5 text-[11px] font-medium",
                          CAPABILITY_CLASS[enzyme.capability] || "border-border text-muted-foreground",
                        )}
                      >
                        {capabilityLabel(enzyme, t)}
                      </span>
                    </label>
                  ))
                )}
              </div>
            </>
          )}
        </CardContent>
      </Card>

      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={run} disabled={!canRun || digest.isPending} data-testid="cloning-run">
          {digest.isPending ? (
            <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <Play className="mr-2 h-4 w-4" aria-hidden="true" />
          )}
          {digest.isPending ? t("cloning.running") : t("cloning.run")}
        </Button>
        {!selected.length && <span className="text-xs text-muted-foreground">{t("cloning.noEnzymesSelected")}</span>}
        {source === "pasted" && !sequence.trim() && (
          <span className="text-xs text-muted-foreground">{t("cloning.needSequence")}</span>
        )}
      </div>

      {digest.isError && (
        <StatusMessage type="error" title={digest.error?.message || String(digest.error)} />
      )}

      {result && (
        <Card data-testid="cloning-result">
          <CardHeader>
            <CardTitle className="text-base">{t("cloning.results")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {result.status === "unavailable" ? (
              <StatusMessage
                type="error"
                title={t("cloning.engineUnavailable", { message: result.engine?.error || "" })}
              />
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <Badge variant="outline">{result.coordinate_system}</Badge>
                  <span>{t("cloning.templateLength", { length: result.sequence_length })}</span>
                  {result.source?.seqid && <span>· {result.source.seqid}</span>}
                  {result.engine?.version && <span>· Biopython {result.engine.version}</span>}
                </div>
                {result.ambiguous_bases > 0 && (
                  <StatusMessage
                    type="warning"
                    title={t("cloning.ambiguousBases", { count: result.ambiguous_bases })}
                  />
                )}
                {result.enzymes.map((enzyme) => (
                  <EnzymeRow key={enzyme.name} enzyme={enzyme} t={t} />
                ))}
                <StatusMessage type="info" title={t("cloning.methylationNotModelled")}>
                  <Info className="mr-1 inline h-3 w-3" aria-hidden="true" />
                </StatusMessage>
              </>
            )}
          </CardContent>
        </Card>
      )}

      {!result && !digest.isError && (
        <p className="text-sm text-muted-foreground">{t("cloning.noResult")}</p>
      )}
    </div>
  )
}
