const BOWTIE_WEIGHTS = {
  primer3: 0.20,
  template_match: 0.15,
  tm: 0.13,
  gc: 0.08,
  product_size: 0.08,
  thermodynamics: 0.12,
  sequence_complexity: 0.03,
  terminal_gc: 0.02,
  specificity: 0.07,
  bowtie: 0.12,
}

const GENOME_WEIGHTS = {
  primer3: 0.23,
  template_match: 0.18,
  tm: 0.14,
  gc: 0.09,
  product_size: 0.09,
  thermodynamics: 0.14,
  sequence_complexity: 0.03,
  terminal_gc: 0.02,
  specificity: 0.08,
}

const COMBINED_WEIGHTS = {
  primer3: 0.20,
  template_match: 0.15,
  tm: 0.13,
  gc: 0.08,
  product_size: 0.08,
  thermodynamics: 0.12,
  sequence_complexity: 0.03,
  terminal_gc: 0.02,
  specificity: 0.07,
  bowtie: 0.12,
}

function finiteNumber(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function clamp(value) {
  return Math.max(0, Math.min(100, finiteNumber(value)))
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
  if (report?.specific && counts.products > 0 && counts.left <= 1 && counts.right <= 1 && counts.products <= 1) return 100
  if (report?.specific && counts.products > 0) return 80
  // No complete pair is stronger evidence against a candidate than a
  // multiple-product warning, so do not leave a no-hit report near 70.
  if (!counts.left || !counts.right || !counts.products) return 20
  return Math.max(20, 70 - 10 * Math.max(counts.left - 1, counts.right - 1, counts.products - 1))
}

function bowtieSpecificityScore(report) {
  const onTarget = finiteNumber(report?.on_target_amplicon_count, 0)
  const offTarget = finiteNumber(report?.off_target_amplicon_count, 0)
  if (onTarget > 0 && offTarget === 0) return 100
  if (onTarget > 0 && offTarget > 0) return 45
  if (offTarget > 0) return 20
  if (report?.target_status === "expected_size_match") return 80
  return 50
}

function recomputeValidation(pair, report, engine) {
  const original = pair?.validation
  if (!original?.components) return pair
  const components = { ...original.components }
  const isBowtie = engine === "Bowtie 1"
  components.specificity = isBowtie ? bowtieSpecificityScore(report) : genomeSpecificityScore(report)
  if (isBowtie) components.bowtie = clamp(report?.pair_score)
  const weights = isBowtie ? BOWTIE_WEIGHTS : GENOME_WEIGHTS
  const score = Object.entries(weights).reduce((total, [key, weight]) => {
    const value = key === "specificity" || (isBowtie && key === "bowtie")
      ? components[key]
      : finiteNumber(components[key], 50)
    return total + clamp(value) * weight
  }, 0)
  const risks = original.checks?.thermo_risks || []
  const validationStatus = risks.includes("high") || score < 45
    ? "fail"
    : risks.includes("warning") || score < 70
      ? "warning"
      : "pass"
  return {
    ...pair,
    validation_score: Number(score.toFixed(2)),
    validation_status: validationStatus,
    validation: {
      ...original,
      score: Number(score.toFixed(2)),
      status: validationStatus,
      components,
      checks: {
        ...(original.checks || {}),
        specificity_evidence: {
          engine,
          score: components.specificity,
          report_status: report?.target_status || report?.status || (report?.specific ? "pass" : "warning"),
        },
      },
    },
  }
}

export function mergeSpecificityReports(pairs, result) {
  if (!Array.isArray(pairs) || !Array.isArray(result?.reports)) return pairs
  const engine = result.engine || "NCBI BLAST+"
  const reports = new Map(result.reports.map((report, index) => [String(report.pair_index ?? index), report]))
  const merged = pairs.map((pair, index) => {
    const report = reports.get(String(pair.pair_id ?? index))
    if (!report) return pair
    const next = engine === "Bowtie 1"
      ? { ...pair, bowtie: { ...(pair.bowtie || {}), scope: result.scope, ...report } }
      : {
          ...pair,
          specificity: {
            ...(pair.specificity || {}),
            source: engine,
            left_match_count: report.left_match_count ?? report.left_hits?.length ?? 0,
            right_match_count: report.right_match_count ?? report.right_hits?.length ?? 0,
            product_count: report.product_count ?? report.amplicons?.length ?? 0,
            status: report.status || (report.specific ? "pass" : "warning"),
            ...report,
          },
        }
    return recomputeValidation(next, report, engine)
  })
  return merged
    .map((pair, index) => ({ pair, index }))
    .sort((a, b) => finiteNumber(b.pair.validation_score, 0) - finiteNumber(a.pair.validation_score, 0) || a.index - b.index)
    .map(({ pair }, index) => ({ ...pair, rank: index + 1, specificity_rank: index + 1 }))
}

function recomputeCombinedValidation(pair) {
  const original = pair?.validation
  if (!original?.components) return pair
  const hasBowtie = Boolean(pair?.bowtie && typeof pair.bowtie === "object")
  const hasBlast = Boolean(pair?.specificity && typeof pair.specificity === "object")
  if (!hasBowtie && !hasBlast) return pair

  const components = { ...original.components }
  if (hasBlast) components.specificity = genomeSpecificityScore(pair.specificity)
  else if (hasBowtie) components.specificity = bowtieSpecificityScore(pair.bowtie)
  if (hasBowtie) components.bowtie = clamp(pair.bowtie?.pair_score)
  const weights = hasBowtie && hasBlast
    ? COMBINED_WEIGHTS
    : hasBowtie
      ? BOWTIE_WEIGHTS
      : GENOME_WEIGHTS
  const score = Object.entries(weights).reduce((total, [key, weight]) => total + clamp(components[key]) * weight, 0)
  const risks = original.checks?.thermo_risks || []
  const validationStatus = risks.includes("high") || score < 45
    ? "fail"
    : risks.includes("warning") || score < 70
      ? "warning"
      : "pass"
  const engines = [hasBowtie ? "Bowtie 1" : null, hasBlast ? (pair.specificity.source || "NCBI BLAST+") : null].filter(Boolean)
  const roundedScore = Number(score.toFixed(2))
  return {
    ...pair,
    validation_score: roundedScore,
    validation_status: validationStatus,
    validation: {
      ...original,
      score: roundedScore,
      status: validationStatus,
      components,
      checks: {
        ...(original.checks || {}),
        specificity_evidence: {
          engines,
          score: components.specificity,
          bowtie_score: hasBowtie ? components.bowtie : null,
          report_status: engines.join(" + "),
        },
      },
    },
  }
}

export function mergeCombinedSpecificityReports(pairs, result) {
  const results = Array.isArray(result?.results) ? result.results.filter((item) => item && Array.isArray(item.reports)) : []
  if (!results.length) return pairs
  let merged = pairs
  for (const engineResult of results) merged = mergeSpecificityReports(merged, engineResult)
  return merged
    .map((pair, index) => ({ pair: recomputeCombinedValidation(pair), index }))
    .sort((a, b) => finiteNumber(b.pair.validation_score, 0) - finiteNumber(a.pair.validation_score, 0) || a.index - b.index)
    .map(({ pair }, index) => ({ ...pair, rank: index + 1, specificity_rank: index + 1 }))
}
