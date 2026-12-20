const GENOME_WEIGHTS = {
  primer3: 0.23, template_match: 0.18, tm: 0.14, gc: 0.09, product_size: 0.09,
  thermodynamics: 0.14, sequence_complexity: 0.03, terminal_gc: 0.02, specificity: 0.08,
}
const COMPUTATIONAL_WEIGHTS = {
  primer3: 0.23, template_match: 0.18, tm: 0.14, gc: 0.09, product_size: 0.09,
  thermodynamics: 0.14, sequence_complexity: 0.03, terminal_gc: 0.02,
}
const STATUS_BUCKET = { pass: 0, warning: 1, not_screened: 2, fail: 3 }
const RECOMMENDATION_TIER = { pass: "recommended", warning: "review", not_screened: "pending", fail: "rejected" }
export const VALIDATION_STATUSES = ["pass", "warning", "fail", "not_screened"]
function finiteNumber(value, fallback = 0) { const parsed = Number(value); return Number.isFinite(parsed) ? parsed : fallback }
function clamp(value) { return Math.max(0, Math.min(100, finiteNumber(value))) }

/** Score observed components, applying the explicit fallback to missing values. */
export function scoreComponents(components = {}, weights = {}, { fallback = null } = {}) {
  let weightedTotal = 0; let usedWeight = 0
  for (const [key, weight] of Object.entries(weights)) {
    const raw = components?.[key]
    const numeric = raw == null || raw === "" ? Number.NaN : Number(raw)
    const value = Number.isFinite(numeric) ? numeric : fallback
    const numericWeight = finiteNumber(weight, 0)
    if (value == null || numericWeight <= 0) continue
    weightedTotal += clamp(value) * numericWeight
    usedWeight += numericWeight
  }
  return usedWeight > 0 ? weightedTotal / usedWeight : null
}
function reportCounts(report) {
  return {
    left: finiteNumber(report?.left_match_count ?? report?.left_hit_count ?? report?.left_hits?.length, 0),
    right: finiteNumber(report?.right_match_count ?? report?.right_hit_count ?? report?.right_hits?.length, 0),
    products: finiteNumber(report?.product_count ?? report?.amplicons?.length, 0),
  }
}
export const INCOMPLETE_BLAST_STATUSES = new Set([
  "not_screened", "unavailable", "failed", "error", "missing", "skipped", "cancelled", "canceled", "running", "queued", "pending",
])
const TRUNCATION_FIELDS = [
  "truncated", "hits_truncated", "left_hits_truncated", "right_hits_truncated", "amplicons_truncated",
  "hits_may_be_truncated", "left_hits_may_be_truncated", "right_hits_may_be_truncated", "amplicons_may_be_truncated",
]
function isTruncated(report) {
  return TRUNCATION_FIELDS.some((key) => report?.[key] === true || report?.[key] === 1 || report?.[key] === "true")
}
export function hasBlastCounts(report) {
  return ["left_match_count", "left_hit_count", "right_match_count", "right_hit_count", "product_count"]
    .some((key) => report?.[key] != null)
    || Array.isArray(report?.left_hits) || Array.isArray(report?.right_hits) || Array.isArray(report?.amplicons)
    || Array.isArray(report?.left_sites) || Array.isArray(report?.right_sites)
}

/**
 * Per-primer hit counts to display, or `null` when the report does not carry
 * that evidence.
 *
 * The two engines that fill a pair's `specificity` use different field names —
 * whole-genome BLAST reports `left_hit_count` / `left_hits`, the local-template
 * scan reports `left_match_count` / `left_sites` — so every name has to be
 * accepted here or a real count silently reads as zero.  `null` is reserved
 * for "not screened": a report whose status is incomplete, that is explicitly
 * flagged missing, or that carries no count at all must never be coerced to 0,
 * because a clean zero is a claim the evidence does not support.
 */
