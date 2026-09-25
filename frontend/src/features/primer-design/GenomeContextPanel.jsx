import { memo, useEffect, useMemo, useRef, useState } from "react"
import { Dna, Download, MapPin, X, ZoomIn, ZoomOut } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { useT } from "@/shared/lib/i18n"
import { buildPrimerViewModel } from "@/features/primer-design/primerViewModel"
import { packRows, segmentExonContent } from "@/features/primer-design/geneStructure"
import { describeCandidateScreening } from "@/features/primer-design/screeningSummary"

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
  if (String(feature.annotation_track || "").toLowerCase() === "repeat" || /repeat|transposable_element|retrotranspos|mobile_genetic_element/.test(type)) return "repeat"
  if (/five_prime_utr|5.?utr|fiveprimeutr|untranslated_5/.test(type)) return "five_prime_utr"
  if (/three_prime_utr|3.?utr|threeprimeutr|untranslated_3/.test(type)) return "three_prime_utr"
  if (/\bcds\b/.test(type)) return "cds"
  if (/exon/.test(type)) return "exon"
  if (/mrna|transcript|rna/.test(type)) return "transcript"
  if (/\bgene\b/.test(type)) return "gene"
  return "feature"
}

function featureStrand(feature) {
  const attributes = feature?.attributes || {}
  return String(feature?.strand || attributes.strand || attributes.Strand || "").trim()
}

function arrowPoints(x, y, width, height, strand) {
  const knownStrand = String(strand || "").trim()
  if (knownStrand !== "+" && knownStrand !== "-") return ""
  const tipWidth = Math.min(6, Math.max(2, width / 2))
  const coordinates = knownStrand === "-"
    ? [[x + width, y], [x + tipWidth, y], [x, y + height / 2], [x + tipWidth, y + height], [x + width, y + height]]
    : [[x, y], [x + width - tipWidth, y], [x + width, y + height / 2], [x + width - tipWidth, y + height], [x, y + height]]
  return coordinates.map((coordinate) => coordinate.join(",")).join(" ")
}

function featureParent(feature) {
  const attributes = feature.attributes || {}
  return attributes.Parent || attributes.parent || attributes.transcript_id || attributes.gene_id || feature.parent_id || feature.transcript_id || feature.gene_id || feature.feature_id
}


const FUNCTION_ANNOTATION_KEYS = new Set([
  "function", "description", "functional_description", "gene_description", "gene_function",
  "product", "gene_product", "note", "comment", "uniprot_description",
])
const ANNOTATION_ATTRIBUTE_LABEL_KEYS = {
  id: "design.contextAnnotationAttributeId",
  parent: "design.contextAnnotationAttributeParent",
  name: "design.contextAnnotationAttributeName",
  alias: "design.contextAnnotationAttributeAlias",
  gene: "design.contextAnnotationAttributeGene",
  gene_id: "design.contextAnnotationAttributeGeneId",
  transcript_id: "design.contextAnnotationAttributeTranscriptId",
  protein_id: "design.contextAnnotationAttributeProteinId",
  biotype: "design.contextAnnotationAttributeBiotype",
  description: "design.contextAnnotationAttributeDescription",
  product: "design.contextAnnotationAttributeProduct",
  function: "design.contextAnnotationAttributeFunction",
  note: "design.contextAnnotationAttributeNote",
  dbxref: "design.contextAnnotationAttributeDbxref",
  ontology_term: "design.contextAnnotationAttributeOntology",
  canonical_transcript: "design.contextAnnotationAttributeCanonical",
  classification: "design.contextAnnotationAttributeClassification",
  repeat_class: "design.contextAnnotationAttributeRepeatClass",
  repeat_family: "design.contextAnnotationAttributeRepeatFamily",
  family: "design.contextAnnotationAttributeRepeatFamily",
}

function annotationAttributes(feature) {
  const attributes = feature?.attributes
  return attributes && typeof attributes === "object" && !Array.isArray(attributes) ? attributes : {}
}

function normalizeAnnotationAttributeKey(key) {
  return String(key || "").trim().toLowerCase().replace(/[\s-]+/g, "_")
}

function compactAnnotationValue(value) {
  let text = ""
  if (Array.isArray(value)) text = value.join(", ")
  else if (value && typeof value === "object") {
    try { text = JSON.stringify(value) } catch { text = String(value) }
  } else text = String(value ?? "")
  return text.replace(/\s+/g, " ").trim()
}

function annotationIdentifierValues(value) {
  const values = Array.isArray(value) ? value : [value]
  return values.flatMap((item) => String(item ?? "").split(",")).map((item) => item.trim()).filter(Boolean)
}

function annotationCanonicalIdentifiers(feature) {
  const attributes = annotationAttributes(feature)
  const kind = feature.kind || featureKind(feature)
  const explicitIdentifiers = [attributes.ID, attributes.id]
  if (kind === "gene") explicitIdentifiers.push(attributes.gene_id, attributes.gene, feature?.gene_id)
  if (kind === "transcript") explicitIdentifiers.push(attributes.transcript_id, attributes.transcript, feature?.transcript_id)
  const identifiers = explicitIdentifiers.flatMap(annotationIdentifierValues)
  return Array.from(new Set(identifiers.length ? identifiers : [feature?.feature_id, feature?.id].flatMap(annotationIdentifierValues)))
}

function annotationParentIdentifiers(feature) {
  const attributes = annotationAttributes(feature)
  const directParents = [attributes.Parent, attributes.parent, feature?.parent_id, feature?.parent]
    .flatMap(annotationIdentifierValues)
  const kind = feature.kind || featureKind(feature)
  const fallbackParents = directParents.length ? [] : (kind === "transcript"
    ? [attributes.gene_id, attributes.gene, feature?.gene_id]
    : kind === "gene" ? [] : [attributes.transcript_id, attributes.transcript, feature?.transcript_id, attributes.gene_id, attributes.gene, feature?.gene_id])
  const ownIdentifiers = new Set(annotationCanonicalIdentifiers(feature))
  return Array.from(new Set([...directParents, ...fallbackParents.flatMap(annotationIdentifierValues)]))
    .filter((identifier) => !ownIdentifiers.has(identifier))
}

function annotationExpectedParentKinds(feature) {
  const kind = feature.kind || featureKind(feature)
  if (kind === "transcript") return new Set(["gene"])
  if (kind !== "gene") return new Set(["transcript", "gene"])
  return new Set()
}

function annotationCompatibleParent(feature, candidates) {
  const expectedKinds = annotationExpectedParentKinds(feature)
  if (!expectedKinds.size) return null
  const seqid = String(feature.seqid || "")
  const compatible = candidates.filter((candidate) => expectedKinds.has(candidate.kind || featureKind(candidate))
    && (!seqid || String(candidate.seqid || "") === seqid))
  if (compatible.length === 1) return compatible[0]
  if (compatible.length < 2) return null
  const childBounds = fullFeatureBounds(feature)
  const containing = compatible.filter((candidate) => {
    const parentBounds = fullFeatureBounds(candidate)
    return parentBounds.start <= childBounds.start && parentBounds.end >= childBounds.end
  })
  return containing.length === 1 ? containing[0] : null
}

function buildAnnotationGraph(features) {
  const parentsByIdentifier = new Map()
  features.forEach((feature) => {
    annotationCanonicalIdentifiers(feature).forEach((identifier) => {
      const candidates = parentsByIdentifier.get(identifier) || []
      candidates.push(feature)
      parentsByIdentifier.set(identifier, candidates)
    })
  })
  return { parentsByIdentifier }
}

function annotationAncestry(feature, annotationGraph) {
  const ancestry = []
  const unresolvedParents = []
  const seen = new Set()
  let current = feature
  while (current && !seen.has(current) && ancestry.length < 8) {
    ancestry.push(current)
    seen.add(current)
    const parentIds = annotationParentIdentifiers(current)
    if (!parentIds.length) break
    const parent = parentIds
      .map((identifier) => annotationCompatibleParent(current, annotationGraph.parentsByIdentifier.get(identifier) || []))
      .find(Boolean)
    if (!parent) {
      unresolvedParents.push(...parentIds)
      break
    }
    current = parent
  }
  return { ancestry, unresolvedParents: Array.from(new Set(unresolvedParents)) }
}

function annotationSourceLabel(feature, t) {
  const kind = feature.kind || featureKind(feature)
  if (kind === "gene") return t("design.contextGene")
  if (kind === "transcript") return t("design.contextMrna")
  if (kind === "five_prime_utr") return t("design.contextFivePrimeUtr")
  if (kind === "three_prime_utr") return t("design.contextThreePrimeUtr")
  if (kind === "exon") return t("design.contextExon")
  if (kind === "cds") return t("design.contextCds")
  return String(feature.type || t("design.contextAnnotation"))
}

