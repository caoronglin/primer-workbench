/**
 * Candidate screening summary (2026-09-10 design §4).
 *
 * Produces the always-visible second summary line for a candidate: factual
 * off-target counts or the honest screening state. Never invents success
 * rates; never maps "not screened / failed / truncated" onto a green pass.
 *
 * Evidence sources (already merged onto the pair by specificityRanking.js):
 * - pair.bowtie     Bowtie 1 whole-genome report: status, target_status,
 *                   off_target_amplicon_count, per-side off-target hit
 *                   counts / hit lists, truncation flags.
 * - pair.specificity BLAST/local report: status, product_count,
 *                   off_target_amplicon_count.
 * - pair.validation.checks.specificity_evidence.failed_engines
 * - pair.validation_status ("pass"/"warning"/"fail"/"not_screened")
 */

function sideOffTargetHits(report, side) {
  const explicit = report?.[`${side}_off_target_hit_count`]
  if (explicit != null && Number.isFinite(Number(explicit))) return Math.max(0, Number(explicit) || 0)
  const hits = Array.isArray(report?.[`${side}_hits`]) ? report[`${side}_hits`] : []
  // Off-target single-side hits: mismatches or gaps beyond the on-target site.
  return hits.filter((hit) => Number(hit?.mismatches || 0) > 0 || Number(hit?.gaps || 0) > 0).length
}

function isScreened(report) {
  return Boolean(report) && report.status != null && report.status !== "not_screened"
}

function reportTruncated(pair) {
  const bowtie = pair?.bowtie || {}
  return Boolean(
    bowtie.amplicons_truncated || bowtie.left_hits_truncated || bowtie.right_hits_truncated,
  )
}

export function describeCandidateScreening(pair) {
  const bowtie = pair?.bowtie || null
  const blast = pair?.specificity || null
  const evidence = pair?.validation?.checks?.specificity_evidence || {}
  const failedEngines = Array.isArray(evidence.failed_engines) ? evidence.failed_engines : []

  if (failedEngines.length > 0) {
    return { kind: "failed", engines: failedEngines }
  }

  const bowtieProducts = Number(bowtie?.off_target_amplicon_count || 0)
  const blastProducts = Number(blast?.off_target_amplicon_count || 0)
  const products = Math.max(bowtieProducts, blastProducts)
  const screened = isScreened(bowtie) || isScreened(blast)

  if (screened && products > 0) {
    return {
      kind: "off_target_products",
      count: products,
      truncated: reportTruncated(pair),
    }
  }

  const leftHits = Math.max(sideOffTargetHits(bowtie, "left"), 0)
  const rightHits = Math.max(sideOffTargetHits(bowtie, "right"), 0)
  if (screened && (leftHits > 0 || rightHits > 0)) {
    return { kind: "single_side_hits", left: leftHits, right: rightHits, truncated: reportTruncated(pair) }
  }

  if (screened) {
    // Completed screen with no off-target products and no extra single-side
    // hits. Wording stays scoped — never "absolutely specific".
    return { kind: "no_products_in_scope", truncated: reportTruncated(pair) }
  }

  return { kind: "not_screened" }
}