export function specificityHitCounts(report) {
  if (!report || typeof report !== "object") return null
  const status = String(report.status ?? report.screening_status ?? "").trim().toLowerCase()
  if (status && INCOMPLETE_BLAST_STATUSES.has(status)) return null
  if (report.missing === true || report.not_screened === true) return null
  if (!hasBlastCounts(report)) return null
  return {
    left: finiteNumber(report.left_hit_count ?? report.left_match_count ?? report.left_hits?.length ?? report.left_sites?.length, 0),
    right: finiteNumber(report.right_hit_count ?? report.right_match_count ?? report.right_hits?.length ?? report.right_sites?.length, 0),
    offTargetLeft: finiteNumber(report.left_off_target_hit_count, 0),
    offTargetRight: finiteNumber(report.right_off_target_hit_count, 0),
  }
}
function reportClassCount(report, field, targetClass, productCount) {
  const explicit = report?.[field]
  if (explicit != null && Number.isFinite(Number(explicit))) return Math.max(0, Number(explicit))
  if (!Array.isArray(report?.amplicons) || report.amplicons.length !== productCount
    || report.amplicons.some((amplicon) => !["on_target", "off_target"].includes(amplicon?.target_class))) return null
  return report.amplicons.filter((amplicon) => amplicon.target_class === targetClass).length
}
/**
 * BLAST-only specificity ranking heuristic, not a PCR success probability.
 * Each unpaired extra binding site contributes a 0.25 penalty unit; each
 * off-target amplicon contributes 2 units. Missing, failed, or truncated
 * evidence is null.
 */
