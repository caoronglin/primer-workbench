import { memo, useEffect, useMemo, useRef, useState } from "react"
import { Dna, Download, MapPin, ZoomIn, ZoomOut } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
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

function featureKind(feature) {
  const type = featureType(feature).replace(/[\s-]+/g, "_")
  if (/five_prime_utr|5.?utr|fiveprimeutr|untranslated_5/.test(type)) return "five_prime_utr"
  if (/three_prime_utr|3.?utr|threeprimeutr|untranslated_3/.test(type)) return "three_prime_utr"
  if (/\bcds\b|exon/.test(type)) return "cds"
  if (/mrna|transcript|rna/.test(type)) return "transcript"
  if (/\bgene\b/.test(type)) return "gene"
  return "feature"
}

function featureParent(feature) {
  const attributes = feature.attributes || {}
  return attributes.Parent || attributes.parent || attributes.transcript_id || attributes.gene_id || feature.parent_id || feature.transcript_id || feature.gene_id || feature.feature_id
}

function transcriptId(feature) {
  const attributes = feature.attributes || {}
  return attributes.ID || attributes.id || feature.feature_id || attributes.transcript_id || feature.transcript_id || feature.id
}

function transcriptGene(feature) {
  const attributes = feature.attributes || {}
  return attributes.Parent || attributes.gene_id || feature.gene_id || String(transcriptId(feature) || "").replace(/_T[0-9]+(?:\.[0-9]+)?$/, "") || "gene"
}

function formatRange(start, end) {
  return String(Math.max(0, Math.round(start))) + "-" + String(Math.max(0, Math.round(end)))
}

function formatNumber(value) {
  return Math.max(0, Math.round(number(value))).toLocaleString()
}

function formatHalfOpenRange(start, end) {
  return "[" + formatNumber(start) + ", " + formatNumber(end) + ")"
}

function formatGenomeRange(seqid, contextStart, start, end) {
  const genomicStart = Math.max(1, Math.floor(number(contextStart) + number(start) + 1))
  const genomicEnd = Math.max(genomicStart, Math.ceil(number(contextStart) + number(end)))
  return String(seqid || "?") + ":" + formatNumber(genomicStart) + "–" + formatNumber(genomicEnd)
}

function formatSpan(start, end) {
  return formatNumber(Math.max(1, number(end) - number(start))) + " bp"
}

function compactLabel(value, maxLength = 26) {
  const text = String(value || "").trim()
  if (!text) return "—"
  return text.length > maxLength ? text.slice(0, maxLength - 1) + "…" : text
}

function compactPrimerSequence(value, maxLength = 11) {
  const sequence = String(value || "").trim()
  if (!sequence) return "—"
  return sequence.length > maxLength
    ? sequence.slice(0, 6) + "…" + sequence.slice(-4)
    : sequence
}

const SVG_EXPORT_STYLE_PROPERTIES = [
  "fill",
  "fill-opacity",
  "stroke",
  "stroke-opacity",
  "stroke-width",
  "stroke-linecap",
  "stroke-linejoin",
  "stroke-dasharray",
  "stroke-dashoffset",
  "marker-start",
  "marker-mid",
  "marker-end",
  "stop-color",
  "stop-opacity",
  "color",
  "font-family",
  "font-size",
  "font-style",
  "font-weight",
  "letter-spacing",
  "text-anchor",
  "dominant-baseline",
  "shape-rendering",
  "opacity",
]

const SVG_EXPORT_COLOR_TOKENS = {
  foreground: "--text",
  muted: "--surface-2",
  "muted-foreground": "--text-muted",
  border: "--border",
  primary: "--accent",
  accent: "--accent-soft",
  success: "--success",
  warning: "--warn",
  destructive: "--danger",
}

const SVG_EXPORT_THEME_FALLBACKS = {
  "--bg": "#f8fafc",
  "--surface": "#ffffff",
  "--surface-2": "#f1f5f9",
  "--border": "#e2e8f0",
  "--text": "#0f172a",
  "--text-muted": "#64748b",
  "--accent": "#0d9488",
  "--accent-soft": "#f0fdfa",
  "--success": "#059669",
  "--warn": "#d97706",
  "--danger": "#dc2626",
}

function exportThemeVariables() {
  const variables = { ...SVG_EXPORT_THEME_FALLBACKS }
  if (typeof window === "undefined" || typeof window.getComputedStyle !== "function") return variables
  const rootStyles = window.getComputedStyle(document.documentElement)
  Object.keys(variables).forEach((name) => {
    const value = rootStyles.getPropertyValue(name).trim()
    if (value) variables[name] = value
  })
  return variables
}

function resolveExportVariables(value, variables) {
  return String(value || "").replace(/var\((--[\w-]+)(?:\s*,\s*([^)]*))?\)/g, (_, name, fallback) => variables[name] || fallback || "")
}

function inlineFallbackClassStyle(target, source, variables) {
  const classNames = String(source.getAttribute("class") || "").split(/\s+/).filter(Boolean)
  classNames.forEach((className) => {
    const match = className.match(/^(fill|stroke)-([a-z-]+)(?:\/(\d+))?$/)
    if (!match) return
    const [, propertyType, token, opacity] = match
    const variable = SVG_EXPORT_COLOR_TOKENS[token]
    if (!variable) return
    const property = propertyType === "fill" ? "fill" : "stroke"
    target.style.setProperty(property, variables[variable])
    if (opacity) target.style.setProperty(property + "-opacity", String(Number(opacity) / 100))
  })
}

