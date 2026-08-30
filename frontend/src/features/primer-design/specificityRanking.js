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
function hasHardSpecificityFailure(report, engine) {
  return hardSpecificityFailureReasons(report, engine).length > 0
}
function getValidationStatus(score, risks, { notScreened = false, hardFail = false } = {}) {
  if (hardFail || risks.includes("high") || (score != null && score < 45)) return "fail"
  if (notScreened) return "not_screened"
  if (risks.includes("warning") || (score != null && score < 70)) return "warning"
  return "pass"
}
function recomputeValidation(pair, report, engine) {
  const original = pair?.validation || {}
  const components = { ...(original.components || {}) }
  const isBowtie = engine === "Bowtie 1"
  const hasReport = Boolean(report)
  const reportScore = hasReport ? (isBowtie ? bowtieSpecificityScore(report) : genomeSpecificityScore(report)) : null
  components.specificity = reportScore
  if (isBowtie) components.bowtie = hasReport && report?.pair_score != null ? clamp(report.pair_score) : null
  const weights = isBowtie ? BOWTIE_WEIGHTS : GENOME_WEIGHTS
  const score = scoreComponents(components, weights, { fallback: reportScore == null ? null : 50 })
  const risks = original.checks?.thermo_risks || []
  const status = getValidationStatus(score, risks, {
    notScreened: !hasReport || reportScore == null,
    hardFail: hasReport && hasHardSpecificityFailure(report, engine),
  })
  const roundedScore = score == null ? null : Number(score.toFixed(2))
  const evidenceStatus = hasReport ? (report?.target_status || report?.status || (report?.specific ? "pass" : "warning")) : "not_screened"
  return {
    ...pair, validation_score: roundedScore, validation_status: status,
    specificity_status: status === "not_screened" ? "not_screened" : (hasReport ? (report?.status || (report?.specific ? "pass" : "warning")) : "not_screened"),
    validation: { ...original, score: roundedScore, status, components,
      checks: { ...(original.checks || {}), specificity_evidence: {
        engine, score: components.specificity, screened: hasReport && reportScore != null, report_status: evidenceStatus,
      } },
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
      en: "Specificity report count (" + reportCount + ") does not match candidate count (" + candidateCount + "); candidates without a report are marked “not screened”.",
    } : {
      zh: "特异性报告的 pair_id 与候选不匹配；未匹配候选标记为“未检测”。",
      en: "Specificity report pair_id values do not match candidates; unmatched candidates are marked “not screened”.",
    },
  }
}
function attachReportWarning(pairs, warning) { Object.defineProperty(pairs, "reportWarning", { value: warning, enumerable: false, configurable: true }); return pairs }
function pairKey(pair) { return pair?.pair_id == null ? null : String(pair.pair_id) }
function sortRankedPairs(pairs) {
  return pairs.map((pair, index) => ({ pair, index })).sort((a, b) => {
    const aStatus = a.pair.validation_status || a.pair.validation?.status
    const bStatus = b.pair.validation_status || b.pair.validation?.status
    return (aStatus === "not_screened" ? 1 : 0) - (bStatus === "not_screened" ? 1 : 0)
      || finiteNumber(b.pair.validation_score, -Infinity) - finiteNumber(a.pair.validation_score, -Infinity) || a.index - b.index
  }).map(({ pair }, index) => ({ ...pair, rank: index + 1, specificity_rank: index + 1 }))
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
        ? { ...pair, bowtie: { ...(pair.bowtie || {}), scope: result.scope, status: "not_screened" } }
        : { ...pair, specificity: { ...(pair.specificity || {}), source: engine, status: "not_screened" } }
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
function recomputeCombinedValidation(pair) {
  const original = pair?.validation || {}
  const hasBowtie = Boolean(pair?.bowtie && typeof pair.bowtie === "object")
  const hasBlast = Boolean(pair?.specificity && typeof pair.specificity === "object")
  if (!hasBowtie && !hasBlast) return pair
  const bowtieScreened = hasBowtie && pair.bowtie.status !== "not_screened"
  const blastScreened = hasBlast && pair.specificity.status !== "not_screened"
  const components = { ...(original.components || {}) }
  const bowtieScore = bowtieScreened ? bowtieSpecificityScore(pair.bowtie) : null
  const blastScore = blastScreened ? genomeSpecificityScore(pair.specificity) : null
  const hasBothScores = bowtieScore != null && blastScore != null
  const conflict = hasBothScores && Math.abs(bowtieScore - blastScore) >= 30
  components.specificity = hasBothScores ? Math.min(bowtieScore, blastScore) : (blastScore ?? bowtieScore)
  if (hasBowtie) components.bowtie = bowtieScreened && pair.bowtie?.pair_score != null ? clamp(pair.bowtie.pair_score) : null
  const weights = hasBowtie && hasBlast ? COMBINED_WEIGHTS : hasBowtie ? BOWTIE_WEIGHTS : GENOME_WEIGHTS
  const score = scoreComponents(components, weights, { fallback: components.specificity == null ? null : 50 })
  const risks = original.checks?.thermo_risks || []
  const hardFailReasons = [
    ...(bowtieScreened ? hardSpecificityFailureReasons(pair.bowtie, "Bowtie 1") : []),
    ...(blastScreened ? hardSpecificityFailureReasons(pair.specificity, "NCBI BLAST+") : []),
  ]
  const hardFail = hardFailReasons.length > 0
  const evidenceMissing = (hasBowtie && (!bowtieScreened || bowtieScore == null))
    || (hasBlast && (!blastScreened || blastScore == null))
  const status = getValidationStatus(score, risks, { notScreened: evidenceMissing || components.specificity == null, hardFail })
  const engines = [hasBowtie ? "Bowtie 1" : null, hasBlast ? (pair.specificity.source || "NCBI BLAST+") : null].filter(Boolean)
  const roundedScore = score == null ? null : Number(score.toFixed(2))
  return { ...pair, specificity_conflict: conflict, specificity_status: status === "not_screened" ? "not_screened" : pair.specificity_status, validation_score: roundedScore, validation_status: status,
    validation: { ...original, score: roundedScore, status, components,
      checks: { ...(original.checks || {}), hard_fail: hardFail, hard_fail_reasons: hardFailReasons,
        specificity_evidence: { engines, score: components.specificity,
          bowtie_score: hasBowtie ? bowtieScore : null, blast_score: hasBlast ? blastScore : null, conflict,
          report_status: status === "not_screened" ? "not_screened" : engines.join(" + "), } },
    },
  }
}
export function mergeCombinedSpecificityReports(pairs, result) {
  const results = Array.isArray(result?.results) ? result.results.filter((item) => item && Array.isArray(item.reports)) : []
  if (!results.length) return pairs
  let merged = pairs; const warnings = []
  for (const engineResult of results) { merged = mergeSpecificityReports(merged, engineResult); if (merged.reportWarning) warnings.push(merged.reportWarning) }
  const ranked = sortRankedPairs(merged.map((pair) => recomputeCombinedValidation(pair)))
  const warning = warnings.length === 0 ? null : {
    code: warnings.some((item) => item.code === "specificity_report_count_mismatch") ? "specificity_report_count_mismatch" : "specificity_report_key_mismatch",
    engine: warnings.map((item) => item.engine).join(" + "), candidate_count: pairs.length,
    report_count: warnings.reduce((total, item) => total + item.report_count, 0), warnings, message: warnings.map((item) => item.message),
  }
  return attachReportWarning(ranked, warning)
}
