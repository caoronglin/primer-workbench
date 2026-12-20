/** Honest, BLAST-authoritative candidate evidence summary for the UI. */
import { blastSpecificityScore } from "./specificityRanking"

const TRUNCATION = ["truncated", "hits_truncated", "left_hits_truncated", "right_hits_truncated",
  "amplicons_truncated", "hits_may_be_truncated", "left_hits_may_be_truncated",
  "right_hits_may_be_truncated", "amplicons_may_be_truncated"]
const INCOMPLETE = new Set(["not_screened", "unavailable", "failed", "error", "missing",
  "skipped", "cancelled", "canceled", "running", "queued", "pending"])
function truncated(report) {
  return TRUNCATION.some((key) => report?.[key] === true || report?.[key] === 1 || report?.[key] === "true")
}
function count(value) { const n = Number(value); return value == null || !Number.isFinite(n) ? 0 : Math.max(0, n) }
function extraHits(report, side) {
  const explicit = report?.[`${side}_off_target_hit_count`]
  if (explicit != null) return count(explicit)
  return (Array.isArray(report?.[`${side}_hits`]) ? report[`${side}_hits`] : [])
    .filter((hit) => Number(hit?.mismatches || 0) > 0 || Number(hit?.gaps || 0) > 0).length
}
export function describeCandidateScreening(pair) {
  const report = pair?.specificity
  const bowtie = pair?.bowtie
  const source = String(report?.source || report?.engine || "").toLowerCase()
  const evidence = pair?.validation?.checks?.specificity_evidence || {}
  const failedEngines = Array.isArray(evidence.failed_engines) ? evidence.failed_engines : []
  const isBlast = source.includes("blast")
  const isLocal = source.includes("local")
  const status = String(report?.status || "").toLowerCase()
  const wasTruncated = truncated(report) || truncated(bowtie)
  if (failedEngines.some((engine) => /blast/i.test(String(engine)))
    || (isBlast && ["failed", "error", "unavailable"].includes(status))) {
    return { kind: "failed", engines: failedEngines.length ? failedEngines : ["NCBI BLAST+"] }
  }
  if (isLocal) return { kind: "local_only" }
  if (!isBlast) return { kind: bowtie ? "auxiliary_only" : "not_screened" }
  const score = blastSpecificityScore(report)
  if (score == null || INCOMPLETE.has(status)) {
    return { kind: wasTruncated || (report.specific === false && !INCOMPLETE.has(status)) ? "incomplete" : "not_screened", truncated: wasTruncated }
  }
  const products = count(report.off_target_amplicon_count)
  if (products > 0) return { kind: "off_target_products", count: products, truncated: wasTruncated }
  const left = extraHits(report, "left")
  const right = extraHits(report, "right")
  if (left || right) return { kind: "single_side_hits", left, right, truncated: wasTruncated }
  if (wasTruncated || score === 0 || report.specific === false) return { kind: "incomplete", truncated: wasTruncated }
  return { kind: "no_products_in_scope", truncated: false }
}