export function serializeSvgForExport(svg) {
  const clone = svg.cloneNode(true)
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg")
  clone.setAttribute("xmlns:xlink", "http://www.w3.org/1999/xlink")
  const sourceElements = [svg, ...svg.querySelectorAll("*")]
  const clonedElements = [clone, ...clone.querySelectorAll("*")]
  const variables = exportThemeVariables()
  sourceElements.forEach((source, index) => {
    const target = clonedElements[index]
    if (!target) return
    ;["fill", "stroke", "color", "stop-color"].forEach((attribute) => {
      const value = source.getAttribute(attribute)
      if (value) target.setAttribute(attribute, resolveExportVariables(value, variables))
    })
    if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
      const computed = window.getComputedStyle(source)
      SVG_EXPORT_STYLE_PROPERTIES.forEach((property) => {
        const value = computed.getPropertyValue(property)
        if (value) target.style.setProperty(property, resolveExportVariables(value, variables))
      })
    }
    inlineFallbackClassStyle(target, source, variables)
  })
  return new XMLSerializer().serializeToString(clone)
}

function HoverTooltip({ info }) {
  if (!info) return null
  return (
    <div
      id="genome-context-hover-tooltip"
      role="tooltip"
      className="pointer-events-none fixed z-50 w-80 max-w-[calc(100vw-1rem)] rounded-lg border border-primary/30 bg-background/95 px-3 py-2.5 text-foreground shadow-xl backdrop-blur-sm"
      style={{ left: info.left, top: info.top }}
    >
      <div className="text-[9px] font-semibold tracking-[0.12em] text-primary">{info.eyebrow}</div>
      <div className="mt-0.5 break-words font-mono text-xs font-semibold">{info.title}</div>
      <div className="mt-2 space-y-1 text-[10px] leading-relaxed text-muted-foreground">
        {info.rows.map((row, index) => <div key={index} className="break-words">{row}</div>)}
      </div>
    </div>
  )
}

function Stat({ label, value, tone = "text-foreground" }) {
  return (
    <div className="rounded-lg border border-border/80 bg-background/80 px-3 py-2 shadow-xs">
      <div className="text-[10px] font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}</div>
      <div className={"mt-1 truncate font-mono text-sm font-semibold tabular-nums " + tone}>{value}</div>
    </div>
  )
}



const ZOOM_LEVELS = [1, 1.25, 1.5, 2, 2.5, 3]
const PRIMER_DETAIL_ZOOM_LEVELS = [1, 1.5, 2, 3, 4]

