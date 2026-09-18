const BOWTIE_WEIGHTS = {
  primer3: 0.20, template_match: 0.15, tm: 0.13, gc: 0.08, product_size: 0.08,
  thermodynamics: 0.12, sequence_complexity: 0.03, terminal_gc: 0.02, specificity: 0.07, bowtie: 0.12,
}
const GENOME_WEIGHTS = {
  primer3: 0.23, template_match: 0.18, tm: 0.14, gc: 0.09, product_size: 0.09,
  thermodynamics: 0.14, sequence_complexity: 0.03, terminal_gc: 0.02, specificity: 0.08,
}
const COMBINED_WEIGHTS = {
  primer3: 0.20, template_match: 0.15, tm: 0.13, gc: 0.08, product_size: 0.08,
  thermodynamics: 0.12, sequence_complexity: 0.03, terminal_gc: 0.02, specificity: 0.07, bowtie: 0.12,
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
    left: finiteNumber(report?.left_match_count ?? report?.left_hits?.length, 0),
    right: finiteNumber(report?.right_match_count ?? report?.right_hits?.length, 0),
    products: finiteNumber(report?.product_count ?? report?.amplicons?.length, 0),
  }
}
export function genomeSpecificityScore(report) {
  const counts = reportCounts(report)
  if (!report || report.status === "not_screened" || report.specificity_status === "not_screened") return null
  if (!report.status && !report.specific && !report.target_status && !counts.left && !counts.right && !counts.products) return null
  if (report?.specific && counts.products > 0 && counts.left <= 1 && counts.right <= 1 && counts.products <= 1) return 100
  if (report?.specific && counts.products > 0) return 80
  if (!counts.left || !counts.right || !counts.products) return 20
  return Math.max(20, 70 - 10 * Math.max(counts.left - 1, counts.right - 1, counts.products - 1))
}
export function bowtieSpecificityScore(report) {
  if (!report || report.status === "not_screened" || report.specificity_status === "not_screened") return null
  const onTarget = finiteNumber(report?.on_target_amplicon_count, 0)
  const offTarget = finiteNumber(report?.off_target_amplicon_count, 0)
  if (onTarget > 0 && offTarget === 0) return 100
  if (onTarget > 0 && offTarget > 0) return 45
  if (offTarget > 0) return 20
  if (report?.target_status === "expected_size_match") return 80
  if (!report?.target_status || report.target_status === "unclassified") return null
  return 50
}
function hardSpecificityFailureReasons(report, engine) {
  if (!report) return []
  const counts = reportCounts(report)
  const reasons = []
  if (counts.products > 1) reasons.push("product_count_gt_one")
  if (engine === "Bowtie 1" && report.target_status === "off_target_only") reasons.push("off_target_only")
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
  const isBowtie = engine === "Bowtie 1"
  const hasReport = Boolean(report)
  const reportScore = hasReport ? (isBowtie ? bowtieSpecificityScore(report) : genomeSpecificityScore(report)) : null
  components.specificity = reportScore
  if (isBowtie) components.bowtie = reportScore != null && report?.pair_score != null ? clamp(report.pair_score) : null
  const weights = isBowtie ? BOWTIE_WEIGHTS : GENOME_WEIGHTS
  const score = scoreComponents(components, weights, { fallback: reportScore == null ? null : 50 })
  const risks = original.checks?.thermo_risks || []
  const hardFailReasons = hasReport ? hardSpecificityFailureReasons(report, engine) : []
  const status = getValidationStatus(score, risks, {
    notScreened: !hasReport || reportScore == null,
    hardFail: hardFailReasons.length > 0,
  })
  const recommendation = recommendationFields(status, components, reportScore, hardFailReasons)
  const roundedScore = score == null ? null : Number(score.toFixed(2))
  const evidenceStatus = hasReport ? (report?.target_status || report?.status || (report?.specific ? "pass" : "warning")) : "not_screened"
  return {
    ...pair, ...recommendation, validation_score: roundedScore, validation_status: status,
    specificity_status: status === "not_screened" ? "not_screened" : (hasReport ? (report?.status || (report?.specific ? "pass" : "warning")) : "not_screened"),
    validation: { ...original, ...recommendation, score: roundedScore, status, components,
      checks: { ...(original.checks || {}), hard_fail: hardFailReasons.length > 0, hard_fail_reasons: hardFailReasons,
        specificity_evidence: {
          engine, score: components.specificity, screened: hasReport && reportScore != null, report_status: evidenceStatus,
        },
      },
    },
  }
}
export function createSpecificityReportWarning({ engine, candidateCount, reportCount, unmatchedPairIds = [] }) {
  const countMismatch = candidateCount !== reportCount
  if (!countMismatch && unmatchedPairIds.length === 0) return null
  return {
    code: countMismatch ? "specificity_report_count_mismatch" : "specificity_report_key_mismatch",
    engine, candidate_count: candidateCount, report_count: reportCount, unmatched_pair_ids: unmatchedPairIds,
    message: countMismatch ? {
      zh: "特异性报告数量（" + reportCount + "）与候选数量（" + candidateCount + "）不一致；缺少报告的候选标记为“未检测”。",
      en: "Specificity reports cover " + reportCount + " of " + candidateCount + " candidates; candidates without a report are marked “not screened”.",
    } : {
      zh: "部分特异性报告的 pair_id 无法关联候选；未关联候选标记为“未检测”。",
      en: "Some specificity report pair_id values cannot be associated with candidates; unassociated candidates are marked “not screened”.",
    },
  }
}
function attachReportWarning(pairs, warning) { Object.defineProperty(pairs, "reportWarning", { value: warning, enumerable: false, configurable: true }); return pairs }
function pairKey(pair) { return pair?.pair_id == null ? null : String(pair.pair_id) }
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
    engine, candidateCount: pairs.length, reportCount: result.reports.length, unmatchedPairIds,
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
  const requiresBowtie = required.has("Bowtie 1")
  const requiresBlast = required.has("NCBI BLAST+")
  const hasBowtie = Boolean(pair?.bowtie && typeof pair.bowtie === "object")
  const hasBlast = Boolean(pair?.specificity && typeof pair.specificity === "object")
  const bowtieScreened = hasBowtie && pair.bowtie.status !== "not_screened"
  const blastScreened = hasBlast && pair.specificity.status !== "not_screened"
  const components = { ...(original.components || {}) }
  const bowtieScore = bowtieScreened ? bowtieSpecificityScore(pair.bowtie) : null
  const blastScore = blastScreened ? genomeSpecificityScore(pair.specificity) : null
  const hasBothScores = bowtieScore != null && blastScore != null
  const conflict = hasBothScores && Math.abs(bowtieScore - blastScore) >= 30
  // Owner decision (2026-09-17): NCBI BLAST+ is authoritative for the combined
  // verdict because it is the gapped aligner. When BLAST screened the pair its
  // score governs; Bowtie's disagreeing score is kept as visible conflict
  // evidence instead of being merged conservatively.
  const blastAuthoritative = requiresBlast && blastScore != null
  const requiredScores = [requiresBowtie ? bowtieScore : null, requiresBlast ? blastScore : null].filter((score) => score != null)
  components.specificity = blastAuthoritative ? blastScore : requiredScores.length ? Math.min(...requiredScores) : null
  if (requiresBowtie) components.bowtie = bowtieScore != null && pair.bowtie?.pair_score != null ? clamp(pair.bowtie.pair_score) : null
  const weights = requiresBowtie && requiresBlast ? COMBINED_WEIGHTS : requiresBowtie ? BOWTIE_WEIGHTS : GENOME_WEIGHTS
  const score = scoreComponents(components, weights, { fallback: components.specificity == null ? null : 50 })
  const risks = original.checks?.thermo_risks || []
  const hardFailReasons = [
    ...(bowtieScreened ? hardSpecificityFailureReasons(pair.bowtie, "Bowtie 1") : []),
    ...(blastScreened ? hardSpecificityFailureReasons(pair.specificity, "NCBI BLAST+") : []),
  ]
  const failedEngines = requiredEngines.filter((engine) => {
    const status = Object.entries(engineStatus).find(([name]) => canonicalEngine(name) === canonicalEngine(engine))?.[1]
    return status && status !== "completed"
  })
  const bowtieMissing = requiresBowtie && (!bowtieScreened || bowtieScore == null)
  const blastMissing = requiresBlast && (!blastScreened || blastScore == null)
  // A report that never arrived stays not_screened: missing evidence must not
  // become a screened verdict. An engine that ran but could not classify the
  // target (for example the ungapped Bowtie scan over an indel site) yields to
  // the authoritative BLAST verdict, and the gap is disclosed below.
  const bowtieReportMissing = requiresBowtie && pair?.bowtie?.missing === true
  const blastReportMissing = requiresBlast && pair?.specificity?.missing === true
  const evidenceMissing = blastMissing || blastReportMissing || bowtieReportMissing || failedEngines.length > 0
    || (bowtieMissing && !blastAuthoritative)
  const unscreenedEngines = [
    requiresBowtie && !bowtieScreened ? "Bowtie 1" : null,
    requiresBlast && !blastScreened ? "NCBI BLAST+" : null,
  ].filter(Boolean)
  const hardFail = hardFailReasons.length > 0
  const status = getValidationStatus(score, risks, { notScreened: evidenceMissing || components.specificity == null, hardFail })
  const recommendation = recommendationFields(status, components, evidenceMissing ? null : components.specificity, [
    ...hardFailReasons, ...failedEngines.map((engine) => "engine_failed:" + canonicalEngine(engine)),
  ])
  const roundedScore = score == null ? null : Number(score.toFixed(2))
  return { ...pair, ...recommendation, specificity_conflict: conflict,
    specificity_status: status === "not_screened" ? "not_screened" : pair.specificity_status,
    validation_score: roundedScore, validation_status: status,
    validation: { ...original, ...recommendation, score: roundedScore, status, components,
      checks: { ...(original.checks || {}), hard_fail: hardFail, hard_fail_reasons: hardFailReasons,
        specificity_evidence: { engines: requiredEngines, failed_engines: failedEngines, score: components.specificity,
          bowtie_score: requiresBowtie ? bowtieScore : null, blast_score: requiresBlast ? blastScore : null, conflict,
          authority: blastAuthoritative ? "NCBI BLAST+" : null,
          unscreened_engines: unscreenedEngines,
          report_status: status === "not_screened" ? "not_screened" : requiredEngines.join(" + "), } },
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
    code: warnings.some((item) => item.code === "specificity_report_count_mismatch") ? "specificity_report_count_mismatch" : "specificity_report_key_mismatch",
    engine: warnings.map((item) => item.engine).join(" + "), candidate_count: pairs.length,
    report_count: warnings.reduce((total, item) => total + item.report_count, 0), warnings, message: warnings.map((item) => item.message),
  }
  return attachReportWarning(ranked, warning)
}
