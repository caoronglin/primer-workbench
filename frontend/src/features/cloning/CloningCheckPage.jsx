import ContextHelp from "@/shared/components/feedback/ContextHelp"
import { BrandPlasmidEmblem } from "@/shared/components/brand/BrandIcons"
import { useMemo, useState } from "react"
import { Loader2, Play, Scissors, AlertTriangle, Info, ScanSearch, Sparkles, Download } from "lucide-react"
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
import { useCloningDigest, useCloningEnzymes, useCloningScan, usePlasmidAnnotate, useGenomes, useGenome } from "@/shared/api/hooks"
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


function VirtualGelPanel({ fragments = [], label = "" }) {
  if (!fragments.length) return null
  const ladder = [5000, 3000, 2000, 1500, 1000, 750, 500, 250, 100, 50]
  const yFor = (bp) => {
    const l = Math.log10(Math.max(20, bp))
    const t = (Math.log10(6000) - l) / (Math.log10(6000) - Math.log10(20))
    return 28 + t * 176
  }
  const sorted = [...fragments].sort((a, b) => b - a)
  return (
    <div className="rounded-md border border-border bg-[var(--code-bg)] p-3 text-[var(--code-fg)]">
      <div className="mb-2 flex items-center justify-between text-xs">
        <span className="font-semibold text-slate-200">虚拟琼脂糖凝胶电泳 · Virtual Agarose Gel (1.2%)</span>
        {label && <span className="font-mono text-[11px] text-teal-300">{label}</span>}
      </div>
      <svg viewBox="0 0 380 220" className="h-52 w-full" role="img" aria-label="Virtual agarose gel electrophoresis">
        <rect x="46" y="10" width="58" height="7" rx="2" fill="#334155" />
        <rect x="176" y="10" width="76" height="7" rx="2" fill="#334155" />
        <text x="52" y="8" fill="#94a3b8" fontSize="9.5">Marker</text>
        <text x="184" y="8" fill="#94a3b8" fontSize="9.5">Digest</text>
        {ladder.map((bp) => {
          const y = yFor(bp)
          return (
            <g key={bp}>
              <rect x="50" y={y} width="50" height="2.8" rx="1.2" fill="#64748b" />
              <text x="8" y={y + 3} fill="#94a3b8" fontSize="9">{bp}</text>
            </g>
          )
        })}
        {sorted.map((bp, idx) => {
          const y = yFor(bp)
          return (
            <g key={`${bp}-${idx}`}>
              <rect x="182" y={y} width="64" height="3.6" rx="1.5" fill="#39d6c0" />
              <text x="256" y={y + 3.5} fill="#9af2e3" fontSize="10" fontFamily="monospace">{bp} bp</text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export default function CloningCheckPage() {
  const t = useT()
  const digest = useCloningDigest()
  const scanAll = useCloningScan()
  const plasmidAnnotate = usePlasmidAnnotate()
  const [scanFilter, setScanFilter] = useState("unique")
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


  function runScanAll() {
    if (!sequence.trim()) return
    scanAll.mutate({ sequence, circular: topology === "circular" })
  }

  function runAnnotate() {
    if (!sequence.trim()) return
    plasmidAnnotate.mutate({
      sequence,
      circular: topology === "circular",
      min_identity: 0.95,
    })
  }

  function downloadAnnotateGFF3() {
    if (!plasmidAnnotate.data?.gff3) return
    const blob = new Blob([plasmidAnnotate.data.gff3], { type: "text/plain;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `${plasmidAnnotate.data.sequence_name || "plasmid"}-genepad.gff3`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  function run() {
    const payload = { topology, circular: topology === "circular", enzymes: selected }
    if (source === "pasted") {
      payload.sequence = sequence
    } else {
      payload.template_id = templateId
      if (seqid) payload.seqid = seqid
    }
    digest.mutate(payload)
  }

  return (
    <div className="page-shell flex flex-col gap-4">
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
        {source === "pasted" && (
          <Button
            variant="outline"
            onClick={runScanAll}
            disabled={!sequence.trim() || scanAll.isPending}
            data-testid="cloning-scan-all"
          >
            {scanAll.isPending ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <ScanSearch className="mr-2 h-4 w-4" aria-hidden="true" />
            )}
            全酶切位点扫描 (36 酶)
          </Button>
        )}
        {source === "pasted" && (
          <Button
            variant="outline"
            onClick={runAnnotate}
            disabled={!sequence.trim() || plasmidAnnotate.isPending}
            data-testid="cloning-plasmid-annotate"
          >
            {plasmidAnnotate.isPending ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="mr-2 h-4 w-4" aria-hidden="true" />
            )}
            质粒元件自动注释 (GenePad 314)
          </Button>
        )}
        {!selected.length && <span className="text-xs text-muted-foreground">{t("cloning.noEnzymesSelected")}</span>}
        {source === "pasted" && !sequence.trim() && (
          <span className="text-xs text-muted-foreground">{t("cloning.needSequence")}</span>
        )}
      </div>

      {digest.isError && (
        <StatusMessage type="error" title={digest.error?.message || String(digest.error)} />
      )}


      
      {plasmidAnnotate.isError && (
        <StatusMessage type="error" title={plasmidAnnotate.error?.message || String(plasmidAnnotate.error)} />
      )}

      {plasmidAnnotate.data && (
        <Card data-testid="cloning-plasmid-annotation">
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
              <span className="inline-flex items-center gap-2">
                <BrandPlasmidEmblem className="h-6 w-6 shrink-0" />
                <span>
                  质粒元件自动注释（检出 {plasmidAnnotate.data.feature_count} 个元件 · {plasmidAnnotate.data.sequence_length} bp · {plasmidAnnotate.data.elapsed_ms?.toFixed(1)} ms）
                </span>
              </span>
              <div className="flex items-center gap-2 text-xs font-normal">
                <Badge variant="outline">
                  GenePad {plasmidAnnotate.data.library_count} 元件库 · MIT
                </Badge>
                <Button size="sm" variant="outline" onClick={downloadAnnotateGFF3}>
                  <Download className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                  导出 GFF3
                </Button>
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {plasmidAnnotate.data.features?.length > 0 ? (
              <>
                <div className="overflow-x-auto rounded-md border border-border bg-muted/30 p-3">
                  <svg
                    viewBox="0 0 800 92"
                    className="h-24 w-full min-w-[640px]"
                    role="img"
                    aria-label="质粒元件线性注释图谱"
                  >
                    <line x1="20" y1="44" x2="780" y2="44" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
                    {plasmidAnnotate.data.features.map((feat, idx) => {
                      const total = Math.max(1, plasmidAnnotate.data.sequence_length)
                      const x1 = 20 + (feat.start / total) * 760
                      const span = Math.max(8, (feat.length / total) * 760)
                      const x2 = Math.min(780, x1 + span)
                      const y = idx % 2 === 0 ? 22 : 52
                      const isPlus = feat.strand !== "-"
                      const tip = Math.min(8, (x2 - x1) * 0.35)
                      const pts = isPlus
                        ? `${x1},${y} ${x2 - tip},${y} ${x2},${y + 9} ${x2 - tip},${y + 18} ${x1},${y + 18}`
                        : `${x1 + tip},${y} ${x2},${y} ${x2},${y + 18} ${x1 + tip},${y + 18} ${x1},${y + 9}`
                      return (
                        <g key={`${feat.id}-${feat.start}-${idx}`}>
                          <polygon points={pts} fill={feat.color || "#0f766e"} fillOpacity="0.88" />
                          <title>{`${feat.name} (${feat.category_label}) [${feat.start}..${feat.end}) ${feat.strand} ${feat.identity}%`}</title>
                        </g>
                      )
                    })}
                    <text x="20" y="86" fontSize="10" fill="currentColor" opacity="0.6">0 bp</text>
                    <text x="780" y="86" textAnchor="end" fontSize="10" fill="currentColor" opacity="0.6">
                      {plasmidAnnotate.data.sequence_length} bp ({plasmidAnnotate.data.circular ? "环状" : "线性"})
                    </text>
                  </svg>
                </div>
                <div className="space-y-2">
                  {plasmidAnnotate.data.features.map((feat, idx) => (
                    <div
                      key={`${feat.id}-${feat.start}-${idx}`}
                      className="flex flex-col gap-1 rounded-md border border-border bg-background p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className="inline-block h-2.5 w-2.5 rounded-full"
                            style={{ backgroundColor: feat.color || "#0f766e" }}
                          />
                          <span className="font-semibold text-foreground">{feat.name}</span>
                          <Badge variant="outline">{feat.category_label}</Badge>
                          <Badge variant="outline" className="font-mono">
                            {feat.strand} · {feat.start}..{feat.end} ({feat.length} bp){feat.wraps_origin ? " · 跨原点" : ""}
                          </Badge>
                          <Badge variant={feat.mismatches === 0 ? "success" : "warning"}>
                            {feat.identity}% ({feat.mismatches} mm)
                          </Badge>
                        </div>
                        {feat.source?.accession && (
                          <a
                            href={`https://www.ncbi.nlm.nih.gov/nuccore/${encodeURIComponent(feat.source.accession)}`}
                            target="_blank"
                            rel="noreferrer"
                            className="font-mono text-primary underline-offset-2 hover:underline"
                          >
                            NCBI: {feat.source.accession}
                          </a>
                        )}
                      </div>
                      {feat.note && (
                        <p className="text-muted-foreground">{feat.note}</p>
                      )}
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-xs text-muted-foreground">
                当前序列在 ≥{Math.round((plasmidAnnotate.data.min_identity || 0.95) * 100)}% 一致性阈值下未匹配到常见质粒元件。
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {scanAll.data && (
        <Card data-testid="cloning-scan-result">
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
              <span>全酶切位点扫描结果（{scanAll.data.total_enzymes} 种 REBASE Type-II / IIS 内切酶）</span>
              <div className="flex flex-wrap gap-1.5 text-xs font-normal">
                <Button size="sm" variant={scanFilter === "unique" ? "default" : "outline"} onClick={() => setScanFilter("unique")}>
                  单切点 ({scanAll.data.unique_cutters?.length || 0})
                </Button>
                <Button size="sm" variant={scanFilter === "multi" ? "default" : "outline"} onClick={() => setScanFilter("multi")}>
                  多切点 ({scanAll.data.multi_cutters?.length || 0})
                </Button>
                <Button size="sm" variant={scanFilter === "none" ? "default" : "outline"} onClick={() => setScanFilter("none")}>
                  无切点 ({scanAll.data.non_cutters?.length || 0})
                </Button>
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {(scanFilter === "unique"
                ? scanAll.data.unique_cutters
                : scanFilter === "multi"
                  ? scanAll.data.multi_cutters
                  : scanAll.data.non_cutters || []
              )?.map((item) => (
                <div key={item.name} className="flex items-center justify-between rounded-md border border-border bg-background px-3 py-2 text-xs">
                  <div>
                    <span className="font-mono font-semibold text-foreground">{item.name}</span>
                    <span className="ml-2 font-mono text-muted-foreground">{item.site}</span>
                  </div>
                  <Badge variant={item.cut_count === 1 ? "success" : item.cut_count === 0 ? "outline" : "warning"}>
                    {item.cut_count === 0 ? "0 次" : `${item.cut_count} 次 @ ${(item.positions || []).join(", ")}`}
                  </Badge>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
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
                {Array.isArray(result.fragments) && result.fragments.length > 0 && (
                  <VirtualGelPanel
                    fragments={result.fragments.map((f) => f.length)}
                    label={selected.join(" + ")}
                  />
                )}
                {(result.enzymes || []).map((enzyme) => (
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