export function blastSpecificityScore(report) {
  const reportStatus = String(report?.status || "").toLowerCase()
  const screeningStatus = String(report?.specificity_status || "").toLowerCase()
  if (!report || INCOMPLETE_BLAST_STATUSES.has(reportStatus) || INCOMPLETE_BLAST_STATUSES.has(screeningStatus)
    || !hasBlastCounts(report)) return null
  const counts = reportCounts(report)
  const left = Math.max(0, counts.left)
  const right = Math.max(0, counts.right)
  const products = Math.max(0, counts.products)
  if (!left || !right || !products) return 0

  const expectedTarget = report.expected_target != null
  const onTarget = reportClassCount(report, "on_target_amplicon_count", "on_target", products)
  const explicitOffTarget = reportClassCount(report, "off_target_amplicon_count", "off_target", products)
  if (expectedTarget && onTarget == null) return null
  if (expectedTarget && onTarget > products) return null
  if (expectedTarget && explicitOffTarget != null && onTarget + explicitOffTarget !== products) return null
  if (expectedTarget && onTarget === 0) return 0
  const offTargetProducts = expectedTarget
    ? (explicitOffTarget ?? Math.max(0, products - (onTarget ?? 0)))
    : Math.max(0, products - 1)
  const unpairedExtraBindingSites = Math.max(0, left - 1 - offTargetProducts)
    + Math.max(0, right - 1 - offTargetProducts)
  const score = 100 / (1 + 2 * offTargetProducts + 0.25 * unpairedExtraBindingSites)
  // Contradictory legacy reports are unscored rather than allowed to pass.
  if (report.specific === false && score === 100) return null
  // Truncated hit/site lists can never prove a PASS, but the observed counts are
  // a lower bound on the true counts, so the score is an upper bound: once that
  // bound is already a fail the candidate is rejected with certainty instead of
  // sitting in "pending specificity verification" forever (e.g. a primer whose
  // 100 sites reached the site limit).
  if (isTruncated(report) && score >= 45) return null
  return Number(score.toFixed(2))
}
// Kept as an export alias for older callers; genome specificity now means BLAST only.
export const genomeSpecificityScore = blastSpecificityScore
function hardSpecificityFailureReasons(report, engine) {
  if (!report) return []
  const counts = reportCounts(report)
  const reasons = []
  const score = engine === "NCBI BLAST+" ? blastSpecificityScore(report) : null
  if (counts.products > 1) reasons.push("product_count_gt_one")
  if (score === 0) reasons.push("blast_no_valid_amplicon")
  else if (score != null && score < 45) {
    // A truncated hit/site list still counts as a fail once the observed sites
    // already prove non-specificity; label it so the audit explains why.
    reasons.push(isTruncated(report) ? "blast_truncated_non_specific" : "blast_specificity_below_45")
  }
  return reasons
}
function getValidationStatus(score, risks, { notScreened = false, hardFail = false } = {}) {
  if (hardFail || risks.includes("high") || (score != null && score < 45)) return "fail"
  if (notScreened) return "not_screened"
  if (risks.includes("warning") || (score != null && score < 70)) return "warning"
  return "pass"
}
function recommendationFields(status, components, verificationScore, hardFailReasons = []) {
  const computationalScore = scoreComponents(components, COMPUTATIONAL_WEIGHTS)
  const recommendationScore = verificationScore == null || computationalScore == null
    ? null
    : 0.65 * computationalScore + 0.35 * verificationScore
  const exclusionReasons = [...hardFailReasons]
  if (status === "not_screened") exclusionReasons.push("verification_incomplete")
  return {
    computational_score: computationalScore == null ? null : Number(computationalScore.toFixed(2)),
    verification_score: verificationScore == null ? null : Number(verificationScore.toFixed(2)),
    recommendation_score: recommendationScore == null ? null : Number(recommendationScore.toFixed(2)),
    recommendation_tier: RECOMMENDATION_TIER[status] || "pending",
    recommendation_eligible: status === "pass" || status === "warning",
    exclusion_reasons: [...new Set(exclusionReasons)],
  }
}
function recomputeValidation(pair, report, engine) {
  const original = pair?.validation || {}
  const components = { ...(original.components || {}) }
  const isBlast = canonicalEngine(engine) === "NCBI BLAST+"
  const existingBlastReport = canonicalEngine(pair?.specificity?.source ?? pair?.specificity?.engine) === "NCBI BLAST+"
    ? pair.specificity
    : null
  const scoringReport = isBlast ? report : existingBlastReport
  const hasReport = Boolean(scoringReport)
  const reportScore = hasReport ? blastSpecificityScore(scoringReport) : null
  components.specificity = reportScore
  delete components.bowtie
  const score = scoreComponents(components, GENOME_WEIGHTS, { fallback: reportScore == null ? null : 50 })
  const risks = original.checks?.thermo_risks || []
  const statusRisks = reportScore != null && reportScore < 70 ? [...risks, "warning"] : risks
  const hardFailReasons = hasReport ? hardSpecificityFailureReasons(scoringReport, "NCBI BLAST+") : []
  const status = getValidationStatus(score, statusRisks, {
    notScreened: !hasReport || reportScore == null,
    hardFail: hardFailReasons.length > 0,
  })
  const recommendation = recommendationFields(status, components, reportScore, hardFailReasons)
  const roundedScore = score == null ? null : Number(score.toFixed(2))
  const evidenceStatus = hasReport ? (scoringReport?.status || (scoringReport?.specific ? "pass" : "warning")) : "not_screened"
  return {
    ...pair, ...recommendation, validation_score: roundedScore, validation_status: status,
    specificity_status: status === "not_screened" ? "not_screened" : evidenceStatus,
    validation: { ...original, ...recommendation, score: roundedScore, status, components,
      checks: { ...(original.checks || {}), hard_fail: hardFailReasons.length > 0, hard_fail_reasons: hardFailReasons,
        specificity_evidence: {
          engine: "NCBI BLAST+", score: components.specificity, screened: hasReport && reportScore != null, report_status: evidenceStatus,
        },
      },
    },
  }
}
export function createSpecificityReportWarning({ engine, candidateCount, reportCount, unmatchedPairIds = [], extraReportCount = 0 }) {
  // The screening pool intentionally covers more pairs than the design returns
  // (screening_candidates >> pairs), so reportCount > candidateCount is normal.
  // Only a *returned* candidate without a report is missing evidence.
  const missingCount = unmatchedPairIds.length
  if (missingCount === 0) return null
  const matchedCount = Math.max(0, candidateCount - missingCount)
  return {
    code: "specificity_report_missing",
    engine,
    candidate_count: candidateCount,
    report_count: reportCount,
    matched_count: matchedCount,
    missing_count: missingCount,
    extra_report_count: extraReportCount,
    unmatched_pair_ids: unmatchedPairIds,
    message: {
      zh: "有 " + missingCount + " 个返回候选没有特异性报告，已标记为“未检测”（本次筛查共 " + reportCount
        + " 条报告，覆盖 " + matchedCount + " 个返回候选）。",
      en: missingCount + " returned candidate(s) have no specificity report and are marked “not screened” ("
        + reportCount + " reports cover " + matchedCount + " returned candidate(s)).",
    },
  }
}
function attachReportWarning(pairs, warning) { Object.defineProperty(pairs, "reportWarning", { value: warning, enumerable: false, configurable: true }); return pairs }
function pairKey(pair) {
  const id = pair?.pair_id ?? pair?.pair_index
  return id == null ? null : String(id)
}
function sortRankedPairs(pairs) {
  let recommendationRank = 0
  return pairs.map((pair, index) => ({ pair, index })).sort((a, b) => {
    const aStatus = a.pair.validation_status || a.pair.validation?.status || "not_screened"
    const bStatus = b.pair.validation_status || b.pair.validation?.status || "not_screened"
    return (STATUS_BUCKET[aStatus] ?? STATUS_BUCKET.not_screened) - (STATUS_BUCKET[bStatus] ?? STATUS_BUCKET.not_screened)
      || finiteNumber(b.pair.recommendation_score ?? b.pair.computational_score ?? b.pair.validation_score, -Infinity)
        - finiteNumber(a.pair.recommendation_score ?? a.pair.computational_score ?? a.pair.validation_score, -Infinity)
      || a.index - b.index
  }).map(({ pair }, index) => {
    const eligible = pair.recommendation_eligible === true
    if (eligible) recommendationRank += 1
    return { ...pair, rank: index + 1, specificity_rank: index + 1, recommendation_rank: eligible ? recommendationRank : null }
  })
}
export function mergeSpecificityReports(pairs, result) {
  if (!Array.isArray(pairs) || !Array.isArray(result?.reports)) return pairs
  const engine = result.engine || "NCBI BLAST+"; const reports = new Map()
  for (const report of result.reports) { const key = pairKey(report); if (key != null) reports.set(key, report) }
  // Reports are produced for the whole screening pool, so ids that do not match
  // a returned candidate are expected extras, not an error.
  const candidateKeys = new Set(pairs.map(pairKey).filter((key) => key != null))
  const extraReportCount = [...reports.keys()].filter((key) => !candidateKeys.has(key)).length
  const unmatchedPairIds = []
  const merged = pairs.map((pair) => {
    const key = pairKey(pair); const report = key == null ? undefined : reports.get(key)
    if (!report) {
      unmatchedPairIds.push(key ?? "<missing>")
      const next = engine === "Bowtie 1"
        ? { ...pair, bowtie: { ...(pair.bowtie || {}), scope: result.scope, status: "not_screened", missing: true } }
        : { ...pair, specificity: { ...(pair.specificity || {}), source: engine, status: "not_screened", missing: true } }
      return recomputeValidation(next, null, engine)
    }
    const next = engine === "Bowtie 1"
      ? { ...pair, bowtie: { ...(pair.bowtie || {}), scope: result.scope, ...report } }
      : { ...pair, specificity: { ...(pair.specificity || {}), source: engine,
          left_match_count: report.left_match_count ?? report.left_hits?.length ?? 0,
          right_match_count: report.right_match_count ?? report.right_hits?.length ?? 0,
          product_count: report.product_count ?? report.amplicons?.length ?? 0,
          status: report.status || (report.specific ? "pass" : "warning"), ...report } }
    return recomputeValidation(next, report, engine)
  })
  return attachReportWarning(sortRankedPairs(merged), createSpecificityReportWarning({
    engine, candidateCount: pairs.length, reportCount: result.reports.length, unmatchedPairIds, extraReportCount,
  }))
}
function canonicalEngine(name) {
  const value = String(name || "").toLowerCase()
  if (value.includes("bowtie")) return "Bowtie 1"
  if (value.includes("blast")) return "NCBI BLAST+"
  return String(name || "")
}
function recomputeCombinedValidation(pair, requiredEngines, engineStatus = {}) {
  const original = pair?.validation || {}
  const required = new Set(requiredEngines.map(canonicalEngine))
  const requiresBlast = required.has("NCBI BLAST+")
  const hasBlast = Boolean(pair?.specificity && typeof pair.specificity === "object")
  const blastScore = requiresBlast && hasBlast ? blastSpecificityScore(pair.specificity) : null
  const blastScreened = blastScore != null
  const components = { ...(original.components || {}) }
  components.specificity = blastScore
  delete components.bowtie
  const score = scoreComponents(components, GENOME_WEIGHTS, { fallback: blastScore == null ? null : 50 })
  const risks = original.checks?.thermo_risks || []
  const statusRisks = blastScore != null && blastScore < 70 ? [...risks, "warning"] : risks
  const hardFailReasons = blastScreened ? hardSpecificityFailureReasons(pair.specificity, "NCBI BLAST+") : []
  const blastEngineStatus = Object.entries(engineStatus).find(([name]) => canonicalEngine(name) === "NCBI BLAST+")?.[1]
  const failedEngines = requiresBlast && blastEngineStatus && blastEngineStatus !== "completed" ? ["NCBI BLAST+"] : []
  const blastMissing = requiresBlast && !blastScreened
  const blastReportMissing = requiresBlast && pair?.specificity?.missing === true
  const evidenceMissing = !requiresBlast || blastMissing || blastReportMissing || failedEngines.length > 0
  const unscreenedEngines = requiresBlast && !blastScreened ? ["NCBI BLAST+"] : []
  const hardFail = hardFailReasons.length > 0
  const status = getValidationStatus(score, statusRisks, { notScreened: evidenceMissing || components.specificity == null, hardFail })
  const recommendation = recommendationFields(status, components, evidenceMissing ? null : components.specificity, [
    ...hardFailReasons, ...failedEngines.map((engine) => "engine_failed:" + canonicalEngine(engine)),
  ])
  const roundedScore = score == null ? null : Number(score.toFixed(2))
  return { ...pair, ...recommendation, specificity_conflict: false,
    specificity_status: status === "not_screened" ? "not_screened" : pair.specificity_status,
    validation_score: roundedScore, validation_status: status,
    validation: { ...original, ...recommendation, score: roundedScore, status, components,
      checks: { ...(original.checks || {}), hard_fail: hardFail, hard_fail_reasons: hardFailReasons,
        specificity_evidence: { engines: requiredEngines, failed_engines: failedEngines, score: components.specificity,
          bowtie_score: null, blast_score: requiresBlast ? blastScore : null, conflict: false,
          authority: blastScreened ? "NCBI BLAST+" : null,
          unscreened_engines: unscreenedEngines,
          report_status: status === "not_screened" ? "not_screened" : "NCBI BLAST+", } },
    },
  }
}
export function mergeCombinedSpecificityReports(pairs, result) {
  const results = Array.isArray(result?.results) ? result.results.filter((item) => item && Array.isArray(item.reports)) : []
  const legacyErroredEngines = Object.keys(result?.errors || {})
  const requested = Array.isArray(result?.requested_engines) && result.requested_engines.length
    ? result.requested_engines : Array.isArray(result?.engines) && result.engines.length
      ? [...result.engines, ...legacyErroredEngines] : [...results.map((item) => item.engine), ...legacyErroredEngines]
  const requiredEngines = [...new Set(requested.map(canonicalEngine).filter(Boolean))]
  if (!requiredEngines.length) return pairs
  const resultsByEngine = new Map(results.map((item) => [canonicalEngine(item.engine), item]))
  let merged = pairs; const warnings = []
  for (const engine of requiredEngines) {
    const engineResult = resultsByEngine.get(engine) || { engine, scope: result?.scope, reports: [] }
    merged = mergeSpecificityReports(merged, engineResult)
    if (merged.reportWarning) warnings.push(merged.reportWarning)
  }
  const ranked = sortRankedPairs(merged.map((pair) => recomputeCombinedValidation(pair, requiredEngines, result?.engine_status || {})))
  const warning = warnings.length === 0 ? null : {
    code: "specificity_report_missing",
    engine: warnings.map((item) => item.engine).join(" + "), candidate_count: pairs.length,
    report_count: warnings.reduce((total, item) => total + item.report_count, 0),
    matched_count: warnings.reduce((total, item) => total + item.matched_count, 0),
    missing_count: warnings.reduce((total, item) => total + item.missing_count, 0),
    extra_report_count: warnings.reduce((total, item) => total + item.extra_report_count, 0),
    warnings, message: warnings.map((item) => item.message),
  }
  return attachReportWarning(ranked, warning)
}