function PrimerDetailMap({ context, contextStart, length, target, mappedPairs, t }) {
  const [zoom, setZoom] = useState(1)
  useEffect(() => {
    setZoom(1)
  }, [context?.seqid, context?.start, context?.position, mappedPairs])
  const domain = useMemo(() => {
    if (!mappedPairs.length || !length) return { start: 0, end: Math.max(1, length) }
    const positions = mappedPairs.flatMap((item) => [item.leftStart, item.rightStart, item.productEnd])
    const rawStart = Math.min(...positions)
    const rawEnd = Math.max(...positions)
    const span = Math.max(1, rawEnd - rawStart)
    const padding = Math.max(25, Math.round(span * 0.2))
    const start = Math.max(0, rawStart - padding)
    const end = Math.min(length, rawEnd + padding)
    return { start, end: end > start ? end : Math.min(length, start + 1) }
  }, [mappedPairs, length])
  if (!mappedPairs.length || !length) return null

  const width = 1200
  const left = 190
  const right = 24
  const plotWidth = width - left - right
  const detailTop = 48
  const rowHeight = 54
  const axisY = detailTop + mappedPairs.length * rowHeight + 12
  const height = axisY + 34
  const mapX = (position) => left + ((Math.max(domain.start, Math.min(domain.end, position)) - domain.start) / Math.max(1, domain.end - domain.start)) * plotWidth
  const targetInView = target >= domain.start && target <= domain.end
  const targetX = mapX(target)
  const zoomedWidth = width * zoom
  const zoomedHeight = height * zoom
  const ticks = Array.from({ length: 5 }, (_, index) => domain.start + ((domain.end - domain.start) * index) / 4)

  function changeZoom(direction) {
    setZoom((current) => {
      const currentIndex = Math.max(0, PRIMER_DETAIL_ZOOM_LEVELS.indexOf(current))
      const nextIndex = Math.max(0, Math.min(PRIMER_DETAIL_ZOOM_LEVELS.length - 1, currentIndex + direction))
      return PRIMER_DETAIL_ZOOM_LEVELS[nextIndex]
    })
  }

  return (
    <div className="rounded-lg border border-primary/20 bg-background/80 p-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm font-semibold text-foreground">{t("design.primerDetailTitle")}</div>
          <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">{t("design.primerDetailHint")}</p>
          <p className="mt-1 font-mono text-[10px] text-muted-foreground">{t("design.primerDetailRange", { range: formatGenomeRange(context.seqid, contextStart, domain.start, domain.end) })}</p>
        </div>
        <div role="group" aria-label={t("design.primerDetailZoom")} className="flex shrink-0 items-center rounded border bg-background/70">
          <Button
            variant="ghost"
            size="sm"
            className="h-7 w-7 rounded-r-none p-0"
            onClick={() => changeZoom(-1)}
            disabled={zoom <= PRIMER_DETAIL_ZOOM_LEVELS[0]}
            aria-label={t("design.primerDetailZoomOut")}
            title={t("design.primerDetailZoomOut")}
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 min-w-10 rounded-none border-x px-1 text-[10px] font-mono"
            onClick={() => setZoom(1)}
            aria-label={t("design.primerDetailZoomReset")}
            title={t("design.primerDetailZoomReset")}
          >
            {Math.round(zoom * 100)}%
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 w-7 rounded-l-none p-0"
            onClick={() => changeZoom(1)}
            disabled={zoom >= PRIMER_DETAIL_ZOOM_LEVELS[PRIMER_DETAIL_ZOOM_LEVELS.length - 1]}
            aria-label={t("design.primerDetailZoomIn")}
            title={t("design.primerDetailZoomIn")}
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      <div className="mt-3 overflow-x-auto rounded-md border bg-background/80 p-2">
        <svg data-testid="primer-detail-map" viewBox={"0 0 " + width + " " + height} width={zoomedWidth} height={zoomedHeight} className="block max-w-none" role="img" aria-label={t("design.primerDetailTitle")}>
          <defs>
            <marker id="primer-detail-arrow" markerWidth="6" markerHeight="6" markerUnits="userSpaceOnUse" refX="5" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 z" className="fill-primary" /></marker>
            <marker id="primer-detail-arrow-reverse" markerWidth="6" markerHeight="6" markerUnits="userSpaceOnUse" refX="1" refY="3" orient="auto"><path d="M6,0 L0,3 L6,6 z" className="fill-primary" /></marker>
          </defs>
          <line x1={left} y1={axisY} x2={width - right} y2={axisY} className="stroke-border" strokeWidth="2" />
          {targetInView && <>
            <line x1={targetX} y1="18" x2={targetX} y2={axisY - 8} className="stroke-primary" strokeWidth="2" strokeDasharray="4 3" />
            <circle cx={targetX} cy="25" r="4" className="fill-primary" />
            <text x={targetX} y="14" textAnchor="middle" className="fill-primary" fontSize="10" fontWeight="600">{t("design.contextTarget")}</text>
          </>}
          {mappedPairs.map((item, index) => {
            const { pair, leftStart, rightStart, leftEnd, rightEnd, productEnd } = item
            const y = detailTop + index * rowHeight
            const rank = pair.rank ?? (index + 1)
            const leftLabel = "F · " + compactPrimerSequence(pair.left_seq)
            const rightLabel = "R · " + compactPrimerSequence(pair.right_seq)
            return (
              <g key={pair.pair_id ?? index} aria-label={t("design.contextHoverPrimer", { rank })}>
                <line x1={mapX(leftStart)} y1={y} x2={mapX(productEnd)} y2={y} className="stroke-primary/20" strokeWidth="6" strokeLinecap="round" />
                <line x1={mapX(leftStart)} y1={y - 8} x2={mapX(leftEnd)} y2={y - 8} className="stroke-primary" strokeWidth="4" strokeLinecap="round" markerEnd="url(#primer-detail-arrow)" />
                <line x1={mapX(rightStart)} y1={y + 8} x2={mapX(rightEnd)} y2={y + 8} className="stroke-primary" strokeWidth="4" strokeLinecap="round" markerStart="url(#primer-detail-arrow-reverse)" />
                <circle cx={mapX(leftStart)} cy={y} r="4" className="fill-primary" />
                <circle cx={mapX(productEnd)} cy={y} r="4" className="fill-primary" />
                <text x="8" y={y + 4} className="fill-foreground" fontSize="11" fontWeight="600">#{rank}</text>
                <text x={mapX(leftStart)} y={y - 15} className="fill-primary" fontSize="10" fontFamily="monospace" fontWeight="600">{leftLabel}</text>
                <text x={mapX(rightEnd)} y={y + 24} textAnchor="end" className="fill-primary" fontSize="10" fontFamily="monospace" fontWeight="600">{rightLabel}</text>
                <title>{t("design.contextHoverPrimer", { rank }) + " " + formatRange(leftStart, productEnd) + "\nF: " + (pair.left_seq || "—") + "\nR: " + (pair.right_seq || "—")}</title>
              </g>
            )
          })}
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={mapX(tick)} y1={axisY} x2={mapX(tick)} y2={axisY + 6} className="stroke-border" />
              <text x={mapX(tick)} y={axisY + 20} textAnchor="middle" className="fill-muted-foreground" fontSize="9">{formatNumber(tick)}</text>
            </g>
          ))}
        </svg>
      </div>
    </div>
  )
}