function annotationFeatureIdentity(feature) {
  const attributes = annotationAttributes(feature)
  return compactAnnotationValue(
    attributes.Name || attributes.name || attributes.gene_name || attributes.gene
    || attributes.ID || attributes.id || feature.feature_id || feature.id,
  )
}

function firstAnnotationValue(features, keys) {
  for (const feature of features) {
    for (const [key, value] of Object.entries(annotationAttributes(feature))) {
      if (!keys.has(normalizeAnnotationAttributeKey(key))) continue
      const text = compactAnnotationValue(value)
      if (text) return text
    }
  }
  return ""
}

function annotationAttributeLabel(key, t) {
  const translationKey = ANNOTATION_ATTRIBUTE_LABEL_KEYS[normalizeAnnotationAttributeKey(key)]
  return translationKey ? t(translationKey) : t("design.contextAnnotationCustomAttribute", { attribute: String(key) })
}

function annotationField(t, label, value) {
  return t("design.contextAnnotationField", { label, value })
}

function annotationDetailRows(feature, annotationGraph, t, { includeFunctionStatus = true, includeAncestry = true } = {}) {
  const { ancestry, unresolvedParents } = includeAncestry
    ? annotationAncestry(feature, annotationGraph)
    : { ancestry: [feature], unresolvedParents: [] }
  const hierarchy = [...ancestry].reverse()
  const rows = [annotationField(t, t("design.contextAnnotationFeatureType"), compactAnnotationValue(feature.type || feature.kind || "—"))]
  const strand = featureStrand(feature)
  if (strand && strand !== ".") rows.push(annotationField(t, t("design.contextAnnotationStrand"), strand))
  if (feature.phase != null && feature.phase !== ".") rows.push(annotationField(t, t("design.contextAnnotationPhase"), compactAnnotationValue(feature.phase)))
  if (feature.score != null && feature.score !== ".") rows.push(annotationField(t, t("design.contextAnnotationScore"), compactAnnotationValue(feature.score)))

  const gene = ancestry.find((item) => (item.kind || featureKind(item)) === "gene")
  const transcript = ancestry.find((item) => (item.kind || featureKind(item)) === "transcript")
  if (gene) rows.push(annotationField(t, t("design.contextAnnotationGene"), annotationFeatureIdentity(gene)))
  if (transcript) rows.push(annotationField(t, t("design.contextAnnotationTranscript"), annotationFeatureIdentity(transcript)))
  if (unresolvedParents.length) rows.push(t("design.contextAnnotationParentUnavailable", { parent: unresolvedParents.join(", ") }))
  const proteinId = firstAnnotationValue([feature], new Set(["protein_id", "protein", "proteinid"]))
  if (proteinId) rows.push(annotationField(t, t("design.contextAnnotationProtein"), proteinId))
  const biotype = firstAnnotationValue(ancestry, new Set(["biotype", "gene_biotype", "transcript_biotype"]))
  if (biotype) rows.push(annotationField(t, t("design.contextAnnotationBiotype"), biotype))

  const rawAttributeRows = []
  let hasFunctionAnnotation = false
  hierarchy.forEach((item) => {
    const source = annotationSourceLabel(item, t)
    Object.entries(annotationAttributes(item)).forEach(([key, value]) => {
      const text = compactAnnotationValue(value)
      if (!text) return
      if (FUNCTION_ANNOTATION_KEYS.has(normalizeAnnotationAttributeKey(key))) hasFunctionAnnotation = true
      const label = t("design.contextAnnotationProvenance", {
        source,
        attribute: annotationAttributeLabel(key, t),
      })
      rawAttributeRows.push(annotationField(t, label, text))
    })
  })
  if (includeFunctionStatus && !hasFunctionAnnotation) {
    rows.push(unresolvedParents.length
      ? t("design.contextAnnotationFunctionUnknown")
      : t("design.contextAnnotationFunctionUnavailable"))
  }
  if (!rawAttributeRows.length) return rows
  rows.push(t("design.contextAnnotationAttributes"))
  rows.push(...rawAttributeRows)
  return rows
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

function fullFeatureBounds(feature) {
  const displayStart = number(feature?.start)
  const displayEnd = Math.max(displayStart + 1, number(feature?.end, displayStart + 1))
  const start = number(feature?.full_start ?? feature?.fullStart, displayStart)
  const end = Math.max(start + 1, number(feature?.full_end ?? feature?.fullEnd, displayEnd))
  return { start, end }
}

function featureIsClipped(feature, length) {
  const { start, end } = fullFeatureBounds(feature)
  return start < 0 || end > length
}

function compactLabel(value, maxLength = 26) {
  const text = String(value || "").trim()
  if (!text) return "—"
  return text.length > maxLength ? text.slice(0, maxLength - 1) + "…" : text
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

function HoverTooltip({ info, onClose, closeLabel }) {
  const tooltipRef = useRef(null)
  const closeButtonRef = useRef(null)
  const [position, setPosition] = useState(null)
  const hasInfo = Boolean(info)
  const infoId = info?.id
  const infoLeft = info?.left ?? 0
  const infoTop = info?.top ?? 0
  const isPinned = Boolean(info?.pinned)
  const rowCount = info?.rows?.length ?? 0

  useEffect(() => {
    const element = tooltipRef.current
    if (!hasInfo || !element || typeof window === "undefined") {
      setPosition(null)
      return undefined
    }
    const updatePosition = () => {
      const bounds = element.getBoundingClientRect()
      const margin = 8
      const left = Math.max(margin, Math.min(infoLeft, window.innerWidth - bounds.width - margin))
      const top = Math.max(margin, Math.min(infoTop, window.innerHeight - bounds.height - margin))
      setPosition((current) => current?.left === left && current?.top === top ? current : { left, top })
    }
    updatePosition()
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(updatePosition)
    observer?.observe(element)
    return () => observer?.disconnect()
  }, [hasInfo, infoId, infoLeft, infoTop, isPinned, rowCount])

  useEffect(() => {
    if (isPinned) closeButtonRef.current?.focus()
  }, [infoId, isPinned])

  if (!info) return null
  const resolvedPosition = position || { left: info.left, top: info.top }
  return (
    <div
      ref={tooltipRef}
      id="genome-context-hover-tooltip"
      role={info.pinned ? "dialog" : "tooltip"}
      aria-label={info.pinned ? info.title : undefined}
      aria-modal={info.pinned ? false : undefined}
      onClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => {
        if (event.key === "Escape" && info.pinned) {
          event.preventDefault()
          onClose?.()
        }
      }}
      className={(info.pinned ? "pointer-events-auto" : "pointer-events-none") + " fixed z-50 w-[22rem] max-w-[calc(100vw-1rem)] max-h-[calc(100vh-1rem)] overflow-y-auto overscroll-contain rounded-lg border border-primary/30 bg-background/95 px-3 py-2.5 text-foreground shadow-xl backdrop-blur-sm"}
      style={resolvedPosition}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-[9px] font-semibold tracking-[0.12em] text-primary">{info.eyebrow}</div>
          <div className="mt-0.5 break-words font-mono text-xs font-semibold">{info.title}</div>
        </div>
        {info.pinned && <button ref={closeButtonRef} type="button" className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary" onClick={onClose} aria-label={closeLabel} title={closeLabel}><X className="h-3.5 w-3.5" /></button>}
      </div>
      <div className="mt-2 space-y-1 text-[10px] leading-relaxed text-muted-foreground">
        {info.rows.map((row, index) => <div key={index} className="break-words">{row}</div>)}
      </div>
    </div>
  )
}

function Stat({ label, value, tone = "text-foreground", title }) {
  return (
    <div className="rounded-lg border border-border/80 bg-background/80 px-3 py-2 shadow-xs" title={title || String(value)}>
      <div className="text-[10px] font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}</div>
      <div className={"mt-1 truncate font-mono text-sm font-semibold tabular-nums " + tone}>{value}</div>
    </div>
  )
}



export const GENOME_CONTEXT_WINDOW_SIZES = [10_000, 20_000, 50_000]

const ZOOM_LEVELS = [1, 1.25, 1.5, 2, 2.5, 3]
// Dense repeat tracks keep the first 50 annotations keyboard-focusable; the
// remainder stay pointer-inspectable so tab order stays bounded.
const MAX_FOCUSABLE_REPEAT_FEATURES = 50
export default memo(function GenomeContextPanel({
  context,
  features = [],
  repeatFeatures = [],
  featuresTruncated = false,
  repeatFeaturesTruncated = false,
  loading = false,
  featuresLoading = false,
  repeatLoading = false,
  featuresError = null,
  repeatError = null,
  onRepeatDemandChange = null,
  repeatDataArrived = true,
  genomeName,
  pairs = [],
  regions = {},
  coordinateOffset = 0,
  coordinateMode = false,
  contextWindowSize = GENOME_CONTEXT_WINDOW_SIZES[0],
  onContextWindowSizeChange,
  selectedPairId = null,
  onSelectPairId,
  screenPending = false,
}) {
  const t = useT()
  const svgRef = useRef(null)
  const plotRef = useRef(null)
  const [zoom, setZoom] = useState(1)
  const [exportError, setExportError] = useState(false)
  const [hoverInfo, setHoverInfo] = useState(null)
  const [pinnedInfo, setPinnedInfo] = useState(null)
  const pinnedFallbackRef = useRef(null)
  const [nearbyGenesOpen, setNearbyGenesOpen] = useState(true)
  const [repeatDetailsOpen, setRepeatDetailsOpen] = useState(false)
  const [showRepeatTrack, setShowRepeatTrack] = useState(false)
  // 2026-09-10 design: gene structure is always drawn — no track switch for
  // genes; repeated tracks were merged into one structure row per gene.
  const [expandedCandidateIds, setExpandedCandidateIds] = useState(() => new Set())
  // B3/T12: the transcript list paginates over ALL transcript records in the
  // window — not the first-per-gene subset used for drawing — so hidden
  // isoforms stay reachable without pulling the whole annotation in.
  const TRANSCRIPT_LIST_PAGE = 20
  const [transcriptListLimit, setTranscriptListLimit] = useState(TRANSCRIPT_LIST_PAGE)
  const [geneListLimit, setGeneListLimit] = useState(TRANSCRIPT_LIST_PAGE)
  // B2: the panel reports whether anything needs detailed repeat data; the
  // control layer owns the query enablement so the request stops when both
  // the track and the detail list are closed.
  useEffect(() => {
    onRepeatDemandChange?.(showRepeatTrack || repeatDetailsOpen)
  }, [onRepeatDemandChange, repeatDetailsOpen, showRepeatTrack])
  const pinnedSourceRef = useRef(null)
  const hasCoordinate = Boolean(context?.sequence && context?.seqid && context?.position)
  useEffect(() => {
    setHoverInfo(null)
    setPinnedInfo(null)
    setTranscriptListLimit(TRANSCRIPT_LIST_PAGE)
  }, [context?.seqid, context?.start, context?.position])
  const sequence = String(context?.sequence || "")
  const length = sequence.length
  const target = number(context?.target_start, Math.floor(length / 2))
  const contextStart = number(context?.start)
  const templateOffset = coordinateMode ? number(coordinateOffset) - contextStart : null
  const canMapPairs = templateOffset !== null && Number.isFinite(templateOffset)
  const { mrnaFeatures, geneFeatures, annotationGraph, allTranscripts, geneStructures, structureRowCount } = useMemo(() => {
    const normalizedFeatures = features
      .map((feature, index) => {
        const start = Math.max(0, number(feature.start))
        const end = Math.max(start + 1, number(feature.end, start + 1))
        const stableFeatureId = feature.feature_id || feature.id || feature.attributes?.ID || "context-feature"
        return { ...feature, start, end, kind: featureKind(feature), key: stableFeatureId + ":" + start + "-" + end + ":" + index, _order: index }
      })
      .filter((feature) => feature.start < length && feature.end > 0)
      .sort((a, b) => a.start - b.start)
    const annotationGraph = buildAnnotationGraph(normalizedFeatures)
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
    const selectedTranscriptById = new Map(mrnaFeatures.map((feature) => [String(transcriptId(feature)), feature]))
    const geneFeatures = normalizedFeatures.filter((feature) => feature.kind === "gene")
    const utrFeatures = normalizedFeatures.filter((feature) => feature.kind === "five_prime_utr" || feature.kind === "three_prime_utr")
    const exonFeatures = normalizedFeatures.filter((feature) => feature.kind === "exon")
    const cdsFeatures = normalizedFeatures.filter((feature) => feature.kind === "cds")
    const modelParts = [...utrFeatures, ...exonFeatures, ...cdsFeatures].filter((feature) => {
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
      transcript: selectedTranscriptById.get(parent) || null,
      parts: parts.sort((a, b) => a.start - b.start),
      key: "model-" + parent + "-" + index,
    })).slice(0, 12)
    // 2026-09-10 design: one merged structure row per gene structure. The
    // gene range baseline, its current transcript model, and exon-internal
    // CDS/UTR segments share the row; non-overlapping structures share a row
    // (minimum extra rows via packRows). Isoforms are never fused — each gene
    // keeps its own selected transcript structure.
    //
    // Transcripts without a gene record still get their own row (anchored to
    // the transcript), and parts whose parent annotation is unavailable are
    // drawn from their own span, so a window annotated with mRNA/CDS records
    // alone never silently drops the structure (design: do not infer, but do
    // not hide what is present either).
    const structureAnchors = []
    const claimedModels = new Set()
    geneFeatures.forEach((gene) => {
      const geneId = String(transcriptId(gene))
      const model = transcriptModels.find((candidate) => candidate.transcript
        && String(transcriptGene(candidate.transcript)) === geneId)
        || null
      if (model) claimedModels.add(model.key)
      const transcript = model?.transcript
        || mrnaFeatures.find((tx) => String(transcriptGene(tx)) === geneId)
        || null
      structureAnchors.push({ key: "structure-gene-" + gene.key, gene, model, transcript })
    })
    mrnaFeatures.forEach((transcript) => {
      const geneId = String(transcriptGene(transcript))
      if (geneFeatures.some((gene) => String(transcriptId(gene)) === geneId)) return
      const model = transcriptModels.find((candidate) => candidate.transcript
        && String(transcriptGene(candidate.transcript)) === geneId)
        || null
      if (model) claimedModels.add(model.key)
      structureAnchors.push({ key: "structure-tx-" + transcript.key, gene: null, model, transcript })
    })
    transcriptModels.forEach((model) => {
      if (claimedModels.has(model.key)) return
      structureAnchors.push({ key: "structure-model-" + model.key, gene: null, model, transcript: null })
    })
    const structureSpans = structureAnchors.map((entry) => {
      const partStarts = (entry.model?.parts || []).map((part) => part.start)
      const partEnds = (entry.model?.parts || []).map((part) => part.end)
      const starts = [entry.gene?.start ?? entry.transcript?.start, ...partStarts]
        .filter((value) => Number.isFinite(value))
      const ends = [entry.gene?.end ?? entry.transcript?.end, ...partEnds]
        .filter((value) => Number.isFinite(value))
      return {
        start: starts.length ? Math.min(...starts) : 0,
        end: ends.length ? Math.max(...ends) : 1,
      }
    })
    const geneRows = packRows(structureSpans)
    const structureRowCount = geneRows.length ? Math.max(...geneRows) + 1 : 0
    const geneStructures = structureAnchors.map((entry, index) => ({
      ...entry,
      start: structureSpans[index].start,
      end: structureSpans[index].end,
      row: geneRows[index],
    }))
    return { mrnaFeatures, geneFeatures, transcriptModels, annotationGraph, allTranscripts: annotationOrder.filter((feature) => feature.kind === "transcript"), geneStructures, structureRowCount }
  }, [features, length])
  const normalizedRepeatFeatures = useMemo(() => repeatFeatures
    .map((feature, index) => {
      const start = Math.max(0, number(feature.start))
      const end = Math.max(start + 1, number(feature.end, start + 1))
      const stableFeatureId = feature.feature_id || feature.id || feature.attributes?.ID || "repeat-feature"
      return { ...feature, annotation_track: "repeat", start, end, kind: "repeat", key: "repeat:" + stableFeatureId + ":" + start + "-" + end + ":" + index }
    })
    .filter((feature) => feature.start < length && feature.end > 0)
    .sort((a, b) => a.start - b.start), [repeatFeatures, length])
  const gc = useMemo(() => length ? ((sequence.match(/[GC]/gi) || []).length / length) * 100 : 0, [sequence, length])
  const focusAnnotation = useMemo(() => {
    const annotations = geneFeatures.length ? geneFeatures : mrnaFeatures
    return annotations.find((feature) => {
      const { start, end } = fullFeatureBounds(feature)
      return start <= target && end > target
    }) || annotations[0] || null
  }, [geneFeatures, mrnaFeatures, target])
  const normalizedRegions = useMemo(() => Object.entries(regions || {})
    .flatMap(([kind, items]) => (Array.isArray(items) ? items.map((region, index) => ({ ...region, kind, key: kind + index })) : []))
    .map((region) => {
      const start = number(region.start) + (templateOffset || 0)
      const end = start + number(region.length)
      return { ...region, start, end }
    })
    .filter((region) => region.length > 0 && region.end > 0 && region.start < length),
  [regions, templateOffset, length])

  // A2/C03: the control layer decides selection identity. A null/missing ID
  // means "no selection" — the render layer must not silently fall back to
  // the first candidate or renumber by index.
  const selectedPair = useMemo(() => {
    if (!pairs.length || selectedPairId == null) return null
    return pairs.find((p) => p.pair_id === selectedPairId) || null
  }, [pairs, selectedPairId])

  const selectedPairViewModel = useMemo(() => {
    if (!canMapPairs || !selectedPair) return null
    return buildPrimerViewModel(selectedPair, { templateLength: length, templateOffset })
  }, [canMapPairs, selectedPair, templateOffset, length])

  const selectedMappedPair = useMemo(() => {
    if (!selectedPairViewModel) return null
    const vm = selectedPairViewModel
    if (vm.status === "missing_both") return null
    const productEnd = vm.ampliconInterval?.end
      ?? vm.leftInterval?.end ?? vm.rightInterval?.end ?? vm.probeInterval?.end ?? null
    const leftStart = vm.leftInterval?.start ?? null
    if (productEnd == null || !Number.isFinite(productEnd) || productEnd <= 0
      || (leftStart != null && leftStart >= length)) return null
    return {
      pair: selectedPair,
      leftStart: vm.leftInterval?.start ?? null,
      leftEnd: vm.leftInterval?.end ?? null,
      rightStart: vm.rightInterval?.start ?? null,
      rightEnd: vm.rightInterval?.end ?? null,
      probeStart: vm.probeInterval?.start ?? null,
      probeEnd: vm.probeInterval?.end ?? null,
      productEnd,
      hasLeft: vm.hasLeft, hasRight: vm.hasRight, hasProbe: vm.hasProbe,
      vm,
    }
  }, [selectedPairViewModel, selectedPair, length])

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

  const focusAnnotationBounds = focusAnnotation ? fullFeatureBounds(focusAnnotation) : null
  const focusAnnotationClipped = Boolean(focusAnnotation && featureIsClipped(focusAnnotation, length))
  const focusAnnotationName = focusAnnotation ? String(featureLabel(focusAnnotation, t("design.contextNoFeatureNames"))) : ""
  const focusAnnotationSummary = focusAnnotationBounds
    ? compactLabel(focusAnnotationName, 24) + " · " + formatSpan(focusAnnotationBounds.start, focusAnnotationBounds.end) + (focusAnnotationClipped ? " · " + t("design.contextClippedShort") : "")
    : ""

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

  const structureRowHeight = 30
  const hasRepeatData = normalizedRepeatFeatures.length > 0
  const hasStructureRows = structureRowCount > 0
  const hasRepeatTrack = hasRepeatData && showRepeatTrack
  let nextTrackY = 56
  const repeatY = hasRepeatTrack ? nextTrackY : null
  if (hasRepeatTrack) nextTrackY += 25
  // 2026-09-10 design: gene structure rows are always drawn (no collapse).
  const structureTop = hasStructureRows ? nextTrackY + 6 : null
  if (hasStructureRows) nextTrackY += structureRowCount * structureRowHeight + 4
  if (!hasStructureRows) nextTrackY += 22
  const hasDesignRegions = normalizedRegions.length > 0
  const regionY = hasDesignRegions ? nextTrackY + 10 : null
  if (hasDesignRegions) nextTrackY = regionY + 28
  const hasSelectedPair = Boolean(selectedMappedPair)
  const primerHeadingY = hasSelectedPair ? nextTrackY + 10 : null
  const primerTop = nextTrackY + (hasSelectedPair ? 34 : 16)
  const rowHeight = 38
  const primerRows = hasSelectedPair ? 1 : (pairs.length ? 1 : 0)
  const height = Math.max(184, primerTop + Math.max(primerRows, 1) * rowHeight + 42)
  const zoomedWidth = width * zoom
  const zoomedHeight = height * zoom

  const regionClass = { included: "fill-primary/20 stroke-primary/50", target: "fill-warning/35 stroke-warning", excluded: "fill-destructive/25 stroke-destructive" }
  const regionName = { included: t("design.mapIncluded"), target: t("design.mapTarget"), excluded: t("design.mapExcluded") }
  // 2026-09-10 palette (theme semantic tokens, verified in both themes):
  // CDS solid deep green inside an exon outline; 5′UTR light teal (accent),
  // 3′UTR light orange (warning); non-coding exon keeps a light fill.
  const modelClass = { five_prime_utr: "fill-accent/70", exon: "fill-success/10 stroke-success/60", cds: "fill-success/85", three_prime_utr: "fill-warning/60", feature: "fill-muted-foreground/60" }
  const modelName = { five_prime_utr: t("design.contextFivePrimeUtr"), exon: t("design.contextExon"), cds: t("design.contextCds"), three_prime_utr: t("design.contextThreePrimeUtr"), feature: t("design.contextAnnotation") }

  const makeFeatureHoverInfo = (feature, kindLabel, detailOptions) => {
    const title = String(featureLabel(feature, t("design.contextNoFeatureNames")))
    const fullBounds = fullFeatureBounds(feature)
    const clipped = featureIsClipped(feature, length)
    return {
      id: String(feature.kind || "feature") + "-" + String(feature.key || title),
      eyebrow: kindLabel,
      title,
      rows: [
        t("design.contextHoverRange", { range: formatHalfOpenRange(feature.start, feature.end) }),
        t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, fullBounds.start, fullBounds.end) }),
        t("design.contextHoverLength", { length: formatSpan(fullBounds.start, fullBounds.end) }),
        ...(clipped ? [
          t("design.contextHoverVisibleLength", { length: formatSpan(feature.start, feature.end) }),
          t("design.contextHoverClipped"),
        ] : []),
        ...annotationDetailRows(feature, annotationGraph, t, detailOptions),
        ...(feature.source ? [t("design.contextHoverSource", { source: feature.source })] : []),
      ],
    }
  }

  const tooltipPosition = (event) => {
    const viewportWidth = typeof window === "undefined" ? 1280 : window.innerWidth || 1280
    const viewportHeight = typeof window === "undefined" ? 800 : window.innerHeight || 800
    const pointerX = event.clientX > 0 ? event.clientX : viewportWidth / 2
    const pointerY = event.clientY > 0 ? event.clientY : viewportHeight / 2
    return {
      left: Math.max(8, Math.min(pointerX + 14, viewportWidth - 8)),
      top: Math.max(8, Math.min(pointerY + 14, viewportHeight - 8)),
    }
  }

  function showHover(event, info) {
    setHoverInfo({ ...info, ...tooltipPosition(event) })
  }

  function showFocus(event, info) {
    const focusEvent = { ...event, clientX: 0, clientY: 0 }
    showHover(focusEvent, info)
  }

  function closePinnedInfo(restoreFocus = false) {
    setPinnedInfo(null)
    if (restoreFocus) {
      const source = pinnedSourceRef.current
      if (source?.isConnected) {
        source.focus?.()
      } else if (pinnedFallbackRef.current?.isConnected) {
        // B1: the original trigger was unmounted (list collapsed, window
        // changed) — restore focus to its section control instead of letting
        // focus drop or landing on an unrelated stale glyph.
        pinnedFallbackRef.current.focus?.()
      }
    }
    pinnedSourceRef.current = null
    pinnedFallbackRef.current = null
  }

  function pinInfo(event, info, identity) {
    const positionedInfo = { ...info, ...tooltipPosition(event) }
    setPinnedInfo((current) => {
      if (current?.id === identity) return null
      pinnedSourceRef.current = event.currentTarget
      pinnedFallbackRef.current = null
      return positionedInfo
    })
  }

  function openFeatureDetails(event, info) {
    // B1: single entry point for list-driven details. The click must not
    // bubble to the CardContent blank-area handler (which closes pinned
    // details) or the detail would be destroyed in the same event chain.
    // The originating list button is the pinned source; the owning section
    // toggle is the focus fallback if the button unmounts before close.
    event.preventDefault()
    event.stopPropagation()
    const identity = info.id || info.title
    pinnedSourceRef.current = event.currentTarget
    pinnedFallbackRef.current = event.currentTarget
      .closest("[data-context-section]")
      ?.querySelector("button[aria-expanded]") || null
    setPinnedInfo((current) => {
      if (current?.id === identity) {
        pinnedSourceRef.current = null
        pinnedFallbackRef.current = null
        return null
      }
      return { ...info, ...tooltipPosition(event) }
    })
  }

  function pointerOnlyProps(info) {
    const identity = info.id || info.title
    return {
      "aria-hidden": "true",
      className: "cursor-help",
      onMouseEnter: (event) => showHover(event, info),
      onMouseLeave: () => setHoverInfo(null),
      onClick: (event) => {
        event.stopPropagation()
        pinInfo(event, info, identity)
      },
    }
  }

  function interactiveProps(info) {
    const identity = info.id || info.title
    return {
      role: "button",
      tabIndex: 0,
      focusable: "true",
      "aria-pressed": pinnedInfo?.id === identity,
      "aria-describedby": "genome-context-hover-tooltip",
      "data-pinned": pinnedInfo?.id === identity ? "true" : undefined,
      className: "cursor-help focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary",
      onMouseEnter: (event) => showHover(event, info),
      onFocus: (event) => {
        event.stopPropagation()
        showFocus(event, info)
      },
      onKeyDown: (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          event.stopPropagation()
          pinInfo(event, info, identity)
        } else if (event.key === "Escape") {
          event.preventDefault()
          event.stopPropagation()
          closePinnedInfo()
        }
      },
      onClick: (event) => {
        event.stopPropagation()
        pinInfo(event, info, identity)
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
      anchor.download = (context.seqid || "primer") + "-" + Math.max(1, Math.round(length / 1000)) + "kb-amplicon-map.svg"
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
            <p className="mt-1 max-w-3xl text-[11px] leading-relaxed text-muted-foreground">{t("design.contextHint", { size: formatNumber(length) })}</p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center justify-end gap-1.5">
            {typeof onContextWindowSizeChange === "function" && (
              <label className="flex items-center gap-1 rounded-md border bg-background/70 px-1.5 py-1 text-[10px] text-muted-foreground">
                <span className="whitespace-nowrap">{t("design.contextWindowSelect")}</span>
                <Select
                  className="w-[5.5rem]"
                  value={String(contextWindowSize)}
                  onChange={(event) => {
                    const nextSize = Number(event.target.value)
                    if (GENOME_CONTEXT_WINDOW_SIZES.includes(nextSize)) onContextWindowSizeChange(nextSize)
                  }}
                  aria-label={t("design.contextWindowSelect")}
                >
                  {GENOME_CONTEXT_WINDOW_SIZES.map((size) => (
                    <option key={size} value={size}>{t("design.contextWindowOption", { size: formatNumber(size / 1000) })}</option>
                  ))}
                </Select>
              </label>
            )}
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
      <CardContent className="space-y-3 p-4" onClick={() => closePinnedInfo()}>
        <div className="grid gap-2 sm:grid-cols-3">
          <Stat label={t("design.contextWindow")} value={formatNumber(length) + " bp · GC " + gc.toFixed(1) + "%"} />
          <Stat label={t("design.contextCoordinate")} value={context.seqid + ":" + formatNumber(contextStart + 1) + "–" + formatNumber(context.end) + " · " + t("design.contextTargetShort", { pos: formatNumber(context.position) })} tone="text-primary" />
          {focusAnnotation && <Stat label={t("design.contextActiveAnnotation")} value={focusAnnotationSummary} title={focusAnnotationName + " · " + formatSpan(focusAnnotationBounds.start, focusAnnotationBounds.end)} />}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border/80 bg-background/75 p-2 text-[10px] shadow-xs" role="group" aria-label={t("design.contextLegend")}>
          <span className="mr-1 rounded-md bg-muted px-1.5 py-1 font-semibold uppercase tracking-[0.1em] text-foreground">{t("design.contextLegend")}</span>
          {hasRepeatData && <button type="button" className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 hover:bg-muted/50" onClick={() => setShowRepeatTrack((v) => !v)} aria-pressed={showRepeatTrack}><span className="h-2.5 w-6 rounded-sm border border-warning/80 bg-warning/45" aria-hidden="true" />{showRepeatTrack ? t("design.hideRepeatTrack") : t("design.showRepeatTrack")}</button>}
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><span className="h-0.5 w-6 rounded bg-muted-foreground/50" aria-hidden="true" />{t("design.contextLegendGeneRange")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><span className="h-2 w-3 rounded-[1px] bg-accent/70" aria-hidden="true" />{t("design.contextLegendFivePrimeUtr")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><span className="h-2.5 w-3 rounded-sm border border-success/60 bg-success/10" aria-hidden="true" />{t("design.contextLegendExon")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><span className="h-2.5 w-3 rounded-sm bg-success/85" aria-hidden="true" />{t("design.contextLegendCds")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><svg className="h-2 w-3 fill-accent/80" viewBox="0 0 12 8" aria-hidden="true"><path d="M0 0h8l4 4-4 4H0z" /></svg>{t("design.contextLegendThreePrimeUtr")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><span className="h-2.5 w-6 rounded-sm border border-warning bg-warning/20" aria-hidden="true" />{t("design.contextLegendDesign")}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1"><span className="w-6 border-t-2 border-primary" aria-hidden="true" />{t("design.contextLegendAmplicon")}</span>
          {featuresTruncated && <span role="status" className="inline-flex items-center rounded-md bg-warning/10 px-2 py-1 text-warning">{t("design.contextFeaturesTruncated")}</span>}
          {repeatFeaturesTruncated && <span role="status" className="inline-flex items-center rounded-md bg-warning/10 px-2 py-1 text-warning">{t("design.contextRepeatTruncated")}</span>}
          <span className="ml-auto inline-flex basis-full items-center rounded-md bg-primary/5 px-2 py-1 text-muted-foreground lg:basis-auto">{t("design.contextHoverHint")}</span>
        </div>
        <div className="grid gap-3">
          <div ref={plotRef} className="relative overflow-x-auto rounded-lg border bg-background/80 p-2">
            <svg ref={svgRef} data-testid="genome-context-map" viewBox={"0 0 " + width + " " + height} width={zoomedWidth} height={zoomedHeight} className="block max-w-none" role="group" aria-label={t("design.contextTitle")} onClick={() => closePinnedInfo()}>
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
              {hasRepeatTrack && <g role="group" aria-label={t("design.contextRepeatSummary", { count: normalizedRepeatFeatures.length, focusable: Math.min(normalizedRepeatFeatures.length, MAX_FOCUSABLE_REPEAT_FEATURES) })}>
                {normalizedRepeatFeatures.map((feature, index) => {
                  const fullLabel = String(feature.attributes?.Name || feature.attributes?.name || feature.name || featureLabel(feature, t("design.contextLegendRepeat")))
                  const info = makeFeatureHoverInfo({ ...feature, label: fullLabel }, t("design.contextLegendRepeat"), { includeFunctionStatus: false, includeAncestry: false })
                  const keyboardAccessible = index < MAX_FOCUSABLE_REPEAT_FEATURES
                  return <g key={feature.key} {...(keyboardAccessible ? interactiveProps(info) : pointerOnlyProps(info))} data-feature-id={feature.feature_id || feature.key} aria-label={keyboardAccessible ? t("design.contextRepeatFeatureLabel", { feature: fullLabel }) : undefined}>
                    <rect x={mapX(feature.start)} y={repeatY} width={Math.max(3, mapX(feature.end) - mapX(feature.start))} height="13" rx="2" className="fill-warning/45 stroke-warning/80" strokeWidth="1" />
                    <title>{t("design.contextRepeatFeatureLabel", { feature: fullLabel })}</title>
                  </g>
                })}
              </g>}
              {hasRepeatTrack && <text x="6" y={repeatY + 10} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextLegendRepeat")}</text>}
              {repeatLoading && !hasRepeatTrack && <text x="6" y={repeatY != null ? repeatY + 10 : 80} className="fill-muted-foreground" fontSize="10">{t("design.contextRepeatLoading")}</text>}
              {geneStructures.map((gs) => {
                const y = structureTop + gs.row * structureRowHeight
                const gene = gs.gene
                const anchor = gene || gs.transcript || null
                const geneLabel = anchor
                  ? String(featureLabel(anchor, t("design.contextNoFeatureNames")))
                  : String(gs.model?.parent || t("design.contextAnnotation"))
                const anchorKind = gene ? t("design.contextGene") : gs.transcript ? t("design.contextMrna") : t("design.contextAnnotation")
                const geneInfo = anchor ? makeFeatureHoverInfo(anchor, anchorKind) : null
                const geneStartX = mapX(gs.start)
                const geneEndX = mapX(gs.end)
                const baselineY = y + 9
                const strand = featureStrand(gs.transcript || gene)
                const parts = gs.model?.parts || []
                const exonParts = parts.filter((part) => part.kind === "exon")
                const cdsParts = parts.filter((part) => part.kind === "cds")
                const utrParts = parts.filter((part) => part.kind === "five_prime_utr" || part.kind === "three_prime_utr")
                const standaloneParts = exonParts.length ? parts.filter((part) => part.kind !== "exon" && !exonParts.some((exon) => part.end > exon.start && part.start < exon.end)) : parts
                return (
                  <g key={gs.key} aria-label={geneLabel + " structure"}>
                    {/* gene range baseline + name */}
                    <g {...(geneInfo ? interactiveProps(geneInfo) : { "aria-hidden": "true" })} aria-label={geneLabel}>
                      <line x1={geneStartX} y1={baselineY} x2={geneEndX} y2={baselineY} className="stroke-muted-foreground/40" strokeWidth="3" strokeLinecap="round" />
                      <text x={geneStartX} y={y + 4} className="fill-foreground" fontSize="9" fontWeight="600">{geneLabel}</text>
                      <title>{geneLabel}</title>
                    </g>
                    {/* transcript structure on the same row */}
                    {parts.length > 0 && (() => {
                      const sortedParts = [...parts].sort((a, b) => a.start - b.start)
                      const drawnSegments = []
                      sortedParts.forEach((part, partIndex) => {
                        const previous = sortedParts[partIndex - 1]
                        if (previous && part.start > previous.end) {
                          drawnSegments.push({ type: "intron", from: previous.end, to: part.start, strand })
                        }
                      })
                      const structureStartX = mapX(Math.min(...sortedParts.map((part) => part.start)))
                      const structureEndX = mapX(Math.max(...sortedParts.map((part) => part.end)))
                      return (
                        <g>
                          {/* intron connectors with strand arrowhead on the last segment */}
                          {drawnSegments.map((segment, index) => (
                            <line key={"intron-" + index} x1={mapX(segment.from)} y1={baselineY} x2={mapX(segment.to)} y2={baselineY} className="stroke-muted-foreground/55" strokeWidth="1.5" />
                          ))}
                          {exonParts.length > 0 && exonParts.map((exon) => {
                            const segments = segmentExonContent(exon, cdsParts, utrParts)
                            const exonX = mapX(exon.start)
                            const exonW = Math.max(3, mapX(exon.end) - exonX)
                            return (
                              <g key={exon.key} {...interactiveProps({ ...makeFeatureHoverInfo(exon, t("design.contextExon")), id: gs.key + "-" + exon.key })} data-feature-id={exon.feature_id || exon.key} aria-label={t("design.contextExon") + " " + formatRange(exon.start, exon.end)}>
                                <rect x={exonX} y={y + 3} width={exonW} height="12" rx="2" className={modelClass.exon} strokeWidth="1" data-feature-shape="exon-box" />
                                {segments.utr5.map((segment, index) => (
                                  <rect key={"u5-" + index} x={mapX(segment.start)} y={y + 3} width={Math.max(2, mapX(segment.end) - mapX(segment.start))} height="12" className="fill-accent/70" pointerEvents="none" />
                                ))}
                                {segments.utr3.map((segment, index) => (
                                  <rect key={"u3-" + index} x={mapX(segment.start)} y={y + 3} width={Math.max(2, mapX(segment.end) - mapX(segment.start))} height="12" className="fill-warning/60" pointerEvents="none" />
                                ))}
                                {segments.cds.map((segment, index) => {
                                  const cdsFeature = cdsParts.find((part) => part.start <= segment.start && part.end >= segment.end) || cdsParts[0]
                                  const cdsInfo = makeFeatureHoverInfo(cdsFeature, t("design.contextCds"))
                                  return (
                                    <g key={"cds-" + index} {...interactiveProps(cdsInfo)} data-feature-id={cdsFeature?.feature_id || undefined} aria-label={t("design.contextCds") + " " + formatRange(segment.start, segment.end)}>
                                      <rect x={mapX(segment.start)} y={y + 3} width={Math.max(2, mapX(segment.end) - mapX(segment.start))} height="12" className="fill-success/85" data-feature-shape="cds-segment" />
                                      <title>{t("design.contextCds") + " " + formatRange(segment.start, segment.end)}</title>
                                    </g>
                                  )
                                })}
                                <title>{t("design.contextExon") + " " + formatRange(exon.start, exon.end)}</title>
                              </g>
                            )
                          })}
                          {standaloneParts.map((part) => {
                            const partLabel = modelName[part.kind] || t("design.contextAnnotation")
                            const partX = mapX(part.start)
                            const partWidth = Math.max(3, mapX(part.end) - partX)
                            const isUtr = part.kind === "five_prime_utr" || part.kind === "three_prime_utr"
                            const partHeight = isUtr ? 8 : 12
                            const partY = y + (12 - partHeight) / 2 + 3
                            const isThreePrimeUtr = part.kind === "three_prime_utr"
                            const points = isThreePrimeUtr ? arrowPoints(partX, partY, partWidth, partHeight, featureStrand(part)) : ""
                            const partInfo = {
                              ...makeFeatureHoverInfo(part, partLabel),
                              id: gs.key + "-" + part.key + "-part",
                            }
                            return (
                              <g key={part.key + "-standalone"} {...interactiveProps(partInfo)} data-feature-id={part.feature_id || part.key} aria-label={partLabel + " " + formatRange(part.start, part.end)}>
                                {isThreePrimeUtr && points ? (
                                  <polygon points={points} className={modelClass[part.kind] || modelClass.feature} strokeWidth="1" data-feature-shape="utr-arrow" />
                                ) : (
                                  <rect x={partX} y={partY} width={partWidth} height={partHeight} rx={isUtr ? "1.5" : "2"} className={modelClass[part.kind] || modelClass.feature} data-feature-shape={isUtr ? "utr-box" : "feature-box"} />
                                )}
                                <title>{partLabel + " " + formatRange(part.start, part.end)}</title>
                              </g>
                            )
                          })}
                          {/* strand direction arrow at the transcript end */}
                          {strand === "+" && <polygon points={(structureEndX) + "," + (baselineY - 4) + " " + (structureEndX + 7) + "," + baselineY + " " + (structureEndX) + "," + (baselineY + 4)} className="fill-success/80" aria-hidden="true" />}
                          {strand === "-" && <polygon points={(structureStartX) + "," + (baselineY - 4) + " " + (structureStartX - 7) + "," + baselineY + " " + (structureStartX) + "," + (baselineY + 4)} className="fill-success/80" aria-hidden="true" />}
                        </g>
                      )
                    })()}
                    {!gs.model && gs.transcript && (() => {
                      const txInfo = makeFeatureHoverInfo(gs.transcript, t("design.contextMrna"))
                      return (
                        <g {...interactiveProps(txInfo)} aria-label={String(gs.transcript.feature_id || geneLabel)}>
                          <line x1={geneStartX} y1={y + 5} x2={geneEndX} y2={y + 5} className="stroke-accent/70" strokeWidth="4" strokeLinecap="round" />
                          <title>{String(gs.transcript.feature_id || geneLabel)}</title>
                        </g>
                      )
                    })()}
                  </g>
                )
              })}
              {featuresLoading && geneFeatures.length === 0 && mrnaFeatures.length === 0 && <text x="6" y={structureTop != null ? structureTop + 10 : 105} className="fill-muted-foreground" fontSize="10">{t("design.contextAnnotationLoading")}</text>}
              {!featuresLoading && geneFeatures.length === 0 && mrnaFeatures.length === 0 && <text x="6" y={structureTop != null ? structureTop + 10 : 105} className="fill-muted-foreground" fontSize="10">{t("design.contextAnnotationMissing")}</text>}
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
              {hasSelectedPair && <rect x={left - 12} y={primerTop - 18} width={plotWidth + 12} height={Math.max(28, rowHeight + 18)} rx="8" className="fill-primary/5" pointerEvents="none" />}
              {selectedMappedPair && (() => {
                const { pair, leftStart, leftEnd, rightStart, rightEnd, probeStart, probeEnd, productEnd, hasLeft, hasRight, hasProbe } = selectedMappedPair
                const y = primerTop
                const rank = pair.rank ?? 1
                const isPair = hasLeft && hasRight
                const payload = { title: t("design.contextHoverPrimer", { rank }) }
                const productSize = number(pair.product_size) > 0 ? number(pair.product_size) : Math.max(1, (hasLeft ? productEnd - leftStart : productEnd - (hasRight ? rightStart : probeStart)))
                const validation = pair.validation_score == null ? "—" : number(pair.validation_score).toFixed(1)
                const rangeStart = hasLeft ? leftStart : hasRight ? rightStart : probeStart
                const rangeEnd = hasLeft && hasRight ? productEnd : hasLeft ? leftEnd : hasRight ? rightEnd : probeEnd
                const primerInfo = {
                  id: "primer-" + String(pair.pair_id ?? "selected"),
                  eyebrow: t("design.contextLegendAmplicon"),
                  title: payload.title,
                  rows: [
                    t("design.contextHoverRange", { range: formatHalfOpenRange(rangeStart, rangeEnd) }),
                    t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, rangeStart, rangeEnd) }),
                    ...(isPair ? [t("design.contextHoverProduct", { size: formatNumber(productSize) })] : []),
                    ...(hasLeft ? [t("design.contextHoverBinding", { left: formatGenomeRange(context.seqid, contextStart, leftStart, leftEnd), right: formatGenomeRange(context.seqid, contextStart, rightStart, rightEnd) })] : []),
                    t("design.contextHoverValidation", { score: validation }),
                    t("design.contextHoverSequence", { left: pair.left_seq || "—", right: pair.right_seq || "—" }),
                  ],
                }
                return <g key={pair.pair_id ?? "selected"} {...interactiveProps(primerInfo)} aria-label={payload.title}>
                  {/* Product line for pair mode */}
                  {isPair && <line x1={mapX(leftStart)} y1={y} x2={mapX(productEnd)} y2={y} className="stroke-primary/20" strokeWidth="5" strokeLinecap="round" />}
                  {/* Left primer */}
                  {hasLeft && <>
                    <line x1={mapX(leftStart)} y1={isPair ? y - 7 : y} x2={mapX(leftEnd)} y2={isPair ? y - 7 : y} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" markerEnd="url(#context-primer-arrow)" />
                    <circle cx={mapX(leftStart)} cy={y} r="3" className="fill-primary" />
                  </>}
                  {/* Right primer */}
                  {hasRight && <>
                    <line x1={mapX(rightStart)} y1={isPair ? y + 7 : y} x2={mapX(rightEnd)} y2={isPair ? y + 7 : y} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" markerStart="url(#context-primer-arrow-reverse)" />
                    <circle cx={mapX(productEnd)} cy={y} r="3" className="fill-primary" />
                  </>}
                  {/* Probe */}
                  {hasProbe && !hasLeft && !hasRight && <>
                    <line x1={mapX(probeStart)} y1={y} x2={mapX(probeEnd)} y2={y} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" />
                    <circle cx={mapX(probeStart)} cy={y} r="3" className="fill-primary" />
                    <circle cx={mapX(probeEnd)} cy={y} r="3" className="fill-primary" />
                  </>}
                  <text x="6" y={y + 4} className="fill-muted-foreground" fontSize="10">#{rank}</text>
                  <title>{payload.title + " " + formatRange(rangeStart, rangeEnd)}</title>
                </g>
              })()}
              {pairs.length > 0 && !selectedMappedPair && <text x={left} y={primerTop + 4} className="fill-muted-foreground" fontSize="10">{selectedPair ? t("design.contextPrimerUnavailable") : t("design.noCandidate")}</text>}
              {hasSelectedPair && <text x="6" y={primerHeadingY} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextPrimerTrack")}</text>}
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
        {/* Collapsible sections */}
        {pairs.length > 0 && (
          <div className="space-y-2">
        {/* 2026-09-10: two-line candidate summaries below the map. Line 1:
            rank, product length, F/R Tm, status badge. Line 2: honest
            screening evidence. Selecting a candidate and expanding its
            details are separate actions (separate buttons). */}
        {pairs.length > 0 && (
          <div className="space-y-1.5" role="list" aria-label={t("design.candidateSummaryList")}>
            {pairs.slice(0, 50).map((pair, index) => {
              const id = pair.pair_id ?? index
              const isCurrent = id === selectedPairId
              const expanded = expandedCandidateIds.has(id)
              const summaryVm = buildPrimerViewModel(pair)
              const screening = describeCandidateScreening(pair)
              const screeningKind = screening.kind === "not_screened" && screenPending ? "running" : screening.kind
              const detailId = "candidate-detail-" + String(id)
              const bowtie = pair.bowtie || null
              const offTargetHits = [
                ...(Array.isArray(bowtie?.left_hits) ? bowtie.left_hits : []).map((hit) => ({ ...hit, side: "F" })),
                ...(Array.isArray(bowtie?.right_hits) ? bowtie.right_hits : []).map((hit) => ({ ...hit, side: "R" })),
              ].filter((hit) => Number(hit?.mismatches || 0) > 0 || Number(hit?.gaps || 0) > 0)
              const screeningParams = screeningKind === "off_target_products"
                ? { count: screening.count }
                : screeningKind === "single_side_hits"
                  ? { left: screening.left, right: screening.right }
                  : screeningKind === "failed"
                    ? { engines: (screening.engines || []).join(", ") }
                    : {}
              const screeningText = t("design.screen." + screeningKind, screeningParams)
                + (screening.truncated ? t("design.screen.truncatedSuffix") : "")
              const formatTmOrGc = (value) => (value != null && Number.isFinite(Number(value)) ? Number(value).toFixed(1) : "\u2014")
              const copySequence = (sequence) => {
                if (typeof navigator !== "undefined" && navigator.clipboard?.writeText && sequence) {
                  navigator.clipboard.writeText(sequence).catch(() => {})
                }
              }
              return (
                <div
                  key={String(id)}
                  role="listitem"
                  className={"rounded-lg border px-3 py-2 " + (isCurrent ? "border-primary/50 bg-primary/5 ring-1 ring-primary/60" : "border-border/70")}
                >
                  <div className="flex items-start justify-between gap-2">
                    <button
                      type="button"
                      className="min-w-0 flex-1 text-left"
                      onClick={() => onSelectPairId?.(id)}
                      aria-pressed={isCurrent}
                    >
                      <span className="flex flex-wrap items-center gap-2 text-xs">
                        <span className={"font-mono " + (isCurrent ? "font-semibold text-primary" : "text-foreground")}>#{pair.rank ?? index + 1}</span>
                        <span>{t("design.candidateProduct", { size: pair.product_size ?? "\u2014" })}</span>
                        <span className="text-muted-foreground">{t("design.candidateTm", { left: formatTmOrGc(pair.left_tm), right: formatTmOrGc(pair.right_tm) })}</span>
                        {summaryVm?.lengthConflict && (
                          <Badge variant="warning" className="text-[10px]" title={summaryVm.statusReason || ""}>
                            {t("design.candidateLengthConflict", {
                              reported: summaryVm.reportedProductSize ?? "\u2014",
                              computed: summaryVm.ampliconInterval?.length ?? "\u2014",
                            })}
                          </Badge>
                        )}
                        <Badge variant={pair.validation_status === "pass" ? "success" : pair.validation_status === "fail" ? "destructive" : pair.validation_status === "warning" ? "warning" : "outline"} className="text-[10px]">
                          {pair.recommendation_tier
                            ? t("pair.recommendation." + pair.recommendation_tier)
                            : pair.validation_status
                              ? t("pair.risk." + pair.validation_status)
                              : t("pair.recommendation.pending")}
                        </Badge>
                      </span>
                      <span className="mt-0.5 block text-[11px] text-muted-foreground">{screeningText}</span>
                    </button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 shrink-0 px-2 text-xs"
                      aria-expanded={expanded}
                      aria-controls={detailId}
                      onClick={() => setExpandedCandidateIds((current) => {
                        const next = new Set(current)
                        if (next.has(id)) next.delete(id)
                        else next.add(id)
                        return next
                      })}
                    >
                      {expanded ? t("design.collapseDetails") : t("design.expandDetails")}
                    </Button>
                  </div>
                  {expanded && (
                    <div id={detailId} className="mt-2 space-y-2 border-t pt-2">
                      <div className="grid gap-2 sm:grid-cols-2">
                        {(pair.left_seq || pair.left_length != null) && (
                          <div className="rounded-md border bg-background/60 px-2 py-1.5">
                            <div className="flex items-center justify-between">
                              <span className="text-[10px] uppercase tracking-wide text-muted-foreground">{t("pair.leftPrimer")}</span>
                              {pair.left_seq && <button type="button" className="rounded px-1 text-[10px] text-muted-foreground hover:bg-muted" onClick={() => copySequence(pair.left_seq)}>{t("design.copySequence")}</button>}
                            </div>
                            <div className="mt-1 font-mono text-xs break-all" title={pair.left_seq}>{pair.left_seq || "\u2014"}</div>
                            <div className="mt-1 text-[10px] text-muted-foreground">Tm {formatTmOrGc(pair.left_tm)} · GC {formatTmOrGc(pair.left_gc)}%</div>
                          </div>
                        )}
                        {(pair.right_seq || pair.right_length != null) && (
                          <div className="rounded-md border bg-background/60 px-2 py-1.5">
                            <div className="flex items-center justify-between">
                              <span className="text-[10px] uppercase tracking-wide text-muted-foreground">{t("pair.rightPrimer")}</span>
                              {pair.right_seq && <button type="button" className="rounded px-1 text-[10px] text-muted-foreground hover:bg-muted" onClick={() => copySequence(pair.right_seq)}>{t("design.copySequence")}</button>}
                            </div>
                            <div className="mt-1 font-mono text-xs break-all" title={pair.right_seq}>{pair.right_seq || "\u2014"}</div>
                            <div className="mt-1 text-[10px] text-muted-foreground">Tm {formatTmOrGc(pair.right_tm)} · GC {formatTmOrGc(pair.right_gc)}%</div>
                          </div>
                        )}
                        {(pair.internal_seq || pair.internal_length != null) && (
                          <div className="rounded-md border bg-background/60 px-2 py-1.5 sm:col-span-2">
                            <div className="flex items-center justify-between">
                              <span className="text-[10px] uppercase tracking-wide text-muted-foreground">{t("pair.internalProbe")}</span>
                              {pair.internal_seq && <button type="button" className="rounded px-1 text-[10px] text-muted-foreground hover:bg-muted" onClick={() => copySequence(pair.internal_seq)}>{t("design.copySequence")}</button>}
                            </div>
                            <div className="mt-1 font-mono text-xs break-all" title={pair.internal_seq}>{pair.internal_seq || "\u2014"}</div>
                            <div className="mt-1 text-[10px] text-muted-foreground">Tm {formatTmOrGc(pair.internal_tm)} · GC {formatTmOrGc(pair.internal_gc)}%</div>
                          </div>
                        )}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {t("design.candidateBindingRange", {
                          left: pair.left_start != null ? formatNumber(pair.left_start + 1) : "\u2014",
                          right: pair.right_start != null ? formatNumber(pair.right_start + 1) : "\u2014",
                        })}
                      </div>
                      {offTargetHits.length > 0 && (
                        <div>
                          <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{t("design.offTargetTable")}</div>
                          <table className="mt-1 w-full text-left text-[10px]">
                            <thead>
                              <tr className="text-muted-foreground">
                                <th className="py-0.5 pr-2 font-medium">{t("design.offTargetColSide")}</th>
                                <th className="py-0.5 pr-2 font-medium">{t("design.offTargetColSite")}</th>
                                <th className="py-0.5 pr-2 font-medium">{t("design.offTargetColRange")}</th>
                                <th className="py-0.5 font-medium">{t("design.offTargetColMismatch")}</th>
                              </tr>
                            </thead>
                            <tbody className="font-mono">
                              {offTargetHits.slice(0, 8).map((hit, hitIndex) => (
                                <tr key={hitIndex} className="border-t border-border/60">
                                  <td className="py-0.5 pr-2">{hit.side}</td>
                                  <td className="py-0.5 pr-2">{String(hit.seqid || "\u2014")}</td>
                                  <td className="py-0.5 pr-2">{formatNumber(hit.start + 1)}\u2013{formatNumber(hit.end)}</td>
                                  <td className="py-0.5">{Number(hit.mismatches || 0) + Number(hit.gaps || 0)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                          {offTargetHits.length > 8 && (
                            <div className="mt-1 text-[10px] text-muted-foreground">{t("design.moreOffTargetHits", { count: offTargetHits.length - 8 })}</div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
            {pairs.length > 50 && (
              <div className="px-3 text-[10px] text-muted-foreground">{t("design.moreCandidates", { count: pairs.length - 50 })}</div>
            )}
          </div>
        )}

            {/* Nearby genes & transcripts */}
            <div className="rounded-lg border" data-context-section>
              <button
                type="button"
                className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-muted/30"
                onClick={() => setNearbyGenesOpen((v) => !v)}
                aria-expanded={nearbyGenesOpen}
                aria-controls="nearby-genes-section"
                aria-label={t("design.nearbyGenes")}
              >
                <span className="font-medium">{t("design.nearbyGenes")}</span>
                <span className="text-[10px] text-muted-foreground">
                  {featuresLoading
                    ? t("design.contextLoading")
                    : featuresError
                      ? t("design.contextAnnotationError")
                      : String(geneFeatures.length + allTranscripts.length)}
                </span>
              </button>
              {nearbyGenesOpen && (
                <div id="nearby-genes-section" className="border-t px-3 py-2 space-y-1 max-h-60 overflow-y-auto text-xs">
                  {featuresLoading && geneFeatures.length === 0 && allTranscripts.length === 0 && <div className="text-muted-foreground">{t("design.contextAnnotationLoading")}</div>}
                  {featuresError && !featuresLoading && <div className="text-destructive">{t("design.contextAnnotationError")}</div>}
                  {!featuresLoading && !featuresError && geneFeatures.length === 0 && allTranscripts.length === 0 && <div className="text-muted-foreground">{t("design.contextAnnotationMissing")}</div>}
                  {geneFeatures.slice(0, geneListLimit).map((feature) => (
                    <button
                      key={"gene-list-" + feature.key}
                      type="button"
                      className="flex w-full items-center justify-between rounded px-2 py-1 text-left hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-primary"
                      onClick={(event) => openFeatureDetails(event, makeFeatureHoverInfo(feature, t("design.contextGene"), { includeFunctionStatus: true, includeAncestry: true }))}
                    >
                      <span className="truncate">{featureLabel(feature, t("design.contextNoFeatureNames"))}</span>
                      <span className="text-[10px] text-muted-foreground font-mono">{formatRange(feature.start, feature.end)}</span>
                    </button>
                  ))}
                  {geneFeatures.length > 0 && (
                    <div className="flex items-center justify-between gap-2 px-2 pt-1 text-[10px] text-muted-foreground">
                      <span>{t("design.geneListCounts", { shown: Math.min(geneListLimit, geneFeatures.length), total: geneFeatures.length })}</span>
                      {geneFeatures.length > geneListLimit && (
                        <button
                          type="button"
                          className="rounded border px-2 py-0.5 hover:bg-muted/40"
                          onClick={() => setGeneListLimit((limit) => limit + TRANSCRIPT_LIST_PAGE)}
                        >
                          {t("design.loadMoreGenes")}
                        </button>
                      )}
                    </div>
                  )}
                  {/* B3/T12: every transcript record in the window, paginated —
                      not the first-per-gene subset drawn on the main map. */}
                  {allTranscripts.slice(0, transcriptListLimit).map((feature) => (
                    <button
                      key={"transcript-list-" + feature.key}
                      type="button"
                      className="flex w-full items-center justify-between rounded px-2 py-1 text-left hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-primary"
                      onClick={(event) => openFeatureDetails(event, makeFeatureHoverInfo(feature, t("design.contextMrna"), { includeFunctionStatus: true, includeAncestry: true }))}
                    >
                      <span className="truncate">{featureLabel(feature, t("design.contextNoFeatureNames"))}</span>
                      <span className="text-[10px] text-muted-foreground font-mono">{formatRange(feature.start, feature.end)}</span>
                    </button>
                  ))}
                  {allTranscripts.length > 0 && (
                    <div className="flex items-center justify-between gap-2 px-2 pt-1 text-[10px] text-muted-foreground">
                      <span>{t("design.transcriptListCounts", { shown: Math.min(transcriptListLimit, allTranscripts.length), total: allTranscripts.length })}</span>
                      {allTranscripts.length > transcriptListLimit && (
                        <button
                          type="button"
                          className="rounded border px-2 py-0.5 hover:bg-muted/40"
                          onClick={() => setTranscriptListLimit((limit) => limit + TRANSCRIPT_LIST_PAGE)}
                        >
                          {t("design.loadMoreTranscripts")}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Repeats */}
            <div className="rounded-lg border" data-context-section>
              <button
                type="button"
                className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-muted/30"
                onClick={() => setRepeatDetailsOpen((v) => !v)}
                aria-expanded={repeatDetailsOpen}
                aria-controls="repeat-details-section"
              >
                <span className="font-medium">
                  {hasRepeatTrack ? t("design.repeatSection", { count: normalizedRepeatFeatures.length }) : t("design.repeatRisk")}
                </span>
                <span className="text-[10px] text-muted-foreground">
                  {repeatLoading
                    ? t("design.contextLoading")
                    : repeatError
                      ? t("design.contextRepeatError")
                      : !repeatDataArrived
                        ? t("design.contextRepeatNotLoaded")
                        : repeatFeaturesTruncated
                          ? t("design.contextRepeatTruncated")
                          : ""}
                </span>
              </button>
              {repeatDetailsOpen && (
                <div id="repeat-details-section" className="border-t px-3 py-2 space-y-1 max-h-60 overflow-y-auto text-xs">
                  {repeatLoading && !hasRepeatTrack && <div className="text-muted-foreground">{t("design.contextRepeatLoading")}</div>}
                  {repeatError && !repeatLoading && <div className="text-destructive">{t("design.contextRepeatError")}</div>}
                  {!hasRepeatTrack && !repeatLoading && !repeatError && (
                    // H-A.8: "nothing fetched yet" must never read as
                    // "no repeat risk". Only a completed empty window may.
                    repeatDataArrived
                      ? <div className="text-muted-foreground">{t("design.noRepeatLoaded")}</div>
                      : <div className="text-muted-foreground">{t("design.contextRepeatNotLoaded")}</div>
                  )}
                  {normalizedRepeatFeatures.map((feature) => (
                    <button
                      key={"repeat-list-" + feature.key}
                      type="button"
                      className="flex w-full items-center justify-between rounded px-2 py-1 text-left hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-primary"
                      onClick={(event) => {
                        const fullLabel = String(feature.attributes?.Name || feature.attributes?.name || feature.name || featureLabel(feature, t("design.contextLegendRepeat")))
                        openFeatureDetails(event, makeFeatureHoverInfo({ ...feature, label: fullLabel }, t("design.contextLegendRepeat"), { includeFunctionStatus: false, includeAncestry: false }))
                      }}
                    >
                      <span className="truncate">{featureLabel(feature, t("design.contextLegendRepeat"))}</span>
                      <span className="text-[10px] text-muted-foreground font-mono">{formatRange(feature.start, feature.end)}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
        <HoverTooltip
          info={pinnedInfo ? { ...pinnedInfo, pinned: true } : hoverInfo}
          onClose={() => closePinnedInfo(true)}
          closeLabel={t("design.contextCloseDetails")}
        />
      </CardContent>
    </Card>
  )
})
