import { useState } from "react"
import { Activity, Database, Dna, Info, MapPin } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { useT } from "@/shared/lib/i18n"

function number(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function featureLabel(feature, fallback = "") {
  return feature.label || feature.name || feature.feature_id || feature.attributes?.Name || feature.attributes?.gene || feature.attributes?.transcript_id || feature.type || fallback
}

function featureType(feature) {
  return String(feature.type || feature.source || "").toLowerCase()
}

function formatRange(start, end) {
  return String(Math.max(0, Math.round(start))) + "-" + String(Math.max(0, Math.round(end)))
}

function Stat({ label, value, tone = "text-foreground" }) {
  return (
    <div className="rounded-md border bg-background/70 p-2">
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={"mt-0.5 font-mono text-sm font-semibold " + tone}>{value}</div>
    </div>
  )
}

function HoverDetails({ hovered, t }) {
  if (!hovered) {
    return <div className="rounded-md border border-dashed bg-muted/20 p-3 text-[11px] text-muted-foreground">{t("design.contextHoverHint")}</div>
  }

  return (
    <div className="rounded-md border border-primary/25 bg-primary/5 p-3 text-xs" role="status" aria-live="polite">
      <div className="font-semibold text-foreground">{hovered.title}</div>
      <div className="mt-1 space-y-0.5 text-muted-foreground">
        {hovered.details.map((detail, index) => <div key={index}>{detail}</div>)}
      </div>
    </div>
  )
}

export default function GenomeContextPanel({ context, features = [], loading = false, genomeName, pairs = [], regions = {}, coordinateOffset = 0, coordinateMode = false }) {
  const t = useT()
  const [hovered, setHovered] = useState(null)
  const hasCoordinate = Boolean(context?.sequence && context?.seqid && context?.position)
  const sequence = String(context?.sequence || "")
  const length = sequence.length
  const target = number(context?.target_start, Math.floor(length / 2))
  const contextStart = number(context?.start)
  const templateOffset = coordinateMode ? number(coordinateOffset) - contextStart : null
  const canMapPairs = templateOffset !== null && Number.isFinite(templateOffset)
  const normalizedFeatures = features
    .map((feature, index) => {
      const start = Math.max(0, number(feature.start))
      const end = Math.max(start + 1, number(feature.end, start + 1))
      return { ...feature, start, end, key: feature.feature_id || feature.id || index }
    })
    .filter((feature) => feature.start < length && feature.end > 0)
    .sort((a, b) => a.start - b.start)
    .slice(0, 80)
  const mrnaFeatures = normalizedFeatures.filter((feature) => /mrna|transcript|rna/.test(featureType(feature)))
  const geneFeatures = normalizedFeatures.filter((feature) => featureType(feature) === "gene" || /gene/.test(featureType(feature)))
  const gc = length ? ((sequence.match(/[GC]/gi) || []).length / length) * 100 : 0

  if (!hasCoordinate) {
    return (
      <Card className="border-dashed bg-muted/20">
        <CardContent className="flex items-start gap-3 p-4 text-sm text-muted-foreground">
          <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
          <div>
            <div className="font-medium text-foreground">{t("design.contextNeedsCoordinate")}</div>
            <div className="mt-1 text-xs">{t("design.contextNeedsCoordinateHint")}</div>
          </div>
        </CardContent>
      </Card>
    )
  }

  if (loading) {
    return (
      <Card>
        <CardContent className="flex items-center gap-2 p-4 text-sm text-muted-foreground">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          {t("design.contextLoading")}
        </CardContent>
      </Card>
    )
  }

  if (!sequence) return null

  const width = 920
  const left = 54
  const right = 18
  const plotWidth = width - left - right
  const mapX = (position) => left + (Math.max(0, Math.min(length, position)) / length) * plotWidth
  const targetX = mapX(target)
  const ticks = [0, Math.round(length / 4), Math.round(length / 2), Math.round((length * 3) / 4), length]
  const normalizedRegions = Object.entries(regions || {})
    .flatMap(([kind, items]) => (Array.isArray(items) ? items.map((region, index) => ({ ...region, kind, key: kind + index })) : []))
    .map((region) => {
      const start = number(region.start) + (templateOffset || 0)
      const end = start + number(region.length)
      return { ...region, start, end }
    })
    .filter((region) => region.length > 0 && region.end > 0 && region.start < length)
  const mappedPairs = canMapPairs
    ? pairs.slice(0, 8).map((pair, index) => {
      const leftStart = number(pair.left_start) + templateOffset
      const rightThreePrime = number(pair.right_start) + templateOffset
      const rightStart = rightThreePrime - number(pair.right_length) + 1
      const leftEnd = leftStart + number(pair.left_length)
      const rightEnd = rightThreePrime + 1
      const productEnd = Math.max(leftStart + number(pair.product_size), rightEnd)
      return { pair, index, leftStart, rightStart, leftEnd, rightEnd, productEnd }
    }).filter((item) => item.productEnd > 0 && item.leftStart < length)
    : []
  const hasOverlay = normalizedRegions.length > 0 || mappedPairs.length > 0
  const primerTop = 142
  const rowHeight = 30
  const height = hasOverlay ? primerTop + Math.max(mappedPairs.length, 1) * rowHeight + 45 : 158
  const hoverProps = (payload) => ({
    tabIndex: 0,
    role: "button",
    onMouseEnter: () => setHovered(payload),
    onMouseLeave: () => setHovered(null),
    onFocus: () => setHovered(payload),
    onBlur: () => setHovered(null),
  })
  const regionClass = { included: "fill-primary/20 stroke-primary/50", target: "fill-warning/35 stroke-warning", excluded: "fill-destructive/25 stroke-destructive" }
  const regionName = { included: t("design.mapIncluded"), target: t("design.mapTarget"), excluded: t("design.mapExcluded") }

  return (
    <Card className="overflow-hidden border-primary/20 bg-gradient-to-br from-primary/[0.06] via-background to-accent/[0.06]">
      <CardHeader className="space-y-1 border-b bg-background/60 px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Dna className="h-4 w-4 text-primary" />
            {t("design.contextTitle")}
          </CardTitle>
          <Badge variant="outline" className="font-mono text-[10px]">{genomeName || context.seqid}</Badge>
        </div>
        <p className="text-[11px] leading-relaxed text-muted-foreground">{t("design.contextHint")}</p>
      </CardHeader>
      <CardContent className="space-y-3 p-4">
        <div className="grid gap-2 sm:grid-cols-4">
          <Stat label={t("design.contextWindow")} value={length.toLocaleString() + " bp"} />
          <Stat label={t("design.contextCoordinate")} value={context.seqid + ":" + (number(context.start) + 1) + "-" + number(context.end)} />
          <Stat label={t("design.contextGc")} value={gc.toFixed(1) + "%"} />
          <Stat label={t("design.contextTarget")} value={context.seqid + ":" + number(context.position)} tone="text-primary" />
        </div>
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1.55fr)_minmax(250px,0.85fr)]">
          <div className="overflow-x-auto rounded-lg border bg-background/80 p-2">
            <svg viewBox={"0 0 " + width + " " + height} className="min-w-[680px]" role="img" aria-label={t("design.contextTitle")}>
              <defs>
                <linearGradient id="context-track" x1="0" x2="1">
                  <stop offset="0" stopColor="hsl(var(--primary))" stopOpacity=".18" />
                  <stop offset="1" stopColor="hsl(var(--accent))" stopOpacity=".2" />
                </linearGradient>
                <marker id="context-primer-arrow" markerWidth="5" markerHeight="5" markerUnits="userSpaceOnUse" refX="4" refY="2.5" orient="auto"><path d="M0,0 L5,2.5 L0,5 z" className="fill-primary" /></marker>
                <marker id="context-primer-arrow-reverse" markerWidth="5" markerHeight="5" markerUnits="userSpaceOnUse" refX="1" refY="2.5" orient="auto"><path d="M5,0 L0,2.5 L5,5 z" className="fill-primary" /></marker>
              </defs>
              <line x1={left} y1="34" x2={width - right} y2="34" className="stroke-border" strokeWidth="8" strokeLinecap="round" />
              <line x1={left} y1="34" x2={width - right} y2="34" stroke="url(#context-track)" strokeWidth="6" strokeLinecap="round" />
              <text x="4" y="38" className="fill-muted-foreground" fontSize="10">{t("design.contextSequence")}</text>
              {geneFeatures.map((feature) => {
                const payload = { title: featureLabel(feature, t("design.contextNoFeatureNames")), details: [t("design.contextHoverType", { type: t("design.contextGene") }), t("design.contextHoverRange", { range: formatRange(feature.start, feature.end) })] }
                return <g key={"gene-" + feature.key} {...hoverProps(payload)} aria-label={payload.title}>
                  <rect x={mapX(feature.start)} y="53" width={Math.max(3, mapX(feature.end) - mapX(feature.start))} height="13" rx="3" className="fill-success/70" />
                  <title>{payload.title}</title>
                </g>
              })}
              {mrnaFeatures.map((feature) => {
                const payload = { title: featureLabel(feature, t("design.contextNoFeatureNames")), details: [t("design.contextHoverType", { type: t("design.contextMrna") }), t("design.contextHoverRange", { range: formatRange(feature.start, feature.end) })] }
                return <g key={"mrna-" + feature.key} {...hoverProps(payload)} aria-label={payload.title}>
                  <rect x={mapX(feature.start)} y="78" width={Math.max(3, mapX(feature.end) - mapX(feature.start))} height="13" rx="3" className="fill-accent/75" />
                  <title>{payload.title}</title>
                </g>
              })}
              <text x="4" y="63" className="fill-muted-foreground" fontSize="10">{t("design.contextGene")}</text>
              <text x="4" y="88" className="fill-muted-foreground" fontSize="10">{t("design.contextMrna")}</text>
              {normalizedRegions.map((region) => {
                const payload = { title: regionName[region.kind] || region.kind, details: [t("design.contextHoverRange", { range: formatRange(region.start, region.end) }), t("design.contextHoverType", { type: regionName[region.kind] || region.kind })] }
                return <g key={"region-" + region.key} {...hoverProps(payload)} aria-label={payload.title}>
                  <rect x={mapX(region.start)} y={103} width={Math.max(3, mapX(region.end) - mapX(region.start))} height="10" rx="2" className={regionClass[region.kind] || "fill-muted/30 stroke-border"} strokeWidth="1" />
                  <title>{payload.title + " " + formatRange(region.start, region.end)}</title>
                </g>
              })}
              {hasOverlay && <text x="4" y="111" className="fill-muted-foreground" fontSize="10">{t("design.contextRegionTrack")}</text>}
              {mappedPairs.map((item) => {
                const { pair, index, leftStart, rightStart, leftEnd, rightEnd, productEnd } = item
                const y = primerTop + index * rowHeight
                const rank = pair.rank ?? (index + 1)
                const payload = { title: t("design.contextHoverPrimer", { rank }), details: [t("design.contextHoverRange", { range: formatRange(leftStart, productEnd) }), t("design.contextHoverProduct", { size: pair.product_size ?? "—" }), t("design.contextHoverValidation", { score: pair.validation_score != null ? Number(pair.validation_score).toFixed(1) : "—" }), t("design.contextHoverSequence", { left: pair.left_seq || "—", right: pair.right_seq || "—" })] }
                return <g key={pair.pair_id ?? index} {...hoverProps(payload)} aria-label={payload.title}>
                  <line x1={mapX(leftStart)} y1={y} x2={mapX(productEnd)} y2={y} className="stroke-primary/20" strokeWidth="5" strokeLinecap="round" />
                  <line x1={mapX(leftStart)} y1={y - 7} x2={mapX(leftEnd)} y2={y - 7} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" markerEnd="url(#context-primer-arrow)" />
                  <line x1={mapX(rightStart)} y1={y + 7} x2={mapX(rightEnd)} y2={y + 7} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" markerStart="url(#context-primer-arrow-reverse)" />
                  <circle cx={mapX(leftStart)} cy={y} r="3" className="fill-primary" />
                  <circle cx={mapX(productEnd)} cy={y} r="3" className="fill-primary" />
                  <text x="6" y={y + 4} className="fill-muted-foreground" fontSize="10">#{rank}</text>
                  <title>{payload.title + " " + formatRange(leftStart, productEnd)}</title>
                </g>
              })}
              {pairs.length > 0 && mappedPairs.length === 0 && <text x={left} y={primerTop + 4} className="fill-muted-foreground" fontSize="10">{t("design.contextPrimerUnavailable")}</text>}
              {mappedPairs.length > 0 && <text x="4" y={primerTop + 4} className="fill-muted-foreground" fontSize="10">{t("design.contextPrimerTrack")}</text>}
              <line x1={targetX} y1="16" x2={targetX} y2={hasOverlay ? height - 28 : 104} className="stroke-primary" strokeWidth="2" strokeDasharray="4 3" />
              <circle cx={targetX} cy="34" r="4" className="fill-primary" />
              <text x={targetX} y="13" textAnchor="middle" className="fill-primary" fontSize="10" fontWeight="600">{t("design.contextTarget")}</text>
              {ticks.map((tick) => (
                <g key={tick}><line x1={mapX(tick)} y1={height - 29} x2={mapX(tick)} y2={height - 23} className="stroke-border" /><text x={mapX(tick)} y={height - 10} textAnchor="middle" className="fill-muted-foreground" fontSize="9">{tick.toLocaleString()}</text></g>
              ))}
            </svg>
          </div>
          <div className="grid content-start gap-2">
            <div className="rounded-md border bg-background/70 p-3">
              <div className="flex items-center gap-2 text-xs font-semibold"><Activity className="h-3.5 w-3.5 text-accent" />{t("design.contextMrnaStatus")}</div>
              <div className="mt-2 text-sm">{mrnaFeatures.length ? t("design.contextMrnaPresent", { count: mrnaFeatures.length }) : t("design.contextMrnaMissing")}</div>
            </div>
            <div className="rounded-md border bg-background/70 p-3">
              <div className="flex items-center gap-2 text-xs font-semibold"><Database className="h-3.5 w-3.5 text-success" />{t("design.contextAnnotation")}</div>
              <div className="mt-2 text-sm">{normalizedFeatures.length ? t("design.contextAnnotationCount", { count: normalizedFeatures.length }) : t("design.contextAnnotationMissing")}</div>
              <div className="mt-1 text-[11px] text-muted-foreground">{geneFeatures.slice(0, 3).map((feature) => featureLabel(feature, t("design.contextNoFeatureNames"))).join(" · ") || t("design.contextNoFeatureNames")}</div>
            </div>
            <HoverDetails hovered={hovered} t={t} />
          </div>
        </div>
        <div className="flex items-start gap-2 rounded-md border border-primary/20 bg-primary/5 p-2 text-[11px] leading-relaxed text-muted-foreground">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
          {t("design.contextCoordinateHint")}
        </div>
      </CardContent>
    </Card>
  )
}