export default memo(function GenomeContextPanel({ context, features = [], loading = false, genomeName, pairs = [], regions = {}, coordinateOffset = 0, coordinateMode = false }) {
  const t = useT()
  const svgRef = useRef(null)
  const plotRef = useRef(null)
  const [zoom, setZoom] = useState(1)
  const [exportError, setExportError] = useState(false)
  const [hoverInfo, setHoverInfo] = useState(null)
  const [pinnedInfo, setPinnedInfo] = useState(null)
  const hasCoordinate = Boolean(context?.sequence && context?.seqid && context?.position)
  useEffect(() => {
    setHoverInfo(null)
    setPinnedInfo(null)
  }, [context?.seqid, context?.start, context?.position])
  const sequence = String(context?.sequence || "")
  const length = sequence.length
  const target = number(context?.target_start, Math.floor(length / 2))
  const contextStart = number(context?.start)
  const templateOffset = coordinateMode ? number(coordinateOffset) - contextStart : null
  const canMapPairs = templateOffset !== null && Number.isFinite(templateOffset)
  const { mrnaFeatures, geneFeatures, transcriptModels } = useMemo(() => {
    const normalizedFeatures = features
      .map((feature, index) => {
        const start = Math.max(0, number(feature.start))
        const end = Math.max(start + 1, number(feature.end, start + 1))
        return { ...feature, start, end, kind: featureKind(feature), key: feature.feature_id || feature.id || index, _order: index }
      })
      .filter((feature) => feature.start < length && feature.end > 0)
      .sort((a, b) => a.start - b.start)
    const annotationOrder = [...normalizedFeatures].sort((a, b) => a._order - b._order)
    const allMrnaFeatures = annotationOrder.filter((feature) => feature.kind === "transcript")
    // GFF keeps the source order, which is the requested transcript priority:
    // for each gene, retain the first mRNA record (T002 before T001 if it occurs
    // first in the file) instead of drawing every isoform.
    const firstTranscriptByGene = new Map()
    allMrnaFeatures.forEach((feature) => {
      const gene = String(transcriptGene(feature))
      if (!firstTranscriptByGene.has(gene)) firstTranscriptByGene.set(gene, feature)
    })
    const mrnaFeatures = Array.from(firstTranscriptByGene.values()).sort((a, b) => a._order - b._order)
    const selectedTranscriptIds = new Set(mrnaFeatures.map((feature) => String(transcriptId(feature))))
    const geneFeatures = normalizedFeatures.filter((feature) => feature.kind === "gene")
    const utrFeatures = normalizedFeatures.filter((feature) => feature.kind === "five_prime_utr" || feature.kind === "three_prime_utr")
    const codingFeatures = normalizedFeatures.filter((feature) => feature.kind === "cds")
    const modelParts = [...utrFeatures, ...codingFeatures].filter((feature) => {
      if (!allMrnaFeatures.length) return true
      return selectedTranscriptIds.has(String(featureParent(feature)))
    })
    const modelGroups = new Map()
    modelParts.forEach((feature) => {
      const parent = String(featureParent(feature) || "model")
      if (!modelGroups.has(parent)) modelGroups.set(parent, [])
      modelGroups.get(parent).push(feature)
    })
    const transcriptModels = Array.from(modelGroups.entries()).map(([parent, parts], index) => ({
      parent,
      parts: parts.sort((a, b) => a.start - b.start),
      key: "model-" + parent + "-" + index,
    })).slice(0, 12)
    return { mrnaFeatures, geneFeatures, transcriptModels }
  }, [features, length])
  const gc = useMemo(() => length ? ((sequence.match(/[GC]/gi) || []).length / length) * 100 : 0, [sequence, length])
  const normalizedRegions = useMemo(() => Object.entries(regions || {})
    .flatMap(([kind, items]) => (Array.isArray(items) ? items.map((region, index) => ({ ...region, kind, key: kind + index })) : []))
    .map((region) => {
      const start = number(region.start) + (templateOffset || 0)
      const end = start + number(region.length)
      return { ...region, start, end }
    })
    .filter((region) => region.length > 0 && region.end > 0 && region.start < length),
  [regions, templateOffset, length])
  const mappedPairs = useMemo(() => canMapPairs
    ? pairs.slice(0, 8).map((pair, index) => {
      const leftStart = number(pair.left_start) + templateOffset
      const rightThreePrime = number(pair.right_start) + templateOffset
      const rightStart = rightThreePrime - number(pair.right_length) + 1
      const leftEnd = leftStart + number(pair.left_length)
      const rightEnd = rightThreePrime + 1
      const productEnd = Math.max(leftStart + number(pair.product_size), rightEnd)
      return { pair, index, leftStart, rightStart, leftEnd, rightEnd, productEnd }
    }).filter((item) => item.productEnd > 0 && item.leftStart < length)
    : [],
  [canMapPairs, pairs, templateOffset, length])

  if (!hasCoordinate) {
    return (
      <Card className="border-dashed bg-muted/20">
        <CardContent className="flex items-center gap-3 p-4 text-sm text-muted-foreground">
          <MapPin className="h-4 w-4 shrink-0 text-primary" />
          <div className="font-medium text-foreground">{t("design.contextNeedsCoordinate")}</div>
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

  const width = 1200
  const left = 190
  const right = 24
  const plotWidth = width - left - right
  const mapX = (position) => left + (Math.max(0, Math.min(length, position)) / length) * plotWidth
  const targetX = mapX(target)
  const ticks = [0, Math.round(length / 4), Math.round(length / 2), Math.round((length * 3) / 4), length]
  const sequenceHoverInfo = {
    id: "sequence",
    eyebrow: t("design.contextSequence"),
    title: t("design.contextSequence"),
    rows: [
      t("design.contextHoverRange", { range: formatHalfOpenRange(0, length) }),
      t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, 0, length) }),
      t("design.contextHoverLength", { length: formatSpan(0, length) }),
    ],
  }
  const targetHoverInfo = {
    id: "target",
    eyebrow: t("design.contextTarget"),
    title: t("design.contextTarget"),
    rows: [
      t("design.contextHoverTarget", { coordinate: context.seqid + ":" + formatNumber(context.position) }),
      t("design.contextHoverRange", { range: formatHalfOpenRange(target, target + 1) }),
    ],
  }

  const modelRowHeight = 32
  const hasGeneTrack = geneFeatures.length > 0
  const hasMrnaTrack = mrnaFeatures.length > 0
  const hasTranscriptModels = transcriptModels.length > 0
  let nextTrackY = 56
  const geneY = hasGeneTrack ? nextTrackY : null
  if (hasGeneTrack) nextTrackY += 25
  const mrnaY = hasMrnaTrack ? nextTrackY : null
  if (hasMrnaTrack) nextTrackY += 25
  const modelTop = hasTranscriptModels ? nextTrackY + 2 : null
  if (hasTranscriptModels) nextTrackY = modelTop + transcriptModels.length * modelRowHeight
  const annotationNoticeY = hasTranscriptModels ? null : nextTrackY + 10
  if (!hasTranscriptModels) nextTrackY += 22
  const hasDesignRegions = normalizedRegions.length > 0
  const regionY = hasDesignRegions ? nextTrackY + 10 : null
  if (hasDesignRegions) nextTrackY = regionY + 28
  const hasMappedPairs = mappedPairs.length > 0
  const primerHeadingY = hasMappedPairs ? nextTrackY + 10 : null
  const primerTop = nextTrackY + (hasMappedPairs ? 34 : 16)
  const rowHeight = 38
  const primerRows = Math.max(mappedPairs.length, pairs.length ? 1 : 0)
  const height = Math.max(184, primerTop + Math.max(primerRows, 1) * rowHeight + 42)
  const zoomedWidth = width * zoom
  const zoomedHeight = height * zoom

  const regionClass = { included: "fill-primary/20 stroke-primary/50", target: "fill-warning/35 stroke-warning", excluded: "fill-destructive/25 stroke-destructive" }
  const regionName = { included: t("design.mapIncluded"), target: t("design.mapTarget"), excluded: t("design.mapExcluded") }
  const modelClass = { five_prime_utr: "fill-warning/80", cds: "fill-success/80", three_prime_utr: "fill-accent/80", feature: "fill-muted-foreground/60" }
  const modelName = { five_prime_utr: t("design.contextFivePrimeUtr"), cds: t("design.contextCds"), three_prime_utr: t("design.contextThreePrimeUtr"), feature: t("design.contextAnnotation") }
  const modelShortName = {
    five_prime_utr: t("design.contextLegendFivePrimeUtr"),
    cds: t("design.contextLegendCdsShort"),
    three_prime_utr: t("design.contextLegendThreePrimeUtr"),
    feature: t("design.contextAnnotation"),
  }

  const makeFeatureHoverInfo = (feature, kindLabel) => {
    const title = String(featureLabel(feature, t("design.contextNoFeatureNames")))
    return {
      id: String(feature.kind || "feature") + "-" + String(feature.key || title),
      eyebrow: kindLabel,
      title,
      rows: [
        t("design.contextHoverRange", { range: formatHalfOpenRange(feature.start, feature.end) }),
        t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, feature.start, feature.end) }),
        t("design.contextHoverLength", { length: formatSpan(feature.start, feature.end) }),
        ...(feature.source ? [t("design.contextHoverSource", { source: feature.source })] : []),
      ],
    }
  }

  const tooltipPosition = (event) => {
    const viewportWidth = typeof window === "undefined" ? 1280 : window.innerWidth || 1280
    const viewportHeight = typeof window === "undefined" ? 800 : window.innerHeight || 800
    const tooltipWidth = 320
    const tooltipHeight = 190
    const pointerX = event.clientX > 0 ? event.clientX : viewportWidth / 2
    const pointerY = event.clientY > 0 ? event.clientY : viewportHeight / 2
    const right = pointerX + tooltipWidth + 24 > viewportWidth
    const below = pointerY + tooltipHeight + 24 > viewportHeight
    return {
      left: right ? Math.max(8, pointerX - tooltipWidth - 14) : Math.min(Math.max(8, viewportWidth - tooltipWidth - 8), pointerX + 14),
      top: below ? Math.max(8, pointerY - tooltipHeight - 14) : Math.min(Math.max(8, viewportHeight - tooltipHeight - 8), pointerY + 14),
    }
  }

  function showHover(event, info) {
    setHoverInfo({ ...info, ...tooltipPosition(event) })
  }

  function showFocus(event, info) {
    const focusEvent = { ...event, clientX: 0, clientY: 0 }
    showHover(focusEvent, info)
  }

  function interactiveProps(info) {
    const identity = info.id || info.title
    return {
      role: "img",
      tabIndex: 0,
      focusable: "true",
      "data-pinned": pinnedInfo?.id === identity ? "true" : undefined,
      className: "cursor-help focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary",
      onMouseEnter: (event) => showHover(event, info),
      onFocus: (event) => showFocus(event, info),
      onClick: (event) => {
        event.stopPropagation()
        const positionedInfo = { ...info, ...tooltipPosition(event) }
        setPinnedInfo((current) => current?.id === identity ? null : positionedInfo)
      },
      onMouseLeave: () => setHoverInfo(null),
      onBlur: () => setHoverInfo(null),
    }
  }

  function changeZoom(direction) {
    setHoverInfo(null)
    setPinnedInfo(null)
    setZoom((current) => {
      const currentIndex = Math.max(0, ZOOM_LEVELS.indexOf(current))
      const nextIndex = Math.max(0, Math.min(ZOOM_LEVELS.length - 1, currentIndex + direction))
      return ZOOM_LEVELS[nextIndex]
    })
  }

  function exportSvg() {
    const svg = svgRef.current
    if (!svg) {
      setExportError(true)
      return
    }
    let objectUrl = null
    const anchor = document.createElement("a")
    try {
      const serialized = serializeSvgForExport(svg)
      if (typeof Blob !== "undefined" && typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
        objectUrl = URL.createObjectURL(new Blob([serialized], { type: "image/svg+xml;charset=utf-8" }))
        anchor.href = objectUrl
      } else {
        anchor.href = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(serialized)
      }
      anchor.download = (context.seqid || "primer") + "-10kb-amplicon-map.svg"
      document.body.appendChild(anchor)
      anchor.click()
      setExportError(false)
    } catch {
      setExportError(true)
    } finally {
      anchor.remove()
      if (objectUrl) window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
    }
  }

  return (
    <Card className="overflow-hidden border-primary/20 bg-background shadow-sm">
      <CardHeader className="space-y-1 border-b bg-muted/25 px-4 py-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <CardTitle className="flex items-center gap-2 text-base">
              <Dna className="h-4 w-4 shrink-0 text-primary" />
              <span>{t("design.contextTitle")}</span>
            </CardTitle>
            <p className="mt-1 max-w-3xl text-[11px] leading-relaxed text-muted-foreground">{t("design.contextHint")}</p>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <div role="group" aria-label={t("design.contextZoom")} className="flex items-center rounded border bg-background/70">
              <Button
                variant="ghost"
                size="sm"
                className="h-7 w-7 rounded-r-none p-0"
                onClick={() => changeZoom(-1)}
                disabled={zoom <= ZOOM_LEVELS[0]}
                aria-label={t("design.contextZoomOut")}
                title={t("design.contextZoomOut")}
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 min-w-10 rounded-none border-x px-1 text-[10px] font-mono"
                onClick={() => { setHoverInfo(null); setPinnedInfo(null); setZoom(1) }}
                aria-label={t("design.contextZoomReset")}
                title={t("design.contextZoomReset")}
              >
                {Math.round(zoom * 100)}%
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 w-7 rounded-l-none p-0"
                onClick={() => changeZoom(1)}
                disabled={zoom >= ZOOM_LEVELS[ZOOM_LEVELS.length - 1]}
                aria-label={t("design.contextZoomIn")}
                title={t("design.contextZoomIn")}
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </Button>
            </div>
            {exportError && <span role="status" className="text-[10px] text-destructive">{t("design.contextExportFailed")}</span>}
            <Button variant="outline" size="sm" className="h-8 w-8 p-0" onClick={exportSvg} aria-label={t("design.contextExportSvg")} title={t("design.contextExportSvg")}>
              <Download className="h-3.5 w-3.5" />
            </Button>
            <Badge variant="outline" className="max-w-[12rem] truncate font-mono text-[10px]">{genomeName || context.seqid}</Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3 p-4">
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          <Stat label={t("design.contextWindow")} value={formatNumber(length) + " bp"} />
          <Stat label={t("design.contextCoordinate")} value={context.seqid + ":" + formatNumber(contextStart + 1) + "–" + formatNumber(context.end)} />
          <Stat label={t("design.contextGc")} value={gc.toFixed(1) + "%"} />
          <Stat label={t("design.contextTarget")} value={context.seqid + ":" + formatNumber(context.position)} tone="text-primary" />
        </div>
        <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border/80 bg-background/75 p-2 text-[10px] shadow-xs" role="list" aria-label={t("design.contextLegend")}>
          <span className="mr-1 rounded-md bg-muted px-1.5 py-1 font-semibold uppercase tracking-[0.1em] text-foreground">{t("design.contextLegend")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="h-2.5 w-6 rounded-sm bg-success/70" aria-hidden="true" />{t("design.contextLegendGene")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="h-2.5 w-6 rounded-sm bg-accent/75" aria-hidden="true" />{t("design.contextLegendMrna")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="h-2.5 w-3 rounded-sm bg-warning/80" aria-hidden="true" />{t("design.contextLegendFivePrimeUtr")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="h-2.5 w-3 rounded-sm bg-success/80" aria-hidden="true" />{t("design.contextLegendCds")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="h-2.5 w-3 rounded-sm bg-accent/80" aria-hidden="true" />{t("design.contextLegendThreePrimeUtr")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="h-2.5 w-6 rounded-sm border border-warning bg-warning/20" aria-hidden="true" />{t("design.contextLegendDesign")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1" role="listitem"><span className="w-6 border-t-2 border-primary" aria-hidden="true" />{t("design.contextLegendAmplicon")}</span>
          <span className="ml-auto inline-flex basis-full items-center rounded-md bg-primary/5 px-2 py-1 text-muted-foreground lg:basis-auto">{t("design.contextHoverHint")}</span>
        </div>
        <div className="grid gap-3">
          <div ref={plotRef} className="relative overflow-x-auto rounded-lg border bg-background/80 p-2">
            <svg ref={svgRef} viewBox={"0 0 " + width + " " + height} width={zoomedWidth} height={zoomedHeight} className="block max-w-none" role="img" aria-label={t("design.contextTitle")} onClick={() => setPinnedInfo(null)}>
              <defs>
                <linearGradient id="context-track" x1="0" x2="1">
                  <stop offset="0" stopColor="var(--accent)" stopOpacity=".18" />
                  <stop offset="1" stopColor="var(--accent-soft)" stopOpacity=".2" />
                </linearGradient>
                <marker id="context-primer-arrow" markerWidth="5" markerHeight="5" markerUnits="userSpaceOnUse" refX="4" refY="2.5" orient="auto"><path d="M0,0 L5,2.5 L0,5 z" className="fill-primary" /></marker>
                <marker id="context-primer-arrow-reverse" markerWidth="5" markerHeight="5" markerUnits="userSpaceOnUse" refX="1" refY="2.5" orient="auto"><path d="M5,0 L0,2.5 L5,5 z" className="fill-primary" /></marker>
              </defs>
              <g {...interactiveProps(sequenceHoverInfo)} aria-label={t("design.contextSequence")}>
                <line x1={left} y1="34" x2={width - right} y2="34" className="stroke-border" strokeWidth="8" strokeLinecap="round" />
                <line x1={left} y1="34" x2={width - right} y2="34" stroke="url(#context-track)" strokeWidth="6" strokeLinecap="round" />
                <text x="6" y="38" className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextSequence")}</text>
                <title>{t("design.contextSequence")}</title>
              </g>
              {geneFeatures.map((feature) => {
                const fullLabel = String(featureLabel(feature, t("design.contextNoFeatureNames")))
                const info = makeFeatureHoverInfo(feature, t("design.contextGene"))
                return <g key={"gene-" + feature.key} {...interactiveProps(info)} aria-label={fullLabel}>
                  <rect x={mapX(feature.start)} y={geneY} width={Math.max(3, mapX(feature.end) - mapX(feature.start))} height="13" rx="3" className="fill-success/70" />
                  <title>{fullLabel}</title>
                </g>
              })}
              {hasGeneTrack && <text x="6" y={geneY + 10} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextGene")}</text>}
              {mrnaFeatures.map((feature) => {
                const fullLabel = String(featureLabel(feature, t("design.contextNoFeatureNames")))
                const info = makeFeatureHoverInfo(feature, t("design.contextMrna"))
                return <g key={"mrna-" + feature.key} {...interactiveProps(info)} aria-label={fullLabel}>
                  <rect x={mapX(feature.start)} y={mrnaY} width={Math.max(3, mapX(feature.end) - mapX(feature.start))} height="13" rx="3" className="fill-accent/75" />
                  <title>{fullLabel}</title>
                </g>
              })}
              {hasMrnaTrack && <text x="6" y={mrnaY + 10} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextMrna")}</text>}
              {transcriptModels.map((model, modelIndex) => {
                const y = modelTop + modelIndex * modelRowHeight
                const label = String(model.parent || t("design.contextAnnotation"))
                const modelStart = Math.min(...model.parts.map((part) => part.start))
                const modelEnd = Math.max(...model.parts.map((part) => part.end))
                const modelPartSummary = [...new Set(model.parts.map((part) => modelShortName[part.kind] || modelShortName.feature))].join(" · ")
                const modelInfo = {
                  id: model.key,
                  eyebrow: t("design.contextLegendMrna"),
                  title: label,
                  rows: [
                    t("design.contextHoverRange", { range: formatHalfOpenRange(modelStart, modelEnd) }),
                    t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, modelStart, modelEnd) }),
                    t("design.contextHoverLength", { length: formatSpan(modelStart, modelEnd) }),
                    t("design.contextHoverParts", { count: model.parts.length }),
                  ],
                }
                return <g key={model.key} {...interactiveProps(modelInfo)} aria-label={label + " transcript model"}>
                  <line x1={left} y1={y + 6} x2={width - right} y2={y + 6} className="stroke-border/70" strokeWidth="1" />
                  {model.parts.map((part, partIndex) => {
                    const previous = model.parts[partIndex - 1]
                    const partLabel = modelName[part.kind] || t("design.contextAnnotation")
                    const partShortLabel = modelShortName[part.kind] || modelShortName.feature
                    const partWidth = Math.max(3, mapX(part.end) - mapX(part.start))
                    const partInfo = {
                      id: model.key + "-" + part.key + "-part",
                      eyebrow: partLabel,
                      title: label,
                      rows: [
                        t("design.contextHoverRange", { range: formatHalfOpenRange(part.start, part.end) }),
                        t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, part.start, part.end) }),
                        t("design.contextHoverLength", { length: formatSpan(part.start, part.end) }),
                      ],
                    }
                    return <g key={part.key + "-part"} {...interactiveProps(partInfo)} aria-label={partLabel + " " + formatRange(part.start, part.end)}>
                      {previous && <line x1={mapX(previous.end)} y1={y + 6} x2={mapX(part.start)} y2={y + 6} className="stroke-muted-foreground/55" strokeWidth="2" />}
                      <rect x={mapX(part.start)} y={y} width={partWidth} height="12" rx="2" className={modelClass[part.kind] || modelClass.feature} />
                      {partWidth >= 32 && <text x={mapX(part.start) + 4} y={y + 9} className="fill-foreground" fontSize="8" fontWeight="600" pointerEvents="none">{partShortLabel}</text>}
                      <title>{partLabel + " " + formatRange(part.start, part.end)}</title>
                    </g>
                  })}
                  <text x="6" y={y + 9} className="fill-foreground" fontSize="10" fontWeight="500">{compactLabel(label)}</text>
                  <text x="6" y={y + 22} className="fill-muted-foreground" fontSize="8">{modelPartSummary}</text>
                </g>
              })}
              {!hasTranscriptModels && <text x="4" y={annotationNoticeY} className="fill-muted-foreground" fontSize="10">{t("design.contextUtrMissing")}</text>}
              {normalizedRegions.map((region) => {
                const regionLabel = regionName[region.kind] || region.kind
                const regionInfo = {
                  id: "region-" + region.key,
                  eyebrow: t("design.contextLegendDesign"),
                  title: regionLabel,
                  rows: [
                    t("design.contextHoverRange", { range: formatHalfOpenRange(region.start, region.end) }),
                    t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, region.start, region.end) }),
                    t("design.contextHoverLength", { length: formatSpan(region.start, region.end) }),
                  ],
                }
                return <g key={"region-" + region.key} {...interactiveProps(regionInfo)} aria-label={regionLabel}>
                  <rect x={mapX(region.start)} y={regionY} width={Math.max(3, mapX(region.end) - mapX(region.start))} height="10" rx="2" className={regionClass[region.kind] || "fill-muted/30 stroke-border"} strokeWidth="1" />
                  <title>{regionLabel + " " + formatRange(region.start, region.end)}</title>
                </g>
              })}
              {hasDesignRegions && <text x="6" y={regionY + 8} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextRegionTrack")}</text>}
              {hasMappedPairs && <rect x={left - 12} y={primerTop - 18} width={plotWidth + 12} height={Math.max(28, mappedPairs.length * rowHeight + 18)} rx="8" className="fill-primary/5" pointerEvents="none" />}
              {mappedPairs.map((item) => {
                const { pair, index, leftStart, rightStart, leftEnd, rightEnd, productEnd } = item
                const y = primerTop + index * rowHeight
                const rank = pair.rank ?? (index + 1)
                const payload = { title: t("design.contextHoverPrimer", { rank }) }
                const productSize = number(pair.product_size) > 0 ? number(pair.product_size) : Math.max(1, productEnd - leftStart)
                const validation = pair.validation_score == null ? "—" : number(pair.validation_score).toFixed(1)
                const primerInfo = {
                  id: "primer-" + String(pair.pair_id ?? index),
                  eyebrow: t("design.contextLegendAmplicon"),
                  title: payload.title,
                  rows: [
                    t("design.contextHoverRange", { range: formatHalfOpenRange(leftStart, productEnd) }),
                    t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, leftStart, productEnd) }),
                    t("design.contextHoverProduct", { size: formatNumber(productSize) }),
                    t("design.contextHoverBinding", {
                      left: formatGenomeRange(context.seqid, contextStart, leftStart, leftEnd),
                      right: formatGenomeRange(context.seqid, contextStart, rightStart, rightEnd),
                    }),
                    t("design.contextHoverValidation", { score: validation }),
                    t("design.contextHoverSequence", { left: pair.left_seq || "—", right: pair.right_seq || "—" }),
                  ],
                }
                return <g key={pair.pair_id ?? index} {...interactiveProps(primerInfo)} aria-label={payload.title}>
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
              {hasMappedPairs && <text x="6" y={primerHeadingY} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextPrimerTrack")}</text>}
              <g {...interactiveProps(targetHoverInfo)} aria-label={t("design.contextTarget")}>
                <line x1={targetX} y1="22" x2={targetX} y2={height - 28} className="stroke-primary" strokeWidth="2" strokeDasharray="4 3" />
                <circle cx={targetX} cy="34" r="4" className="fill-primary" />
                <text x={targetX} y="18" textAnchor="middle" className="fill-primary" fontSize="10" fontWeight="600">{t("design.contextTarget")}</text>
                <title>{t("design.contextHoverTarget", { coordinate: context.seqid + ":" + formatNumber(context.position) })}</title>
              </g>
              {ticks.map((tick) => (
                <g key={tick}><line x1={mapX(tick)} y1={height - 29} x2={mapX(tick)} y2={height - 23} className="stroke-border" /><text x={mapX(tick)} y={height - 10} textAnchor="middle" className="fill-muted-foreground" fontSize="9">{tick.toLocaleString()}</text></g>
              ))}
            </svg>
          </div>

        </div>
        <PrimerDetailMap
          context={context}
          contextStart={contextStart}
          length={length}
          target={target}
          mappedPairs={mappedPairs}
          t={t}
        />
        <HoverTooltip info={pinnedInfo || hoverInfo} />
      </CardContent>
    </Card>
  )
})
