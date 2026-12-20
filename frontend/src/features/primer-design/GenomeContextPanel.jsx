import { memo, useEffect, useMemo, useRef, useState } from "react"
import { Dna, Download, Info, MapPin, X, ZoomIn, ZoomOut } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { useT } from "@/shared/lib/i18n"
import { usePagingFocus } from "@/shared/lib/paging-focus"
import { buildPrimerViewModel } from "@/features/primer-design/primerViewModel"
import { packRows, segmentExonContent } from "@/features/primer-design/geneStructure"
import { buildStructureAnchors } from "./structureAnchors"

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
  const trackLower = String(feature.annotation_track || "").toLowerCase()
  if (trackLower === "repeat" || /repeat|transposable_element|retrotranspos|dna_transpos|mite|helitron|mobile_genetic_element/.test(type)) return "repeat"
  if (trackLower === "cdna" || /cdna|est_match/.test(type)) return "cdna"
  if (trackLower === "vcf" || /\bsnp\b|\bindel\b|variant/.test(type)) return "variant"
  if (/five_prime_utr|5.?utr|fiveprimeutr|untranslated_5/.test(type)) return "five_prime_utr"
  if (/three_prime_utr|3.?utr|threeprimeutr|untranslated_3/.test(type)) return "three_prime_utr"
  if (/\bcds\b/.test(type)) return "cds"
  if (/exon/.test(type)) return "exon"
  // GFF3/GTF protein features (polypeptide, protein, mature/signal peptide) get
  // their own kind so the context map labels them instead of the generic bucket.
  if (/polypeptide|protein|peptide/.test(type)) return "protein"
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
  translation: "design.contextAnnotationAttributeTranslation",
  phase: "design.contextAnnotationAttributePhase",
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

// P2-e: a selection identity that stays valid when the window annotation
// paging swaps the record set. `mapContextFeatures` falls back to a positional
// id when a response omits `feature_id`, and a positional id is page-local —
// those records are keyed by their own span instead, which is stable for the
// same annotation on every page.
const POSITIONAL_FEATURE_ID = /^context-feature-\d+$/

function annotationSelectionId(feature) {
  const attributes = annotationAttributes(feature)
  const explicit = [feature?.feature_id, feature?.id, attributes.ID, attributes.id, attributes.gene_id, attributes.transcript_id, attributes.Name, attributes.name]
    .flatMap(annotationIdentifierValues)
    .find((value) => value && !POSITIONAL_FEATURE_ID.test(value))
  if (explicit) return explicit
  return "span:" + featureType(feature) + ":" + String(feature?.seqid ?? "") + ":" + number(feature?.start) + "-" + number(feature?.end)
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
  if (kind === "protein") return t("design.contextProtein")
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
  "--bg": "#f4f7f9",
  "--surface": "#ffffff",
  "--surface-2": "#edf2f5",
  "--border": "#d8e0e8",
  "--text": "#15202b",
  "--text-muted": "#4b5c6e",
  "--accent": "#0f766e",
  "--accent-soft": "#e6f5f2",
  "--success": "#047857",
  "--warn": "#a16207",
  "--danger": "#b91c1c",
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
  clone.setAttributeNS("http://www.w3.org/2000/xmlns/", "xmlns", "http://www.w3.org/2000/svg")
  clone.setAttributeNS("http://www.w3.org/2000/xmlns/", "xmlns:xlink", "http://www.w3.org/1999/xlink")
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
      <div className={"mt-1 break-words font-mono text-sm font-semibold tabular-nums [overflow-wrap:anywhere] " + tone}>{value}</div>
    </div>
  )
}



export const GENOME_CONTEXT_WINDOW_SIZES = [10_000, 20_000, 50_000]
// P2-g: records per page for the window annotation paging. 500 is the service
// ceiling (`page_size` is validated with le=500), so the choices stay at or
// below it instead of promising a size the API would reject.
export const GENOME_CONTEXT_PAGE_SIZES = [100, 250, 500]

