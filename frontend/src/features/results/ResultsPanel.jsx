import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useFlipList } from "@/shared/hooks/useFlipList"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Select, DROPDOWN_PANEL_CLASS, dropdownItemClass } from "@/components/ui/select"
import { useT, useI18n } from "@/shared/lib/i18n"
import { specificityHitCounts } from "@/features/primer-design/specificityRanking"
import {
  CheckCircle2,
  XCircle,
  HelpCircle,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  Check,
  AlertTriangle,
  BadgeCheck,
  Dna,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { downloadExport } from "@/shared/api/hooks"
import { describeCandidateScreening } from "@/features/primer-design/screeningSummary"
import { previewUnverifiedPairs } from "./resultsEvidence"

const PAGE_SIZE = 10

const VALIDATION_RECOMMENDATION = {
  pass: "recommended",
  warning: "review",
  not_screened: "pending",
  fail: "rejected",
}
const RECOMMENDATION_DISPLAY_QUALITY = {
  recommended: null,
  review: "acceptable",
  pending: "acceptable",
  rejected: "poor",
}
const RECOMMENDATION_BUCKET = {
  recommended: 0,
  review: 1,
  pending: 2,
  rejected: 3,
}

function recommendationBucket(pair) {
  const tier = pair?.recommendation_tier
    || VALIDATION_RECOMMENDATION[pair?.validation_status || "not_screened"]
    || "pending"
  return RECOMMENDATION_BUCKET[tier] ?? RECOMMENDATION_BUCKET.pending
}

const QUALITY_MAP = {
  excellent: {
    variant: "success",
    color: "text-[var(--success)]",
    bg: "bg-[var(--success-soft)] border-[color-mix(in_srgb,var(--success)_32%,var(--border))]",
    icon: CheckCircle2,
    iconColor: "text-[var(--success)]",
  },
  good: {
    variant: "success",
    color: "text-[var(--accent-strong)]",
    bg: "bg-[var(--accent-soft)] border-[color-mix(in_srgb,var(--accent)_30%,var(--border))]",
    icon: CheckCircle2,
    iconColor: "text-[var(--accent)]",
  },
  acceptable: {
    variant: "warning",
    color: "text-[var(--warn)]",
    bg: "bg-[var(--warn-soft)] border-[color-mix(in_srgb,var(--warn)_32%,var(--border))]",
    icon: AlertTriangle,
    iconColor: "text-[var(--warn)]",
  },
  poor: {
    variant: "destructive",
    color: "text-[var(--danger)]",
    bg: "bg-[var(--danger-soft)] border-[color-mix(in_srgb,var(--danger)_32%,var(--border))]",
    icon: XCircle,
    iconColor: "text-[var(--danger)]",
  },
}

function dgValue(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${v.toFixed(2)} kcal/mol`
}

function tmValue(v) {
  if (v == null || Number.isNaN(v)) return "—"
  return `${Number(v).toFixed(1)} °C`
}

function endStabilityValue(pairThermo) {
  const left = pairThermo?.end_stability_left_kcal_per_mol
  const right = pairThermo?.end_stability_right_kcal_per_mol
  if (left != null || right != null) {
    const format = (value) => value == null ? "—" : `+${Number(value).toFixed(2)} kcal/mol`
    return `L: ${format(left)} / R: ${format(right)}`
  }
  return dgValue(pairThermo?.end_stability_left)
}

function endStabilityRisk(pairThermo) {
  if (pairThermo?.end_stability_left_risk === "high" || pairThermo?.end_stability_right_risk === "high") return "high"
  if (pairThermo?.end_stability_left_risk === "warning" || pairThermo?.end_stability_right_risk === "warning") return "warning"
  return pairThermo?.end_stability_left_risk || pairThermo?.end_stability_right_risk
}

function percentageValue(value) {
  if (value == null || value === "") return "—"
  const numeric = Number(value)
  return Number.isFinite(numeric) ? `${(numeric * 100).toFixed(2)}%` : "—"
}

function coverageValue(value) {
  if (value == null || value === "") return "—"
  const numeric = Number(value)
  return Number.isFinite(numeric) ? `${numeric.toFixed(1)}%` : "—"
}

function hitCountText(report, side, t) {
  const hits = Array.isArray(report?.[`${side}_hits`]) ? report[`${side}_hits`] : []
  const total = report?.[`${side}_hit_count`] ?? report?.[`${side}_match_count`] ?? hits.length
  const exact = report?.[`${side}_exact_hit_count`]
  const cap = report?.site_limit
  const truncated = Boolean(report?.[`${side}_hits_truncated`] ?? report?.[`${side}_hits_may_be_truncated`])
    || (cap != null && Number(total) >= Number(cap))
  const totalText = total == null || !Number.isFinite(Number(total)) ? "—" : `${total}${truncated ? "+" : ""}`
  return exact == null ? totalText : `${totalText} (${exact} ${t("spec.blastExactHits")})`
}

function offTargetHitCount(report) {
  const hasExplicitCounts = report?.left_off_target_hit_count != null || report?.right_off_target_hit_count != null
  if (hasExplicitCounts) return Number(report.left_off_target_hit_count || 0) + Number(report.right_off_target_hit_count || 0)
  const hits = [
    ...(Array.isArray(report?.left_hits) ? report.left_hits : []),
    ...(Array.isArray(report?.right_hits) ? report.right_hits : []),
  ]
  return hits.filter((hit) => Number(hit?.mismatches || 0) > 0 || Number(hit?.gaps || 0) > 0).length
}

function ampliconCount(report) {
  const value = report?.amplicon_count ?? report?.product_count
  if (value != null && Number.isFinite(Number(value))) return Number(value)
  return Array.isArray(report?.amplicons) ? report.amplicons.length : 0
}

const BOWTIE_TARGET_STATUS_KEYS = {
  on_target: "design.bowtieStatusOnTarget",
  on_target_with_off_targets: "design.bowtieStatusMixed",
  off_target_only: "design.bowtieStatusOffTarget",
  no_expected_amplicon: "design.bowtieStatusNoTarget",
  expected_size_match: "design.bowtieStatusSizeMatch",
  expected_size_not_found: "design.bowtieStatusSizeMissing",
  unclassified: "design.bowtieStatusUnclassified",
}

const BLAST_STATUS_KEYS = {
  single_amplicon: "spec.blastStatusSingleAmplicon",
  multiple_amplicons: "spec.blastStatusMultipleAmplicons",
  incomplete_pair: "spec.blastStatusIncompletePair",
  multiple_binding_sites: "spec.blastStatusMultipleBindingSites",
  no_oriented_amplicon: "spec.blastStatusNoOrientedAmplicon",
}

function translatedStatus(value, keys, t) {
  return keys[value] ? t(keys[value]) : value || "—"
}

function MismatchEvidence({ pair, t }) {
  const hasData = [pair.mismatch_rate, pair.mismatch_count, pair.left_mismatch_rate, pair.right_mismatch_rate].some((value) => value != null)
  if (!hasData) return null
  const hasInternal = Boolean(pair.internal_seq)
  return (
    <div className="rounded-md border bg-background/60 p-2">
      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{t("design.mismatchEvidence")}</div>
      <div className={cn("grid grid-cols-2 gap-2", hasInternal ? "sm:grid-cols-5" : "sm:grid-cols-4")}>
        <Metric label={t("design.templateMismatchRate")} value={percentageValue(pair.mismatch_rate)} highlight={Number(pair.mismatch_rate) > 0} />
        <Metric label={t("quality.mismatchCount")} value={pair.mismatch_count ?? "—"} highlight={Number(pair.mismatch_count) > 0} />
        <Metric label={t("design.forwardMismatchRate")} value={percentageValue(pair.left_mismatch_rate)} highlight={Number(pair.left_mismatch_rate) > 0} />
        <Metric label={t("design.reverseMismatchRate")} value={percentageValue(pair.right_mismatch_rate)} highlight={Number(pair.right_mismatch_rate) > 0} />
        {hasInternal && <Metric label={t("design.internalMismatchRate")} value={percentageValue(pair.internal_mismatch_rate)} highlight={Number(pair.internal_mismatch_rate) > 0} />}
      </div>
    </div>
  )
}

function bindingRiskValue(hit, t) {
  const risk = hit?.binding_risk
  if (!risk) return null
  const extendable = risk.extendable === true ? t("spec.dgExtendable") : risk.extendable === false ? t("spec.dgNotExtendable") : "—"
  const dg = risk.pentamer_dg_kcal_per_mol == null ? "—" : `${Number(risk.pentamer_dg_kcal_per_mol).toFixed(2)} kcal/mol`
  return `${extendable} · 3′ ΔG ${dg} · ${t("spec.dgUncalibrated")}`
}

function BowtieEvidence({ evidence, t }) {
  const left = evidence.left || {}
  const right = evidence.right || {}
  const targetStatus = evidence.target_status
  const offTargetAmplicons = Number(evidence.off_target_amplicon_count || 0)
  const statusIsPass = evidence.status === "pass" || targetStatus === "on_target" || targetStatus === "expected_size_match"
  const statusLabel = targetStatus
    ? translatedStatus(targetStatus, BOWTIE_TARGET_STATUS_KEYS, t)
    : (statusIsPass ? t("spec.bowtieScored") : t("spec.bowtieWarning"))
  const scope = evidence.scope === "whole_genome"
    ? t("spec.bowtieWholeGenome")
    : evidence.scope === "10kb_window" ? t("spec.bowtieWindow") : evidence.scope || "—"
  const leftHits = Array.isArray(evidence.left_hits) ? evidence.left_hits.length : Number(left.hit_count || 0)
  const rightHits = Array.isArray(evidence.right_hits) ? evidence.right_hits.length : Number(right.hit_count || 0)
  const amplicons = ampliconCount(evidence)
  return (
    <div className="rounded-md border bg-background/60 p-2">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{t("spec.bowtieResults")}</div>
        <Badge variant={statusIsPass && offTargetAmplicons === 0 ? "success" : "warning"} className="text-[10px]">{statusLabel}</Badge>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
        <Metric label={t("spec.bowtieLeftScore")} value={evidence.left_score != null ? Number(evidence.left_score).toFixed(1) : "—"} />
        <Metric label={t("spec.bowtieRightScore")} value={evidence.right_score != null ? Number(evidence.right_score).toFixed(1) : "—"} />
        <Metric label={t("spec.bowtiePairScore")} value={evidence.pair_score != null ? Number(evidence.pair_score).toFixed(1) : "—"} />
        <Metric label={t("spec.bowtieMismatchRate")} value={`${percentageValue(evidence.left_mismatch_rate ?? left.mismatch_rate)} / ${percentageValue(evidence.right_mismatch_rate ?? right.mismatch_rate)}`} />
        <Metric label={t("design.bowtieThreePrimeSeed")} value={`${left.best_hit?.three_prime_seed_mismatches ?? "—"} / ${right.best_hit?.three_prime_seed_mismatches ?? "—"}`} />
        <Metric label={t("design.bowtiePrimerHits")} value={`${leftHits} / ${rightHits}`} />
        <Metric label={t("spec.bowtieScope")} value={scope} />
      </div>
      <div className="mt-1 text-[11px] text-muted-foreground">
        {t("spec.blastAmplicons")}: {amplicons} · {t("design.bowtieOffTarget")}: {offTargetAmplicons} · {t("design.bowtieTargetStatus")}: {statusLabel}
      </div>
      {(bindingRiskValue(left.best_hit, t) || bindingRiskValue(right.best_hit, t)) && (
        <div className="mt-1 text-[11px] text-muted-foreground">
          3′ ΔG: {bindingRiskValue(left.best_hit, t) || "—"} / {bindingRiskValue(right.best_hit, t) || "—"}
        </div>
      )}
    </div>
  )
}

function BlastEvidence({ evidence, t }) {
  const leftHits = Array.isArray(evidence.left_hits) ? evidence.left_hits : []
  const rightHits = Array.isArray(evidence.right_hits) ? evidence.right_hits : []
  const offTargetHits = offTargetHitCount(evidence)
  const amplicons = ampliconCount(evidence)
  const isSpecific = evidence.specific === true
  const isOffTarget = evidence.specific === false || offTargetHits > 0 || amplicons > 1
  const statusLabel = evidence.specific === true
    ? t("spec.blastSpecific")
    : evidence.specific === false ? t("spec.blastOffTarget") : translatedStatus(evidence.status, BLAST_STATUS_KEYS, t)
  const bindingSites = [
    ...leftHits.map((hit) => ({ ...hit, primer: t("spec.blastLeftHits") })),
    ...rightHits.map((hit) => ({ ...hit, primer: t("spec.blastRightHits") })),
  ]
  const firstAmplicon = Array.isArray(evidence.amplicons) ? evidence.amplicons[0] : null
  const leftCoverage = leftHits[0]?.query_coverage
  const rightCoverage = rightHits[0]?.query_coverage
  return (
    <div className="rounded-md border bg-background/60 p-2">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{t("spec.blastResults")}</div>
        <Badge variant={isSpecific ? "success" : isOffTarget ? "warning" : "outline"} className="text-[10px]">{statusLabel}</Badge>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        <Metric label={t("spec.blastLeftHits")} value={hitCountText(evidence, "left", t)} />
        <Metric label={t("spec.blastRightHits")} value={hitCountText(evidence, "right", t)} />
        <Metric label={t("spec.blastAmplicons")} value={amplicons} />
        <Metric label={t("spec.blastOffTargetHits")} value={offTargetHits} highlight={offTargetHits > 0} />
        <Metric label={t("spec.blastCoverage")} value={`${coverageValue(leftCoverage)} / ${coverageValue(rightCoverage)}`} />
      </div>
      <div className="mt-1 text-[11px] text-muted-foreground">
        {t("spec.blastStatus")}: {translatedStatus(evidence.status, BLAST_STATUS_KEYS, t)} · {t("spec.blastExpectedTarget")}: {Number(evidence.on_target_amplicon_count || 0)} / {Number(evidence.off_target_amplicon_count || 0)}
      </div>
      {firstAmplicon && <div className="mt-1 font-mono text-[11px] text-muted-foreground">{firstAmplicon.seqid}:{firstAmplicon.start}..{firstAmplicon.end} · {firstAmplicon.length ?? "—"} bp</div>}
      {bindingSites.length > 0 && (
        <details className="mt-2 border-t pt-2">
          <summary className="cursor-pointer text-[11px] font-medium">{t("design.blastHitDetails")}</summary>
          <div className="mt-1 space-y-0.5 font-mono text-[11px] text-muted-foreground">
            {bindingSites.slice(0, 8).map((hit, index) => (
              <div key={`${hit.primer}-${hit.seqid}-${hit.start}-${hit.end}-${index}`}>
                {hit.primer}: {hit.seqid}:{hit.start}..{hit.end} · {t("quality.mismatchCount")} {hit.mismatches ?? "—"} · {t("spec.blastCoverage")} {coverageValue(hit.query_coverage)}
                {bindingRiskValue(hit, t) ? ` · ${bindingRiskValue(hit, t)}` : ""}
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

function LocalTemplateEvidence({ evidence, t }) {
  const complete = evidence.status === "pass"
  return (
    <div className="rounded-md border bg-background/60 p-2">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{t("spec.localTemplateResults")}</div>
        <Badge variant={complete ? "success" : "warning"} className="text-[10px]">
          {complete ? t("spec.localTemplatePass") : t("spec.localTemplateReview")}
        </Badge>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Metric label={t("spec.blastLeftHits")} value={evidence.left_match_count ?? "—"} />
        <Metric label={t("spec.blastRightHits")} value={evidence.right_match_count ?? "—"} />
        <Metric label={t("spec.blastAmplicons")} value={evidence.product_count ?? "—"} />
      </div>
      <div className="mt-1 text-[11px] text-muted-foreground">{t("spec.localTemplateOnly")}</div>
    </div>
  )
}

const HARD_FAIL_REASON_KEYS = {
  product_count_gt_one: "design.hardFailProductCount",
  off_target_only: "design.hardFailOffTargetOnly",
  high_risk: "design.hardFailHighRisk",
  blast_no_valid_amplicon: "design.hardFailBlastNoAmplicon",
  blast_specificity_below_45: "design.hardFailBlastLowSpecificity",
  blast_truncated_non_specific: "design.hardFailBlastTruncated",
}

function ValidationAudit({ pair, t }) {
  const reasons = Array.isArray(pair.validation?.checks?.hard_fail_reasons)
    ? pair.validation.checks.hard_fail_reasons
    : []
  const conflict = pair.specificity_conflict === true || pair.validation?.checks?.specificity_evidence?.conflict === true
  const notScreened = pair.validation_status === "not_screened"
  if (!notScreened && reasons.length === 0 && !conflict) return null
  return (
    <div
      data-validation-status={pair.validation_status || ""}
      className="rounded-md border border-warning/30 bg-warning/5 p-2 text-[11px] text-muted-foreground"
    >
      <div className="font-semibold text-foreground">{t("design.validationAudit")}</div>
      {notScreened && <div>{t("design.validationNotScreened")}</div>}
      {reasons.map((reason) => (
        <div key={reason}>{HARD_FAIL_REASON_KEYS[reason] ? t(HARD_FAIL_REASON_KEYS[reason]) : reason}</div>
      ))}
      {conflict && <div>{t("design.specificityConflict")}</div>}
    </div>
  )
}

/**
 * Compact, always-visible specificity/validation annotation for a pair.
 * The forward/reverse non-specificity rates act as the per-side conclusion;
 * non-zero rates/counts and hard or non-specific verdicts are shown in red
 * using the existing hard-fail i18n keys.
 */
const SPECIFICITY_REASON_KEYS = new Set([
  "product_count_gt_one",
  "off_target_only",
  "blast_no_valid_amplicon",
  "blast_specificity_below_45",
  "blast_truncated_non_specific",
])

function SpecificityNote({ pair, t }) {
  const reasons = Array.isArray(pair.validation?.checks?.hard_fail_reasons)
    ? pair.validation.checks.hard_fail_reasons.filter((reason) => typeof reason === "string")
    : []
  const conflict = pair.specificity_conflict === true
    || pair.validation?.checks?.specificity_evidence?.conflict === true
  const specificityReasons = reasons.filter((reason) => SPECIFICITY_REASON_KEYS.has(reason))
  const destructive = pair.validation?.checks?.hard_fail === true
    || pair.validation_status === "fail"
    || pair.specificity?.specific === false
    || (pair.validation_status === "warning" && (specificityReasons.length > 0 || conflict))
  const firstReason = reasons.find((reason) => HARD_FAIL_REASON_KEYS[reason])
  const conclusion = destructive
    ? (firstReason ? t(HARD_FAIL_REASON_KEYS[firstReason]) : t("design.hardFailBlastLowSpecificity"))
    : null
  const rates = [
    { key: "design.templateMismatchRate", value: pair.mismatch_rate },
  ]
  const mismatchCount = Number(pair.mismatch_count)
  const offTargetHits = pair.specificity ? offTargetHitCount(pair.specificity) : 0
  return (
    <div
      data-specificity-note={destructive ? "destructive" : "clear"}
      className={cn(
        "mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] leading-tight",
        destructive ? "text-destructive" : "text-muted-foreground",
      )}
    >
      <span className="font-semibold uppercase tracking-wide">{t("design.primerEvidence")}</span>
      {rates.map(({ key, value }) => (
        <span key={key} className="inline-flex items-center gap-1">
          <span>{t(key)}</span>
          <span className={cn("font-mono", Number(value) > 0 && "font-semibold text-destructive")}>{percentageValue(value)}</span>
        </span>
      ))}
      {mismatchCount > 0 && (
        <span className="inline-flex items-center gap-1">
          <span>{t("quality.mismatchCount")}</span>
          <span className="font-mono font-semibold text-destructive">{pair.mismatch_count}</span>
        </span>
      )}
      {offTargetHits > 0 && (
        <span className="inline-flex items-center gap-1">
          <span>{t("spec.blastOffTargetHits")}</span>
          <span className="font-mono font-semibold text-destructive">{offTargetHits}</span>
        </span>
      )}
      {conclusion && <span className="font-semibold">{conclusion}</span>}
    </div>
  )
}

// Spreadsheets treat a leading `=`, `+`, `-`, `@`, tab or CR as a formula.
// Mirrors export_service._SPREADSHEET_FORMULA_PREFIXES on the server.
const SPREADSHEET_FORMULA_PREFIXES = ["=", "+", "-", "@", "\t", "\r"]

/** Neutralize spreadsheet formulas without touching numeric cells. */
function neutralizeSpreadsheetFormula(value) {
  if (typeof value === "string" && SPREADSHEET_FORMULA_PREFIXES.some((prefix) => value.startsWith(prefix))) {
    return "'" + value
  }
  return value
}

/**
 * Serialize one delimited cell with the same semantics as the server's
 * `pandas.to_csv` (QUOTE_MINIMAL + doubled quotes): only fields containing the
 * separator, a double quote, LF or CR are wrapped; formula prefixed text is
 * neutralized first, exactly like `_escape_spreadsheet_frame`.
 */
function formatDelimitedCell(value, sep) {
  const text = neutralizeSpreadsheetFormula(value)
  const str = text == null ? "" : String(text)
  if (str.includes(sep) || str.includes('"') || str.includes("\n") || str.includes("\r")) {
    return '"' + str.replace(/"/g, '""') + '"'
  }
  return str
}

function serializeDelimitedRow(cells, sep) {
  return cells.map((cell) => formatDelimitedCell(cell, sep)).join(sep)
}

/**
 * Export primer pairs as CSV (client-side fallback for single-design results).
 * The first four columns remain pair_id/name/left_seq/right_seq. Escaping and
 * formula neutralization mirror the server export path so a FASTA header used
 * as `sequence_name` cannot shift columns or execute as a formula.
 */
function clientExport(result, pairs, templateSequence, format) {
  const sep = format === "tsv" ? "\t" : ","
  const templateName = result?.sequence_name || result?.sequence_id || "sequence"
  const columns = [
    "pair_id", "name", "left_seq", "right_seq",
    "left_genomic_start", "left_genomic_end", "right_genomic_start", "right_genomic_end", "product_size", "product_sequence", "template_sequence",
    "left_strand", "right_strand", "genome_seqid", "coordinate_system", "template_id", "template_name",
    "left_length", "right_length", "left_tm", "right_tm", "left_gc", "right_gc", "internal_seq", "internal_start", "internal_length", "internal_tm", "internal_gc",
    "penalty", "quality", "rank", "quality_score", "primer3_score", "validation_score", "validation_status", "candidate_rank", "specificity_component_score", "specificity_rank", "specificity_engine", "specificity_status", "specificity_left_match_count", "specificity_right_match_count", "specificity_product_count", "specificity_specific", "bowtie_left_score", "bowtie_right_score", "bowtie_pair_score", "bowtie_scope", "bowtie_amplicon_count", "bowtie_target_status", "bowtie_on_target_amplicon_count", "bowtie_off_target_amplicon_count", "bowtie_size_match_amplicon_count", "bowtie_left_3prime_seed_mismatches", "bowtie_right_3prime_seed_mismatches", "mismatch_count", "mismatch_rate", "left_mismatch_count", "right_mismatch_count", "left_mismatch_rate", "right_mismatch_rate",
    "compl_any", "compl_end", "left_tm_thermo", "right_tm_thermo", "left_hairpin_dg", "right_hairpin_dg", "left_hairpin_risk", "right_hairpin_risk",
    "left_homodimer_dg", "right_homodimer_dg", "left_homodimer_risk", "right_homodimer_risk", "heterodimer_dg", "heterodimer_risk", "tm_diff", "tm_diff_risk", "end_stability_left", "end_stability_right",
  ]
  const rows = pairs.map((p) => {
    const leftStart = p.left_genomic_start ?? (Number(p.left_start) + 1)
    const leftEnd = p.left_genomic_end ?? p.left_end ?? (Number(p.left_start) + Number(p.left_length || 0))
    const rightStart = p.right_genomic_start ?? (Number(p.right_binding_start ?? (Number(p.right_start) - Number(p.right_length || 0) + 1)) + 1)
    const rightEnd = p.right_genomic_end ?? p.right_end ?? (Number(p.right_start) + 1)
    return [
      p.pair_id != null ? p.pair_id : "—",
      templateName,
      p.left_seq || "",
      p.right_seq || "",
      leftStart,
      leftEnd,
      rightStart,
      rightEnd,
      p.product_size ?? "",
      p.product_sequence || "",
      templateSequence || p.template_sequence || p.product_sequence || "",
      p.left_strand || "+",
      p.right_strand || "-",
      p.genome_seqid || "",
      p.coordinate_system || "template",
      result?.sequence_id || "",
      templateName,
      p.left_length ?? "",
      p.right_length ?? "",
      p.left_tm != null ? Number(p.left_tm).toFixed(2) : "",
      p.right_tm != null ? Number(p.right_tm).toFixed(2) : "",
      p.left_gc != null ? Number(p.left_gc).toFixed(2) : "",
      p.right_gc != null ? Number(p.right_gc).toFixed(2) : "",
      p.internal_seq || "",
      p.internal_start ?? "",
      p.internal_length ?? "",
      p.internal_tm != null ? Number(p.internal_tm).toFixed(2) : "",
      p.internal_gc != null ? Number(p.internal_gc).toFixed(2) : "",
      p.pair_penalty != null ? Number(p.pair_penalty).toFixed(3) : "",
      p.quality || "",
      p.rank ?? "—",
      p.quality_score != null ? Number(p.quality_score).toFixed(2) : "",
      p.primer3_score != null ? Number(p.primer3_score).toFixed(2) : "",
      p.validation_score != null ? Number(p.validation_score).toFixed(2) : "",
      p.validation_status || "",
      p.candidate_rank ?? "",
      p.validation?.components?.specificity ?? "",
      p.specificity_rank ?? "",
      p.specificity?.source || "",
      p.specificity?.status || "",
      p.specificity?.left_match_count ?? "",
      p.specificity?.right_match_count ?? "",
      p.specificity?.product_count ?? "",
      p.specificity?.specific == null ? "" : p.specificity.specific,
      p.bowtie?.left_score ?? "",
      p.bowtie?.right_score ?? "",
      p.bowtie?.pair_score ?? "",
      p.bowtie?.scope || "",
      p.bowtie?.amplicon_count ?? "",
      p.bowtie?.target_status || "",
      p.bowtie?.on_target_amplicon_count ?? "",
      p.bowtie?.off_target_amplicon_count ?? "",
      p.bowtie?.size_match_amplicon_count ?? "",
      p.bowtie?.left?.best_hit?.three_prime_seed_mismatches ?? "",
      p.bowtie?.right?.best_hit?.three_prime_seed_mismatches ?? "",
      p.mismatch_count ?? "",
      p.mismatch_rate != null ? (Number(p.mismatch_rate) * 100).toFixed(2) + "%" : "",
      p.left_mismatch_count ?? "",
      p.right_mismatch_count ?? "",
      p.left_mismatch_rate != null ? (Number(p.left_mismatch_rate) * 100).toFixed(2) + "%" : "",
      p.right_mismatch_rate != null ? (Number(p.right_mismatch_rate) * 100).toFixed(2) + "%" : "",
      p.compl_any ?? "",
      p.compl_end ?? "",
      p.left_thermo?.tm ?? "",
      p.right_thermo?.tm ?? "",
      p.left_thermo?.hairpin_dg ?? "",
      p.right_thermo?.hairpin_dg ?? "",
      p.left_thermo?.hairpin_risk ?? "",
      p.right_thermo?.hairpin_risk ?? "",
      p.left_thermo?.homodimer_dg ?? "",
      p.right_thermo?.homodimer_dg ?? "",
      p.left_thermo?.homodimer_risk ?? "",
      p.right_thermo?.homodimer_risk ?? "",
      p.pair_thermo?.heterodimer_dg ?? "",
      p.pair_thermo?.heterodimer_risk ?? "",
      p.pair_thermo?.tm_diff ?? "",
      p.pair_thermo?.tm_diff_risk ?? "",
      p.pair_thermo?.end_stability_left ?? "",
      p.pair_thermo?.end_stability_right ?? "",
    ]
  })
  if (import.meta.env.DEV) {
    // A mis-shaped row silently shifts every later column in a spreadsheet.
    rows.forEach((row, index) => {
      if (row.length !== columns.length) {
        console.warn(`[clientExport] row ${index} has ${row.length} cells; expected ${columns.length}`)
      }
    })
  }
  const content = [serializeDelimitedRow(columns, sep), ...rows.map((row) => serializeDelimitedRow(row, sep))].join("\n")
  const mime = format === "tsv" ? "text/tab-separated-values" : "text/csv"
  const blob = new Blob([content], { type: mime + ";charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = "primer_pairs." + format
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

/** Serialize the complete single-design response for a lossless JSON download. */
export function serializeDesignResult(result) {
  return JSON.stringify(result ?? {}, null, 2)
}

function clientJsonExport(result) {
  const blob = new Blob([serializeDesignResult(result)], { type: "application/json;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = "primer_design.json"
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

function viewQuality(pair) {
  try {
    sessionStorage.setItem("primer3-quality-review", JSON.stringify({
      left: pair.left_seq,
      right: pair.right_seq,
      mismatch_rate: pair.mismatch_rate ?? 0,
    }))
  } catch { /* ignore */ }
  window.location.hash = "#/quality-review"
}

export const BOWTIE_ANALYSIS_STORAGE_KEY = "primer3-bowtie-analysis"

/**
 * Hand a candidate pair off to the Specificity page's Bowtie section. Primer
 * sequences are always included; genome/coordinate context is only forwarded
 * when the design result actually carries it — never invented here.
 */
export function viewBowtieAnalysis(result, pair) {
  try {
    const seqid = result?.coordinate_seqid || result?.genome_seqid || pair?.genome_seqid || null
    const position = result?.coordinate_position ?? null
    sessionStorage.setItem(BOWTIE_ANALYSIS_STORAGE_KEY, JSON.stringify({
      left: pair?.left_seq || "",
      right: pair?.right_seq || "",
      genome_id: result?.genome_id || null,
      coordinate_seqid: seqid,
      coordinate_position: position,
    }))
  } catch { /* ignore */ }
  window.location.hash = "#/specificity"
}

function ExportDropdown({ result, pairs, jobId, templateSequence }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const menuRef = useRef(null)
  const hasServerXlsx = Boolean(jobId)

  useEffect(() => {
    if (!open) return undefined
    menuRef.current?.querySelector('[role="menuitem"]:not(:disabled)')?.focus()
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault()
        setOpen(false)
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [open])

  return (
    <div className="relative">
      <Button
        variant="outline"
        size="sm"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <Download className="h-3.5 w-3.5" />
        {t("export.download")}
        <ChevronDown className="h-3 w-3" />
      </Button>
      {open && (
        <>
          <div className="fixed inset-0 z-10" aria-hidden="true" onClick={() => setOpen(false)} />
          <div
            ref={menuRef}
            tabIndex={-1}
            className={cn("absolute right-0 top-full mt-1 w-52", DROPDOWN_PANEL_CLASS)}
            role="menu"
            aria-label={t("export.download")}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.preventDefault()
                setOpen(false)
              }
            }}
          >
            <button
              type="button"
              role="menuitem"
              className={dropdownItemClass()}
              onClick={() => { setOpen(false); clientExport(result, pairs, templateSequence, "csv") }}
            >
              <Download className="h-3 w-3" />
              {t("export.csv")}
            </button>
            <button
              type="button"
              role="menuitem"
              className={dropdownItemClass()}
              onClick={() => { setOpen(false); clientExport(result, pairs, templateSequence, "tsv") }}
            >
              <Download className="h-3 w-3" />
              {t("export.tsv")}
            </button>
            <button
              type="button"
              role="menuitem"
              className={dropdownItemClass()}
              onClick={() => { setOpen(false); clientJsonExport(result) }}
            >
              <Download className="h-3 w-3" />
              {t("export.json")}
            </button>
            <button
              type="button"
              role="menuitem"
              disabled={!hasServerXlsx}
              aria-disabled={!hasServerXlsx}
              title={t(hasServerXlsx ? "export.xlsx" : "export.xlsxUnavailable")}
              className={dropdownItemClass()}
              onClick={() => {
                if (!hasServerXlsx) return
                setOpen(false)
                downloadExport(jobId, "xlsx", "pairs")
              }}
            >
              <Download className="h-3 w-3" />
              {t(hasServerXlsx ? "export.xlsx" : "export.xlsxUnavailable")}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

/**
 * A single primer pair card.
 */
const PrimerPairCard = memo(function PrimerPairCard({ pair, index, cardRef, isSelected, onSelect, onBowtieAnalysis }) {
  const t = useT()
  // Candidate cards stay compact: only the primer sequences (with Tm/GC and a
  // compact specificity note) are visible. The mismatch evidence, thermodynamics,
  // validation audit and engine hit details live behind the expand toggle.
  const [expanded, setExpanded] = useState(false)
  const [copied, setCopied] = useState(false)
  const qualityDetailsId = `primer-quality-details-${pair.pair_id ?? index}`

  const quality = pair.quality || "poor"
  const rawRecommendationTier = pair.recommendation_tier
    || VALIDATION_RECOMMENDATION[pair.validation_status || "not_screened"]
    || "pending"
  const recommendationTier = Object.hasOwn(RECOMMENDATION_DISPLAY_QUALITY, rawRecommendationTier)
    ? rawRecommendationTier
    : "pending"
  const displayQuality = RECOMMENDATION_DISPLAY_QUALITY[recommendationTier] || quality
  const qConfig = QUALITY_MAP[displayQuality] || QUALITY_MAP.poor
  const QualityIcon = qConfig.icon

  const screening = describeCandidateScreening(pair)
  const screeningText = screening.kind === "off_target_products"
    ? t("design.screen.off_target_products", { count: screening.count })
    : screening.kind === "single_side_hits"
      ? t("design.screen.single_side_hits", { left: screening.left, right: screening.right })
      : screening.kind === "failed"
        ? t("design.screen.failed", { engines: screening.engines.join(", ") })
        : t(`design.screen.${screening.kind}`)

  const left = pair.left_thermo
  const right = pair.right_thermo
  const pairT = pair.pair_thermo
  const leftCoordinateStart = pair.left_genomic_start ?? (Number(pair.left_start) + 1)
  const leftCoordinateEnd = pair.left_genomic_end ?? pair.left_end ?? (Number(pair.left_start) + Number(pair.left_length || 0))
  const rightCoordinateStart = pair.right_genomic_start ?? (Number(pair.right_binding_start ?? (Number(pair.right_start) - Number(pair.right_length || 0) + 1)) + 1)
  const rightCoordinateEnd = pair.right_genomic_end ?? pair.right_end ?? (Number(pair.right_start) + 1)
  // Genome-wide specificity comes from the BLAST report, not the template
  // mismatch rate below. Show per-side binding sites and off-target hits;
  // never render "not screened" as a clean zero.
  const specificity = pair.specificity || null
  const hitCounts = specificityHitCounts(specificity)
  const leftHits = hitCounts ? hitCounts.left : null
  const rightHits = hitCounts ? hitCounts.right : null
  const leftOff = hitCounts ? hitCounts.offTargetLeft : 0
  const rightOff = hitCounts ? hitCounts.offTargetRight : 0
  const hitCap = specificity?.site_limit
  const leftTrunc = specificity
    ? Boolean(specificity.left_hits_truncated || specificity.left_hits_may_be_truncated) || (hitCap != null && Number(leftHits) >= Number(hitCap))
    : false
  const rightTrunc = specificity
    ? Boolean(specificity.right_hits_truncated || specificity.right_hits_may_be_truncated) || (hitCap != null && Number(rightHits) >= Number(hitCap))
    : false

  async function copyPair() {
    const text = `>pair_${pair.pair_id + 1}_left\n${pair.left_seq}\n>pair_${pair.pair_id + 1}_right\n${pair.right_seq}\n`
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // ignore
    }
  }

  return (
    <div
      ref={cardRef}
      className={cn("rounded-lg border p-3 transition-colors", qConfig.bg, isSelected && "ring-2 ring-primary border-primary")}
    >
      <div className="flex items-start gap-3">
        <div className="mt-0.5 shrink-0">
          <QualityIcon className={cn("h-5 w-5", qConfig.iconColor)} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="flex min-w-0 flex-1 flex-wrap items-center gap-2 text-left"
              onClick={() => onSelect?.(pair.pair_id)}
              aria-pressed={isSelected}
            >
            <span className="text-sm font-semibold">#{index + 1}</span>
            <Badge variant={qConfig.variant} className="text-[10px]" data-recommendation-tier={recommendationTier}>
              {recommendationTier === "recommended"
                ? t(`pair.quality.${quality}`)
                : t(`pair.recommendation.${recommendationTier}`)}
            </Badge>
            <span className="text-xs text-muted-foreground">
              {pair.product_size} {t("common.bp")}
            </span>
            <Badge variant="outline" className="text-[10px]" title={t("design.designScoreHint")}>
              {t("quality.designScore")}: {pair.quality_score != null ? Number(pair.quality_score).toFixed(1) : "—"}
            </Badge>
            <Badge data-status={pair.validation_status || "not_screened"} variant={pair.validation_status === "pass" ? "success" : pair.validation_status === "warning" ? "warning" : "outline"} className="validation-badge text-[10px]" title={t("design.validationScoreHint")}>
              {t("design.validationScore")}: {pair.validation_score != null ? Number(pair.validation_score).toFixed(1) : "—"}
            </Badge>
            {pair.candidate_rank != null && (
              <span className="text-[10px] text-muted-foreground">{t("design.candidateRank")} #{pair.candidate_rank}</span>
            )}
            </button>
            <span className="ml-auto flex items-center gap-1">
              <span className="text-xs text-muted-foreground" title={t("design.penaltyHint")}>
                {t("pair.penalty")} {pair.pair_penalty != null ? Number(pair.pair_penalty).toFixed(2) : "—"}
              </span>
              <Button variant="ghost" size="sm" className="h-7 w-7 p-0" onClick={copyPair} title={t("pair.copyPair")}>
                {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => viewQuality(pair)}
                title={t("quality.detailedQuality")}
              >
                <BadgeCheck className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => onBowtieAnalysis?.(pair)}
                title={t("spec.bowtieAnalyze")}
                aria-label={t("spec.bowtieAnalyze")}
              >
                <Dna className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 w-7 p-0"
                onClick={() => setExpanded((value) => !value)}
                aria-expanded={expanded}
                aria-controls={expanded ? qualityDetailsId : undefined}
                aria-label={expanded ? t("pair.lessDetails") : t("pair.moreDetails")}
                title={expanded ? t("pair.lessDetails") : t("pair.moreDetails")}
              >
                {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              </Button>
            </span>
          </div>

{/* Always visible: the pair's primer sequences (Tm/GC) plus a compact
              specificity/validation annotation. */}
          <div className="mt-2 space-y-1 text-xs">
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-md border bg-background/60 px-2 py-1.5">
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                  <span>{t("pair.leftPrimer")}</span>
                  <span className="font-mono normal-case">
                    {leftCoordinateStart}..{leftCoordinateEnd} · {pair.left_length}nt · Tm {tmValue(pair.left_tm)} · GC {pair.left_gc != null ? Number(pair.left_gc).toFixed(1) : "—"}%
                  </span>
                </div>
                <div className="dna-sequence mt-1 break-all text-xs" title={pair.left_seq}>{pair.left_seq}</div>
                <div className="mt-0.5 text-[10px] text-muted-foreground">
                  {leftHits == null ? (
                    t("design.notScreenedShort")
                  ) : (
                    <>
                      <span className={cn("font-mono", Number(leftHits) > 1 && "font-semibold text-destructive")} title={leftTrunc ? t("design.blastHitsTruncated") : undefined}>{t("spec.blastLeftHits")} {leftHits}{leftTrunc ? "+" : ""}</span>
                      {leftOff > 0 && <span className="ml-2 font-mono font-semibold text-destructive">{t("spec.blastOffTargetHits")} {leftOff}</span>}
                    </>
                  )}
                </div>
              </div>
              <div className="rounded-md border bg-background/60 px-2 py-1.5">
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                  <span>{t("pair.rightPrimer")}</span>
                  <span className="font-mono normal-case">
                    {rightCoordinateStart}..{rightCoordinateEnd} · {pair.right_length}nt · Tm {tmValue(pair.right_tm)} · GC {pair.right_gc != null ? Number(pair.right_gc).toFixed(1) : "—"}%
                  </span>
                </div>
                <div className="dna-sequence mt-1 break-all text-xs" title={pair.right_seq}>{pair.right_seq}</div>
                <div className="mt-0.5 text-[10px] text-muted-foreground">
                  {rightHits == null ? (
                    t("design.notScreenedShort")
                  ) : (
                    <>
                      <span className={cn("font-mono", Number(rightHits) > 1 && "font-semibold text-destructive")} title={rightTrunc ? t("design.blastHitsTruncated") : undefined}>{t("spec.blastRightHits")} {rightHits}{rightTrunc ? "+" : ""}</span>
                      {rightOff > 0 && <span className="ml-2 font-mono font-semibold text-destructive">{t("spec.blastOffTargetHits")} {rightOff}</span>}
                    </>
                  )}
                </div>
              </div>
              {pair.internal_seq && (
                <div className="rounded-md border bg-background/60 px-2 py-1.5 sm:col-span-2">
                  <div className="flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                    <span>{t("pair.internalProbe")}</span>
                    <span className="font-mono normal-case">{pair.internal_seq.length}nt · Tm {tmValue(pair.internal_tm)} · GC {pair.internal_gc != null ? Number(pair.internal_gc).toFixed(1) : "—"}%</span>
                  </div>
                  <div className="dna-sequence mt-1 break-all text-xs" title={pair.internal_seq}>{pair.internal_seq}</div>
                  <div className="mt-0.5 text-[10px] text-muted-foreground">
                    {t("design.internalMismatchRate")}{" "}
                    <span className={cn("font-mono", Number(pair.internal_mismatch_rate) > 0 && "font-semibold text-destructive")}>{percentageValue(pair.internal_mismatch_rate)}</span>
                  </div>
                </div>
              )}
            </div>
            <SpecificityNote pair={pair} t={t} />
          </div>
          <p data-screening-kind={screening.kind} className="mt-2 rounded-md border border-border/70 bg-background/70 px-2.5 py-2 text-xs leading-relaxed text-muted-foreground">
            {screeningText}{screening.truncated && " " + t("design.screen.truncatedSuffix")}
          </p>

          {/* Collapsed by default: mismatch evidence, thermodynamics, validation
              audit and the engine hit details. Only the primer sequences and the
              screening summary above stay visible without opening the details. */}
          {expanded && (
            <div id={qualityDetailsId} className="mt-3 space-y-2 border-t pt-2 text-xs">
              <MismatchEvidence pair={pair} t={t} />
              {(left || right) && (
                <div className="grid gap-2 sm:grid-cols-2">
                  {left && <ThermoBlock title={t("pair.leftPrimer")} thermo={left} />}
                  {right && <ThermoBlock title={t("pair.rightPrimer")} thermo={right} />}
                </div>
              )}
              {pairT && (
                <div className="rounded-md border bg-background/60 p-2">
                  <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {t("pair.heterodimer")} / {t("pair.tmDiff")} / {t("pair.endStability")}
                  </div>
                  <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
                    <Metric label={t("pair.heterodimer")} value={dgValue(pairT.heterodimer_dg)} risk={pairT.heterodimer_risk} />
                    <Metric label={t("pair.tmDiff")} value={pairT.tm_diff != null ? `${Number(pairT.tm_diff).toFixed(2)} °C` : "—"} risk={pairT.tm_diff_risk} />
                    <Metric label={t("pair.endStability")} value={endStabilityValue(pairT)} risk={endStabilityRisk(pairT)} />
                    <Metric label="Compl any/end" value={`${Number(pair.compl_any || 0).toFixed(1)} / ${Number(pair.compl_end || 0).toFixed(1)}`} />
                  </div>
                </div>
              )}
              <ValidationAudit pair={pair} t={t} />
              {pair.bowtie && <BowtieEvidence evidence={pair.bowtie} t={t} />}
              {pair.specificity?.source === "Local template"
                ? <LocalTemplateEvidence evidence={pair.specificity} t={t} />
                : pair.specificity && <BlastEvidence evidence={pair.specificity} t={t} />}
            </div>
          )}
        </div>
      </div>
    </div>
  )
})

function ThermoBlock({ title, thermo }) {
  const t = useT()
  return (
    <div className="rounded-md border bg-background/60 p-2">
      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</div>
      <div className="grid grid-cols-3 gap-x-3 gap-y-1">
        <Metric label={t("thermo.meltingTemp")} value={tmValue(thermo.tm)} />
        <Metric label={t("pair.hairpin")} value={dgValue(thermo.hairpin_dg)} risk={thermo.hairpin_risk} />
        <Metric label={t("pair.homodimer")} value={dgValue(thermo.homodimer_dg)} risk={thermo.homodimer_risk} />
      </div>
    </div>
  )
}

function Metric({ label, value, risk }) {
  return (
    <div className="flex flex-col">
      <span className="text-[10px] text-muted-foreground">{label}</span>
      <span className="flex items-center gap-1 font-mono text-xs">
        {value}
        {risk && risk !== "unknown" && (
          <span className={cn("inline-block h-1.5 w-1.5 rounded-full",
            risk === "pass" && "bg-emerald-500",
            risk === "warning" && "bg-amber-500",
            risk === "high" && "bg-red-500",
          )} />
        )}
      </span>
    </div>
  )
}

/**
 * Results panel — displays design output.
 */
export default memo(function ResultsPanel({ result, isLoading, isSpecificityPending, error, className, jobId, templateSequence, selectedPairId, onSelectPairId }) {
  const t = useT()
  const { language } = useI18n()
  const [page, setPage] = useState(0)
  const [sortBy, setSortBy] = useState("validation")

  const pairs = useMemo(() => previewUnverifiedPairs(result?.pairs || [], isSpecificityPending), [result?.pairs, isSpecificityPending])
  const sortedPairs = useMemo(() => {
    const value = (pair) => sortBy === "penalty"
      ? Number(pair.pair_penalty ?? Infinity)
      : -Number(pair.recommendation_score ?? pair.validation_score ?? pair.computational_score ?? -Infinity)
    const sourceRank = (pair) => {
      const rank = Number(pair.recommendation_rank ?? pair.rank ?? pair.candidate_rank)
      return Number.isFinite(rank) ? rank : Infinity
    }
    return pairs.map((pair, index) => ({ pair, index })).sort((a, b) => (
      recommendationBucket(a.pair) - recommendationBucket(b.pair)
      || value(a.pair) - value(b.pair)
      || sourceRank(a.pair) - sourceRank(b.pair)
      || a.index - b.index
    )).map(({ pair }) => pair)
  }, [pairs, sortBy])
  const totalPages = Math.max(1, Math.ceil(sortedPairs.length / PAGE_SIZE))
  const pagedPairs = useMemo(() => {
    const start = page * PAGE_SIZE
    return sortedPairs.slice(start, start + PAGE_SIZE)
  }, [sortedPairs, page])
  const flipRef = useFlipList(useMemo(() => pagedPairs.map((pair, index) => String(pair.pair_id ?? pair.rank ?? index)), [pagedPairs]))

  // Stable per-result handler so the memoized cards only re-render when the
  // design result itself changes.
  const handleBowtieAnalysis = useCallback((pair) => {
    viewBowtieAnalysis(result, pair)
  }, [result])

  // Reset to page 0 after a result shrinks below the current page.
  useEffect(() => {
    if (page >= totalPages && pairs.length > 0) setPage(0)
  }, [page, totalPages, pairs.length])

  if (isLoading) {
    return (
      <Card className={cn("", className)}>
        <CardHeader>
          <CardTitle>{t("design.resultsTitle")}</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
            <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent mr-2" />
            {t("design.designing")}
          </div>
        </CardContent>
      </Card>
    )
  }

  if (error) {
    return (
      <Card className={cn("", className)}>
        <CardHeader>
          <CardTitle>{t("design.resultsTitle")}</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
            {typeof error === "string" ? error : error?.message || t("error.unknown")}
          </div>
        </CardContent>
      </Card>
    )
  }

  if (!result) {
    return (
      <Card className={cn("", className)}>
        <CardHeader>
          <CardTitle>{t("design.resultsTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          {/* Before a run exists this card is a placeholder, not a result. At
              py-12 with a 40px icon it reserved more vertical space than the
              context map above it, pushing the page's real content down. */}
          <div className="flex flex-col items-center justify-center gap-1.5 py-6 text-center">
            <HelpCircle className="h-5 w-5 text-muted-foreground/40" />
            {t("design.enterSequence")}
          </div>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card className={cn("flex flex-col", className)}>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle className="flex items-center gap-2">
          {t("design.resultsTitle")}
          {pairs.length > 0 && (
            <Badge variant="outline">{t("design.pairsFound", { count: pairs.length })}</Badge>
          )}
        </CardTitle>
        {pairs.length > 0 && (
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-1 text-xs text-muted-foreground">
              <span>{t("design.sortBy")}</span>
              <Select className="w-auto min-w-32" value={sortBy} onChange={(event) => { setSortBy(event.target.value); setPage(0) }} aria-label={t("design.sortBy")}>
                <option value="validation">{t("design.sort.validation")}</option>
                <option value="penalty">{t("design.sort.penalty")}</option>
              </Select>
            </label>
            <ExportDropdown result={result} pairs={sortedPairs} jobId={jobId} templateSequence={templateSequence} />
          </div>
        )}
      </CardHeader>
      <CardContent className="flex-1 space-y-2">
        {isSpecificityPending && (
          <div role="status" className="rounded-md border border-primary/30 bg-primary/5 px-3 py-2.5 text-sm text-foreground">
            <div className="flex items-center gap-2 font-medium"><AlertTriangle className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />{t("design.resultsWhileScreening")}</div>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{t("design.resultsWhileScreeningHint")}</p>
          </div>
        )}
        {result.specificity_report_warning && (
          <div role="alert" className="rounded-md border border-warning/40 bg-warning/10 p-3 text-xs font-medium text-warning">
            {result.specificity_report_warning.message?.[language] || result.specificity_report_warning.message?.en || t("design.specificityReportWarning")}
          </div>
        )}
        {pairs.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-8 text-center text-sm text-muted-foreground">
            <AlertTriangle className="mb-2 h-8 w-8 text-warning" />
            {result.status === "no_primers"
              ? (result.message || t("design.noPrimers"))
              : (language === "zh" ? "等待结果..." : "Waiting for results...")}
            {result.suggestions?.length > 0 && (
              <ul className="mt-3 list-disc text-left text-xs text-muted-foreground space-y-1 pl-5">
                {result.suggestions.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <>
            {result.metrics && (
              <div className="mb-3 grid grid-cols-3 gap-2 rounded-md border bg-muted/30 p-2 text-xs">
                <div>
                  <div className="text-[10px] text-muted-foreground">{t("sequence.length")}</div>
                  <div className="font-mono font-semibold">{result.metrics.sequence_length} bp</div>
                </div>
                <div>
                  <div className="text-[10px] text-muted-foreground">{t("sequence.gcContent")}</div>
                  <div className="font-mono font-semibold">
                    {result.metrics.gc_content != null ? `${Number(result.metrics.gc_content).toFixed(1)}%` : "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-muted-foreground">N / {language === "zh" ? "非法" : "Invalid"}</div>
                  <div className="font-mono font-semibold">
                    {result.metrics.n_count ?? 0} / {result.metrics.invalid_characters ?? 0}
                  </div>
                </div>
              </div>
            )}

            <div className="space-y-2">
              {pagedPairs.map((pair, pageIndex) => (
                <PrimerPairCard
                  key={pair.pair_id ?? pageIndex}
                  pair={pair}
                  index={pair.rank != null ? Number(pair.rank) - 1 : pageIndex}
                  cardRef={flipRef(String(pair.pair_id ?? pair.rank ?? pageIndex))}
                  isSelected={pair.pair_id === selectedPairId}
                  onSelect={onSelectPairId}
                  onBowtieAnalysis={handleBowtieAnalysis}
                />
              ))}
            </div>

            {pairs.length > PAGE_SIZE && (
              <div className="flex items-center justify-center gap-2 pt-3 text-xs">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  ‹
                </Button>
                <span className="text-muted-foreground">
                  {page + 1} / {totalPages}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages - 1}
                  onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                >
                  ›
                </Button>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
})