const ZOOM_LEVELS = [1, 1.25, 1.5, 2, 2.5, 3]
// Dense repeat tracks keep the first 50 annotations keyboard-focusable; the
// remainder stay pointer-inspectable so tab order stays bounded.
const MAX_FOCUSABLE_REPEAT_FEATURES = 50
export default memo(function GenomeContextPanel({
  context,
  // The identity of what this window is a view of: the reference genome plus the
  // revision of the annotation store under it. Coordinates cannot carry that —
  // a second genome, and a re-published annotation of the same genome, both
  // serve the same coordinates with different rows — and the panel's own
  // hover/pinned detail is a text snapshot of the row it was opened on. Leaving
  // this null keeps the panel usable for a caller that owns no scope, and keeps
  // its previous coordinate-only behaviour.
  scopeKey = null,
  features = [],
  repeatFeatures = [],
  featuresTruncated = false,
  featuresPage = 1,
  // P2-f: the page the owner is *asking for*, which is what the controls must
  // advance from. The response's own `page` is unknown while it is in flight,
  // so a second click computed from it would re-request the same page.
  featuresRequestedPage = null,
  featuresPageSize = GENOME_CONTEXT_PAGE_SIZES[GENOME_CONTEXT_PAGE_SIZES.length - 1],
  onFeaturesPageSizeChange = null,
  // P2-i: the type filter reuses the existing `type` parameter; its option
  // list and counts come from the catalog (whole selection, never the window).
  featureTypes = null,
  featureTypesLoading = false,
  selectedFeatureType = null,
  onSelectFeatureType = null,
  featuresTotalPages = 0,
  featuresTotal = 0,
  featuresLoadedCount = 0,
  featuresAncestorCount = 0,
  featuresUnresolvedParentIds = [],
  onFeaturesPageChange = null,
  // P2-e: the selected gene model is owned by the control layer and survives a
  // page flip, exactly like selectedPairId. The panel never keeps its own copy.
  selectedAnnotationId = null,
  onSelectAnnotationId = null,
  repeatFeaturesTruncated = false,
  // P2-f: the repeat/TE track pages on the same server contract as the
  // reference annotations. The TE track has no ancestor closure, so the drawn
  // count is exactly items.length for this page.
  repeatFeaturesPage = 1,
  repeatFeaturesRequestedPage = null,
  repeatFeaturesTotalPages = 0,
  repeatFeaturesTotal = 0,
  repeatFeaturesLoadedCount = 0,
  onRepeatFeaturesPageChange = null,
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
}) {
  const t = useT()
  const svgRef = useRef(null)
  const plotRef = useRef(null)
  const [zoom, setZoom] = useState(1)
  const [exportError, setExportError] = useState(false)
  const [hoverInfo, setHoverInfo] = useState(null)
  const [pinnedInfo, setPinnedInfo] = useState(null)
  const pinnedFallbackRef = useRef(null)
  // 2026-09-24 design: the TE / repeat track is visible by default; annotation
  // categories are drawn on the shared map axis instead of in card columns.
  const [showRepeatTrack, setShowRepeatTrack] = useState(true)
  // Collapsed by default: the sentence behind it is for whoever has to rebuild
  // the annotation store, and it is 136 characters in another language.
  const [catalogNoteOpen, setCatalogNoteOpen] = useState(false)
  // P2-f: the paging controls must stay reachable while a page request is in
  // flight. A page response replaces `features`/`repeatFeatures` wholesale, so
  // mounting the controls off the live `total_pages` makes them disappear on
  // every click and forces one full round trip per page — the last page then
  // cannot be reached from a slow response. Only the controls read this
  // remembered count; every number the user reads still comes from a live
  // response, and no page's records are kept on screen while another loads.
  const lastFeaturePagesRef = useRef(0)
  const lastRepeatPagesRef = useRef(0)
  useEffect(() => { if (featuresTotalPages > 0) lastFeaturePagesRef.current = featuresTotalPages }, [featuresTotalPages])
  useEffect(() => { if (repeatFeaturesTotalPages > 0) lastRepeatPagesRef.current = repeatFeaturesTotalPages }, [repeatFeaturesTotalPages])
  const featurePageCount = Math.max(featuresTotalPages, lastFeaturePagesRef.current)
  const repeatPageCount = Math.max(repeatFeaturesTotalPages, lastRepeatPagesRef.current)
  const featureControlPage = Math.max(1, number(featuresRequestedPage, number(featuresPage, 1)))
  const repeatControlPage = Math.max(1, number(repeatFeaturesRequestedPage, number(repeatFeaturesPage, 1)))
  // A paging button that turns disabled cannot hold the focus, so the browser
  // would drop it to <body> and the keyboard user would lose the toolbar.
  // The sibling button takes the focus over instead.
  const featurePaging = usePagingFocus(featureControlPage)
  const repeatPaging = usePagingFocus(repeatControlPage)
  // 2026-09-10 design: gene structure is always drawn — no track switch for
  // genes; repeated tracks were merged into one structure row per gene.
  const pinnedSourceRef = useRef(null)
  const hasCoordinate = Boolean(context?.sequence && context?.seqid && context?.position)
  // The annotation columns are always expanded, so the TE / repeat column
  // always needs its detailed data. Demand follows the panel having a
  // coordinate instead of any track/detail toggle.
  useEffect(() => {
    if (hasCoordinate) onRepeatDemandChange?.(true)
  }, [onRepeatDemandChange, hasCoordinate])
  // A hover or pinned detail is a snapshot of one feature, not of a position.
  // It is released when the window moves and when the scope it belongs to moves:
  // at the same coordinates, a different genome or a different annotation
  // revision is a different set of features, so keeping the old text would
  // describe rows that are no longer on the map.
  useEffect(() => {
    setHoverInfo(null)
    setPinnedInfo(null)
  }, [context?.seqid, context?.start, context?.position, scopeKey])
  const sequence = String(context?.sequence || "")
  const length = sequence.length
  const target = number(context?.target_start, Math.floor(length / 2))
  const contextStart = number(context?.start)
  const templateOffset = coordinateMode ? number(coordinateOffset) - contextStart : null
  const canMapPairs = templateOffset !== null && Number.isFinite(templateOffset)
  const { normalizedFeatures, mrnaFeatures, geneFeatures, annotationGraph, geneStructures, structureRowCount, customAnnotationTracks } = useMemo(() => {
    const normalizedFeatures = features
      .map((feature, index) => {
        const start = Math.max(0, number(feature.start))
        const end = Math.max(start + 1, number(feature.end, start + 1))
        const stableFeatureId = feature.feature_id || feature.id || feature.attributes?.ID || "context-feature"
        return { ...feature, start, end, kind: featureKind(feature), selection_id: annotationSelectionId(feature), key: stableFeatureId + ":" + start + "-" + end + ":" + index, _order: index }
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
    }))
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
    const structureAnchors = buildStructureAnchors(geneFeatures, mrnaFeatures, transcriptModels, {
      transcriptId, transcriptGene,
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
    // Future annotation types occupy their own always-expanded column keyed by
    // their declared track (falling back to the inferred feature kind).
    const customAnnotationGroups = new Map()
    normalizedFeatures.forEach((feature) => {
      if (feature.kind === "gene" || feature.kind === "transcript" || feature.kind === "repeat") return
      const track = String(feature.annotation_track || feature.kind || "feature")
      if (!customAnnotationGroups.has(track)) customAnnotationGroups.set(track, [])
      customAnnotationGroups.get(track).push(feature)
    })
    const customAnnotationTracks = Array.from(customAnnotationGroups.entries()).map(([track, trackFeatures]) => ({
      track,
      features: trackFeatures,
      key: "annotation-track-" + track,
    }))
    return { normalizedFeatures, mrnaFeatures, geneFeatures, annotationGraph, geneStructures, structureRowCount, customAnnotationTracks }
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
  // P2-e: an explicitly selected model is resolved against the records this
  // page actually carries. When the page does not carry it the selection
  // resolves to null and is announced separately — another gene must never
  // stand in for the one the user picked.
  const selectedAnnotationFeature = useMemo(() => {
    const wanted = String(selectedAnnotationId ?? "")
    if (!wanted) return null
    return normalizedFeatures.find((feature) => feature.selection_id === wanted) || null
  }, [normalizedFeatures, selectedAnnotationId])
  const focusAnnotation = useMemo(() => {
    if (String(selectedAnnotationId ?? "")) return selectedAnnotationFeature
    const annotations = geneFeatures.length ? geneFeatures : mrnaFeatures
    return annotations.find((feature) => {
      const { start, end } = fullFeatureBounds(feature)
      return start <= target && end > target
    }) || annotations[0] || null
  }, [selectedAnnotationId, selectedAnnotationFeature, geneFeatures, mrnaFeatures, target])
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

  // Every candidate is drawn on the map: one row per mappable pair, with the
  // selected candidate emphasised. The text list below the map is gone, so the
  // map itself is the candidate overview.
  const mappedCandidates = useMemo(() => {
    if (!canMapPairs) return []
    return pairs.map((pair) => {
      const vm = buildPrimerViewModel(pair, { templateLength: length, templateOffset })
      if (!vm || vm.status === "missing_both") return null
      const productEnd = vm.ampliconInterval?.end
        ?? vm.leftInterval?.end ?? vm.rightInterval?.end ?? vm.probeInterval?.end ?? null
      const leftStart = vm.leftInterval?.start ?? null
      if (productEnd == null || !Number.isFinite(productEnd) || productEnd <= 0
        || (leftStart != null && leftStart >= length)) return null
      return {
        pair,
        leftStart,
        leftEnd: vm.leftInterval?.end ?? null,
        rightStart: vm.rightInterval?.start ?? null,
        rightEnd: vm.rightInterval?.end ?? null,
        probeStart: vm.probeInterval?.start ?? null,
        probeEnd: vm.probeInterval?.end ?? null,
        productEnd,
        hasLeft: vm.hasLeft, hasRight: vm.hasRight, hasProbe: vm.hasProbe,
        vm,
      }
    }).filter(Boolean)
  }, [canMapPairs, pairs, templateOffset, length])

  const selectedMappedPair = useMemo(
    () => mappedCandidates.find((entry) => entry.pair.pair_id === selectedPairId) || null,
    [mappedCandidates, selectedPairId],
  )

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
  const selectedAnnotationKey = String(selectedAnnotationId ?? "")
  const hasAnnotationSelection = selectedAnnotationKey !== ""
  // P2-e: an off-page selection is only a paging problem when the window really
  // has more than one page; a single-page window cannot page the record away.
  const annotationSelectionOffPage = hasAnnotationSelection && !selectedAnnotationFeature && featuresTotalPages > 1
  const showAnnotationSelectionControls = hasAnnotationSelection && featuresTotalPages > 1
  const referencePagingRowVisible = featuresTotalPages > 0 || featurePageCount > 0 || featuresUnresolvedParentIds.length > 0
  // P2-i: only the catalog's own types are offered. If it cannot answer, the
  // filter still works as "全部" and says why — it never invents a list.
  const catalogAvailable = featureTypes?.available !== false
  const catalogTypeRows = catalogAvailable && Array.isArray(featureTypes?.types) ? featureTypes.types : []
  const activeFeatureType = String(selectedFeatureType ?? "")
  // P2-g: the record count per page governs the whole window, so the control
  // has to stay reachable even when only the TE track is paged — a window can
  // carry TE records and no reference annotation at all (found in a real
  // browser on exactly such a contig).
  const renderPageSizeControl = (marginClass) => {
    if (typeof onFeaturesPageSizeChange !== "function") return null
    return (      <label className={marginClass + " inline-flex items-center gap-1 text-[10px] text-muted-foreground"}>
        <span className="whitespace-nowrap">{t("design.contextFeaturePageSize")}</span>
        <Select
          className="w-[6.5rem] shrink-0"
          triggerClassName="h-8 text-xs"
          value={String(featuresPageSize)}
          data-testid="feature-page-size"
          aria-label={t("design.contextFeaturePageSize")}
          onChange={(event) => {
            const nextSize = Number(event.target.value)
            if (GENOME_CONTEXT_PAGE_SIZES.includes(nextSize)) onFeaturesPageSizeChange(nextSize)
          }}
        >
          {GENOME_CONTEXT_PAGE_SIZES.map((size) => (
            <option key={size} value={size}>{t("design.contextFeaturePageSizeOption", { size: formatNumber(size) })}</option>
          ))}
        </Select>
      </label>
    )
  }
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
  const customTrackRowHeight = 22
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
  // 2026-09-24 design: every custom annotation category gets its own SVG
  // track row between the gene structure and the design ranges, so its span
  // stays aligned to the same genomic axis as the rest of the map.
  const hasCustomTracks = customAnnotationTracks.length > 0
  const customTrackTop = hasCustomTracks ? nextTrackY + 6 : null
  if (hasCustomTracks) nextTrackY = customTrackTop + customAnnotationTracks.length * customTrackRowHeight + 4
  const hasDesignRegions = normalizedRegions.length > 0
  const regionY = hasDesignRegions ? nextTrackY + 10 : null
  if (hasDesignRegions) nextTrackY = regionY + 28
  const hasSelectedPair = Boolean(selectedMappedPair)
  const hasMappedCandidates = mappedCandidates.length > 0
  const primerHeadingY = hasMappedCandidates ? nextTrackY + 10 : null
  const primerTop = nextTrackY + (hasMappedCandidates ? 34 : 16)
  const rowHeight = 38
  const primerRows = mappedCandidates.length
  // A run with no mapped pair still needs the heading slot, but reserving a
  // full row plus a 42px tail for it left the bottom third of the map empty
  // before the first design — measured 269px of map for 4 drawn rows.
  const height = hasMappedCandidates
    ? Math.max(184, primerTop + primerRows * rowHeight + 42)
    : primerTop + 20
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

  // P2-e: the gene anchor keeps its pin-on-click detail behaviour and, on top
  // of it, adopts (or releases) the model selection. One click, two effects —
  // the model is selected and its detail opens, exactly like a table row.
  function selectableProps(info, selectionId) {
    const base = interactiveProps(info)
    if (!selectionId || typeof onSelectAnnotationId !== "function") return base
    const toggleSelection = () => {
      onSelectAnnotationId(selectedAnnotationKey === selectionId ? null : selectionId)
    }
    return {
      ...base,
      onClick: (event) => {
        toggleSelection()
        base.onClick(event)
      },
      onKeyDown: (event) => {
        if (event.key === "Enter" || event.key === " ") toggleSelection()
        base.onKeyDown(event)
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
              {/* The rule for reading this map is two sentences long and was
                  set as a paragraph under the title, where it pushed the map
                  itself below the fold on a short window. Hover carries it. */}
              <span
                data-testid="context-hint"
                className="inline-flex cursor-help items-center rounded-full p-0.5 text-muted-foreground/70 hover:bg-muted hover:text-muted-foreground"
                title={t("design.contextHint", { size: formatNumber(length) })}
              >
                <Info className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="sr-only">{t("design.contextHint", { size: formatNumber(length) })}</span>
              </span>
            </CardTitle>
          </div>
          <div className="flex min-w-0 max-w-full flex-wrap items-center justify-end gap-1.5">
            {typeof onContextWindowSizeChange === "function" && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className="whitespace-nowrap">{t("design.contextWindowSelect")}</span>
                <Select
                  className="w-[6.5rem] shrink-0"
                  triggerClassName="h-8 text-xs"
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
            {featuresTruncated && (
              <span data-testid="context-export-partial" className="max-w-[11rem] truncate text-[10px] text-warning" title={t("design.contextExportCurrentView")}>
                {t("design.contextExportCurrentView")}
              </span>
            )}
            {exportError && <span role="status" className="text-[10px] text-destructive">{t("design.contextExportFailed")}</span>}
            <Button variant="outline" size="sm" className="h-8 w-8 p-0" onClick={exportSvg} aria-label={t("design.contextExportSvg")} title={t("design.contextExportSvg")}>
              <Download className="h-3.5 w-3.5" />
            </Button>
            <Badge variant="outline" className="max-w-[12rem] truncate font-mono text-[10px]">{genomeName || context.seqid}</Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3 p-4" onClick={() => closePinnedInfo()}>
        <div className="grid gap-2 [grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr))]">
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
          {featuresError && !featuresLoading && <span role="status" className="inline-flex items-center rounded-md bg-destructive/10 px-2 py-1 text-destructive">{t("design.contextAnnotationError")}</span>}
          {repeatError && !repeatLoading && <span role="status" className="inline-flex items-center rounded-md bg-destructive/10 px-2 py-1 text-destructive">{t("design.contextRepeatError")}</span>}
          {/* H-A.8: "nothing fetched yet" must never read as "no repeat risk".
              Only a completed empty window may. */}
          {!repeatLoading && !repeatError && normalizedRepeatFeatures.length === 0 && (
            <span role="status" className="inline-flex items-center rounded-md bg-muted px-2 py-1 text-muted-foreground">
              {repeatDataArrived ? t("design.noRepeatLoaded") : t("design.contextRepeatNotLoaded")}
            </span>
          )}
          <span className="ml-auto inline-flex basis-full cursor-help items-center justify-end text-muted-foreground/70 hover:text-muted-foreground lg:basis-auto" title={t("design.contextHoverHint")}><Info className="h-3.5 w-3.5" aria-hidden="true" /><span className="sr-only">{t("design.contextHoverHint")}</span></span>
        </div>
        {/* P2-d: page identity comes from the server response (total/total_pages/
            ancestors_included), never from items.length, because the ancestor
            closure can make a page hold more records than its own page_size. */}
        {(featuresTotalPages > 0 || featurePageCount > 0 || featuresUnresolvedParentIds.length > 0) && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border/80 bg-background/75 px-2 py-1.5 text-[10px] text-muted-foreground">
            {featuresTotalPages > 0 && (
              <span className="basis-full leading-relaxed" data-testid="feature-page-summary">
                {t("design.contextFeaturePageSummary", {
                  page: formatNumber(featuresPage),
                  pages: formatNumber(featuresTotalPages),
                  loaded: formatNumber(featuresLoadedCount),
                  ancestors: formatNumber(featuresAncestorCount),
                  total: formatNumber(featuresTotal),
                })}
              </span>
            )}
            {featuresUnresolvedParentIds.length > 0 && (
              <span role="status" className="text-warning" data-testid="feature-page-unresolved">
                {t("design.contextFeatureParentsUnresolved", { parents: featuresUnresolvedParentIds.join(", ") })}
              </span>
            )}
            {/* P2-e: a selection this page does not carry is announced by id.
                No span, name or coordinate is invented for it here — the
                window data for that annotation is simply not on this page. */}
            {showAnnotationSelectionControls && (
              <span className="inline-flex items-center gap-1.5" data-testid="annotation-selection-status">
                {annotationSelectionOffPage && (
                  <span role="status" className="text-warning" data-testid="annotation-selection-offpage">
                    {t("design.contextAnnotationSelectionOffPage", {
                      id: selectedAnnotationKey,
                      page: formatNumber(featuresPage),
                      pages: formatNumber(featuresTotalPages),
                    })}
                  </span>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-1.5 text-[10px]"
                  data-testid="annotation-selection-clear"
                  aria-label={t("design.contextAnnotationSelectionClear")}
                  title={t("design.contextAnnotationSelectionClear")}
                  onClick={() => onSelectAnnotationId?.(null)}
                >
                  {t("design.contextAnnotationSelectionClear")}
                </Button>
              </span>
            )}
            {/* P2-g: page size belongs to the window, so it applies to both the
                reference annotations and the TE overlay. The owner resets the
                page when it changes — page 3 of 500 and page 3 of 100 are
                different records, and carrying the number over would silently
                jump the user somewhere else. */}
            {renderPageSizeControl("ml-auto")}
            {/* P2-i: type filter. `repeat` stays a track and is never listed as
                a type; the counts come from the catalog, which reports the whole
                selection rather than the current window. */}
            {typeof onSelectFeatureType === "function" && catalogAvailable && (
              <label className="inline-flex items-center gap-1 text-[10px] text-muted-foreground">
                <span className="whitespace-nowrap">{t("design.contextFeatureType")}</span>
                <Select
                  className="w-[9.5rem] shrink-0"
                  triggerClassName="h-8 text-xs"
                  value={activeFeatureType}
                  aria-label={t("design.contextFeatureType")}
                  disabled={featureTypesLoading && !featureTypes}
                  onChange={(event) => {
                    const nextType = String(event.target.value || "")
                    onSelectFeatureType(nextType || null)
                  }}
                >
                  <option value="">{t("design.contextFeatureTypeAll")}</option>
                  {catalogTypeRows.map((row) => (
                    <option key={row.type} value={row.type}>{String(row.type) + " (" + formatNumber(row.count) + ")"}</option>
                  ))}
                </Select>
              </label>
            )}
            {/* An unavailable catalog gets a chip, not a paragraph. The note is
                an operator-facing sentence, often in another language; set
                inline it took 711px of a bar whose working controls need the
                room, and the filter it describes is not offered at all.

                A `title` alone is not enough: it is invisible to touch and
                unreachable by keyboard, and the note is the one thing whoever
                has to rebuild the annotation store actually needs. So the chip
                is a real button that expands the sentence on demand. */}
            {!catalogAvailable && (
              <>
                <button
                  type="button"
                  aria-expanded={catalogNoteOpen}
                  aria-label={t("design.contextFeatureTypeUnavailable", { note: String(featureTypes?.note || "").trim() })}
                  className="inline-flex items-center gap-1 rounded-md bg-warning/10 px-1.5 py-0.5 text-[10px] text-warning hover:bg-warning/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  data-testid="feature-type-unavailable"
                  title={t("design.contextFeatureTypeUnavailable", { note: String(featureTypes?.note || "").trim() })}
                  onClick={() => setCatalogNoteOpen((open) => !open)}
                >
                  <Info className="h-3 w-3 shrink-0" aria-hidden="true" />
                  {t("design.contextFeatureTypeUnavailableShort")}
                </button>
                {catalogNoteOpen && (
                  <span role="status" className="basis-full text-[10px] text-warning">
                    {t("design.contextFeatureTypeUnavailable", { note: String(featureTypes?.note || "").trim() })}
                  </span>
                )}
              </>
            )}
            {activeFeatureType && (
              <span className="inline-flex items-center gap-1 text-[10px] text-primary" data-testid="feature-type-filter-chip">
                {t("design.contextFeatureTypeFiltered", { type: activeFeatureType })}
              </span>
            )}
            {typeof onFeaturesPageChange === "function" && featurePageCount > 1 && (
              <span className="inline-flex items-center gap-1">
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-[10px]"
                  ref={featurePaging.prevRef}
                  onClick={() => {
                    featurePaging.press("prev")
                    onFeaturesPageChange(featureControlPage - 1)
                  }}
                  disabled={featureControlPage <= 1}
                  aria-label={t("design.contextFeaturePagePrev")}
                >
                  {t("design.contextFeaturePagePrev")}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-[10px]"
                  ref={featurePaging.nextRef}
                  onClick={() => {
                    featurePaging.press("next")
                    onFeaturesPageChange(featureControlPage + 1)
                  }}
                  disabled={featureControlPage >= featurePageCount}
                  aria-label={t("design.contextFeaturePageNext")}
                >
                  {t("design.contextFeaturePageNext")}
                </Button>
              </span>
            )}
            {featuresTruncated && <span className="sr-only">{t("design.contextExportCurrentView")}</span>}
          </div>
        )}
        {/* P2-f: the TE / repeat track pages on the same service contract. It
            carries no ancestor closure, so this page's drawn count is exactly
            items.length — no derivation, and no claim about the other pages. */}
        {(repeatFeaturesTotalPages > 0 || repeatPageCount > 0) && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border/80 bg-background/75 px-2 py-1.5 text-[10px] text-muted-foreground">
            {repeatFeaturesTotalPages > 0 && (
              <span data-testid="repeat-page-summary">
                {t("design.contextRepeatPageSummary", {
                  page: formatNumber(repeatFeaturesPage),
                  pages: formatNumber(repeatFeaturesTotalPages),
                  loaded: formatNumber(repeatFeaturesLoadedCount),
                  total: formatNumber(repeatFeaturesTotal),
                })}
              </span>
            )}
            {!referencePagingRowVisible && renderPageSizeControl("ml-auto")}
            {typeof onRepeatFeaturesPageChange === "function" && repeatPageCount > 1 && (
              <span className={(referencePagingRowVisible ? "ml-auto " : "") + "inline-flex items-center gap-1"}>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-[10px]"
                  data-testid="repeat-page-prev"
                  ref={repeatPaging.prevRef}
                  onClick={() => {
                    repeatPaging.press("prev")
                    onRepeatFeaturesPageChange(repeatControlPage - 1)
                  }}
                  disabled={repeatControlPage <= 1}
                  aria-label={t("design.contextRepeatPagePrev")}
                >
                  {t("design.contextRepeatPagePrev")}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-[10px]"
                  data-testid="repeat-page-next"
                  ref={repeatPaging.nextRef}
                  onClick={() => {
                    repeatPaging.press("next")
                    onRepeatFeaturesPageChange(repeatControlPage + 1)
                  }}
                  disabled={repeatControlPage >= repeatPageCount}
                  aria-label={t("design.contextRepeatPageNext")}
                >
                  {t("design.contextRepeatPageNext")}
                </Button>
              </span>
            )}
          </div>
        )}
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
                  return <g key={feature.key} {...(keyboardAccessible ? interactiveProps(info) : pointerOnlyProps(info))} data-feature-id={feature.feature_id || feature.key} data-repeat-label={fullLabel} aria-label={keyboardAccessible ? t("design.contextRepeatFeatureLabel", { feature: fullLabel }) : undefined}>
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
                const selectionId = String(gs.selectionId || "")
                const isSelectedModel = Boolean(selectionId) && selectionId === selectedAnnotationKey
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
                  <g key={gs.key} aria-label={geneLabel + " structure"} data-annotation-selected={isSelectedModel ? "true" : undefined}>
                    {/* P2-e: the selected model keeps a visible band so the
                        highlight survives a page that still carries it, and is
                        absent — never silently re-pointed — on a page that
                        does not. */}
                    {isSelectedModel && <rect data-annotation-selected-band="true" x={left - 12} y={y - 4} width={plotWidth + 12} height={structureRowHeight - 8} rx="6" className="fill-primary/10" pointerEvents="none" />}
                    {/* gene range baseline + name */}
                    <g {...(geneInfo ? selectableProps(geneInfo, selectionId) : { "aria-hidden": "true" })} aria-label={geneLabel} aria-current={isSelectedModel ? "true" : undefined}>
                      <line x1={geneStartX} y1={baselineY} x2={geneEndX} y2={baselineY} className={isSelectedModel ? "stroke-primary/60" : "stroke-muted-foreground/40"} strokeWidth={isSelectedModel ? 4 : 3} strokeLinecap="round" />
                      <text x={geneStartX} y={y + 4} className={isSelectedModel ? "fill-primary" : "fill-foreground"} fontSize="9" fontWeight={isSelectedModel ? "700" : "600"}>{geneLabel}</text>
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
                          {drawnSegments.map((segment, index) => {
                            const ix1 = mapX(segment.from)
                            const ix2 = mapX(segment.to)
                            const mid = (ix1 + ix2) / 2
                            const dir = segment.strand === "-" ? -4 : 4
                            return (
                              <g key={"intron-" + index}>
                                <line x1={ix1} y1={baselineY} x2={ix2} y2={baselineY} className="stroke-muted-foreground/55" strokeWidth="1.5" />
                                {(ix2 - ix1) >= 16 && (segment.strand === "+" || segment.strand === "-") && (
                                  <polyline points={`${mid - dir},${baselineY - 3} ${mid + dir * 0.5},${baselineY} ${mid - dir},${baselineY + 3}`} fill="none" className="stroke-muted-foreground/75" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
                                )}
                              </g>
                            )
                          })}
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
                                {segments.utr3.map((segment, index) => {
                                  const ux = mapX(segment.start)
                                  const uw = Math.max(4, mapX(segment.end) - ux)
                                  const pts = arrowPoints(ux, y + 3, uw, 12, strand)
                                  return pts
                                    ? <polygon key={"u3-" + index} points={pts} className="fill-warning/70 stroke-warning/90" strokeWidth="0.8" data-feature-shape="utr-arrow" pointerEvents="none" />
                                    : <rect key={"u3-" + index} x={ux} y={y + 3} width={uw} height="12" className="fill-warning/60" data-feature-shape="utr-box" pointerEvents="none" />
                                })}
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
              {!featuresLoading && !featuresError && geneFeatures.length === 0 && mrnaFeatures.length === 0 && <text x="6" y={structureTop != null ? structureTop + 10 : 105} className="fill-muted-foreground" fontSize="10">{t("design.contextAnnotationMissing")}</text>}
              {/* 2026-09-24 design: custom annotation categories are drawn as
                  their own SVG tracks, aligned to the shared genomic axis. */}
              {customAnnotationTracks.map((track, trackIndex) => {
                const trackLabel = track.track || t("design.contextAnnotationCustom")
                const trackY = customTrackTop + trackIndex * customTrackRowHeight
                // Protein-family tracks get the warning tone so they are visually
                // distinct from other custom annotation categories.
                const trackClass = track.features.some((feature) => feature.kind === "protein")
                  ? "fill-warning/60 stroke-warning/80"
                  : "fill-accent/60 stroke-accent/80"
                return (
                  <g key={track.key} role="group" aria-label={trackLabel}>
                    <text x="6" y={trackY + 10} className="fill-foreground" fontSize="11" fontWeight="600">{trackLabel}</text>
                    {track.features.map((feature) => {
                      const featureInfo = makeFeatureHoverInfo(feature, trackLabel, { includeFunctionStatus: true, includeAncestry: true })
                      const featureStartX = mapX(feature.start)
                      const featureEndX = mapX(feature.end)
                      const featureName = featureLabel(feature, t("design.contextNoFeatureNames"))
                      return (
                        <g key={track.key + "-" + feature.key} {...interactiveProps(featureInfo)} onClick={(event) => openFeatureDetails(event, featureInfo)} data-feature-id={feature.feature_id || feature.key} aria-label={featureName + " " + formatRange(feature.start, feature.end)}>
                          <rect x={featureStartX} y={trackY + 1} width={Math.max(3, featureEndX - featureStartX)} height="12" rx="2" className={trackClass} strokeWidth="1" />
                          <title>{featureName + " " + formatRange(feature.start, feature.end)}</title>
                        </g>
                      )
                    })}
                  </g>
                )
              })}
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
              {hasSelectedPair && <rect x={left - 12} y={primerTop + mappedCandidates.findIndex((entry) => entry.pair.pair_id === selectedPairId) * rowHeight - 18} width={plotWidth + 12} height={Math.max(28, rowHeight + 18)} rx="8" className="fill-primary/5" pointerEvents="none" />}
              {mappedCandidates.map((mapped, rowIndex) => {
                const { pair, leftStart, leftEnd, rightStart, rightEnd, probeStart, probeEnd, productEnd, hasLeft, hasRight, hasProbe } = mapped
                const y = primerTop + rowIndex * rowHeight
                const rank = pair.rank ?? rowIndex + 1
                const isPair = hasLeft && hasRight
                const isCurrent = pair.pair_id === selectedPairId
                const payload = { title: t("design.contextHoverPrimer", { rank }) }
                const productSize = number(pair.product_size) > 0 ? number(pair.product_size) : Math.max(1, (hasLeft ? productEnd - leftStart : productEnd - (hasRight ? rightStart : probeStart)))
                const validation = pair.validation_score == null ? "—" : number(pair.validation_score).toFixed(1)
                const rangeStart = hasLeft ? leftStart : hasRight ? rightStart : probeStart
                const rangeEnd = hasLeft && hasRight ? productEnd : hasLeft ? leftEnd : hasRight ? rightEnd : probeEnd
                const primerInfo = {
                  id: "primer-" + String(pair.pair_id ?? rowIndex),
                  eyebrow: t("design.contextLegendAmplicon"),
                  title: payload.title,
                  rows: [
                    t("design.contextHoverRange", { range: formatHalfOpenRange(rangeStart, rangeEnd) }),
                    t("design.contextHoverGenomicRange", { range: formatGenomeRange(context.seqid, contextStart, rangeStart, rangeEnd) }),
                    ...(isPair ? [t("design.contextHoverProduct", { size: formatNumber(productSize) })] : []),
                    ...(hasLeft || hasRight ? [t("design.contextHoverBinding", {
                      left: hasLeft ? formatGenomeRange(context.seqid, contextStart, leftStart, leftEnd) : "—",
                      right: hasRight ? formatGenomeRange(context.seqid, contextStart, rightStart, rightEnd) : "—",
                    })] : []),
                    t("design.contextHoverValidation", { score: validation }),
                    t("design.contextHoverSequence", { left: pair.left_seq || "—", right: pair.right_seq || "—" }),
                  ],
                }
                const baseProps = interactiveProps(primerInfo)
                const rowProps = {
                  ...baseProps,
                  "aria-pressed": isCurrent,
                  "aria-label": payload.title,
                  className: baseProps.className + (isCurrent ? " cursor-pointer" : " cursor-pointer opacity-70 hover:opacity-100"),
                  "data-primer-row": String(pair.pair_id ?? rowIndex),
                  "data-selected": isCurrent ? "true" : undefined,
                  onClick: (event) => {
                    event.stopPropagation()
                    onSelectPairId?.(pair.pair_id)
                    baseProps.onClick?.(event)
                  },
                  onKeyDown: (event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault()
                      event.stopPropagation()
                      onSelectPairId?.(pair.pair_id)
                    }
                    baseProps.onKeyDown?.(event)
                  },
                }
                const strokeClass = isCurrent ? "stroke-primary" : "stroke-muted-foreground/60"
                const productClass = isCurrent ? "stroke-primary/20" : "stroke-muted-foreground/15"
                const dotClass = isCurrent ? "fill-primary" : "fill-muted-foreground/60"
                return <g key={pair.pair_id ?? rowIndex} {...rowProps}>
                  {/* Full-row hit area: the primer marks are thin lines, so the
                      row needs an explicit transparent target to be clickable. */}
                  <rect x={left - 12} y={y - rowHeight / 2} width={plotWidth + 12} height={rowHeight} fill="transparent" pointerEvents="all" />
                  {/* Product line for pair mode */}
                  {isPair && <line x1={mapX(leftStart)} y1={y} x2={mapX(productEnd)} y2={y} className={productClass} strokeWidth={isCurrent ? 5 : 3} strokeLinecap="round" />}
                  {/* Left primer */}
                  {hasLeft && <>
                    <line x1={mapX(leftStart)} y1={isPair ? y - 7 : y} x2={mapX(leftEnd)} y2={isPair ? y - 7 : y} className={strokeClass} strokeWidth={isCurrent ? 3.5 : 2.5} strokeLinecap="round" markerEnd="url(#context-primer-arrow)" />
                    <circle cx={mapX(leftStart)} cy={y} r={isCurrent ? 3 : 2} className={dotClass} />
                  </>}
                  {/* Right primer */}
                  {hasRight && <>
                    <line x1={mapX(rightStart)} y1={isPair ? y + 7 : y} x2={mapX(rightEnd)} y2={isPair ? y + 7 : y} className={strokeClass} strokeWidth={isCurrent ? 3.5 : 2.5} strokeLinecap="round" markerStart="url(#context-primer-arrow-reverse)" />
                    <circle cx={mapX(productEnd)} cy={y} r={isCurrent ? 3 : 2} className={dotClass} />
                  </>}
                  {/* Probe */}
                  {hasProbe && !hasLeft && !hasRight && <>
                    <line x1={mapX(probeStart)} y1={y} x2={mapX(probeEnd)} y2={y} className={strokeClass} strokeWidth={isCurrent ? 3.5 : 2.5} strokeLinecap="round" />
                    <circle cx={mapX(probeStart)} cy={y} r={isCurrent ? 3 : 2} className={dotClass} />
                    <circle cx={mapX(probeEnd)} cy={y} r={isCurrent ? 3 : 2} className={dotClass} />
                  </>}
                  <text x="6" y={y + 4} className={isCurrent ? "fill-primary" : "fill-muted-foreground"} fontSize="10" fontWeight={isCurrent ? "600" : "400"}>#{rank}</text>
                  <title>{payload.title + " " + formatRange(rangeStart, rangeEnd)}</title>
                </g>
              })}
              {pairs.length > 0 && !hasMappedCandidates && <text x={left} y={primerTop + 4} className="fill-muted-foreground" fontSize="10">{selectedPair ? t("design.contextPrimerUnavailable") : t("design.noCandidate")}</text>}
              {selectedPair && hasMappedCandidates && !selectedMappedPair && <text x={left} y={primerTop + primerRows * rowHeight + 12} className="fill-muted-foreground" fontSize="10">{t("design.contextPrimerUnavailable")}</text>}
              {hasMappedCandidates && <text x="6" y={primerHeadingY} className="fill-foreground" fontSize="11" fontWeight="600">{t("design.contextPrimerTrack")}</text>}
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
        <HoverTooltip
          info={pinnedInfo ? { ...pinnedInfo, pinned: true } : hoverInfo}
          onClose={() => closePinnedInfo(true)}
          closeLabel={t("design.contextCloseDetails")}
        />
      </CardContent>
    </Card>
  )
})

export { featureKind }
