import { describe, expect, it } from "vitest"
import { describeCandidateScreening } from "./screeningSummary"

const blast = (extra = {}) => ({
  source: "NCBI BLAST+", status: "single_amplicon", left_match_count: 1,
  right_match_count: 1, product_count: 1, specific: true, ...extra,
})

describe("BLAST-authoritative screening summary", () => {
  it("keeps Bowtie-only and missing evidence unverified", () => {
    expect(describeCandidateScreening({}).kind).toBe("not_screened")
    expect(describeCandidateScreening({ bowtie: { status: "ok", off_target_amplicon_count: 0 } }).kind).toBe("auxiliary_only")
    expect(describeCandidateScreening({ specificity: blast({ status: "queued" }) }).kind).toBe("not_screened")
  })
  it("never declares failed or truncated BLAST clean", () => {
    expect(describeCandidateScreening({ specificity: blast({ status: "failed" }) }).kind).toBe("failed")
    expect(describeCandidateScreening({ specificity: blast({ amplicons_truncated: true }) }))
      .toEqual({ kind: "incomplete", truncated: true })
    expect(describeCandidateScreening({ specificity: blast({ specific: false }) }).kind).toBe("incomplete")
  })
  it("reports BLAST off-targets, never a larger Bowtie count", () => {
    expect(describeCandidateScreening({
      specificity: blast({ product_count: 2, left_match_count: 2, right_match_count: 2, specific: false, off_target_amplicon_count: 1 }),
      bowtie: { status: "ok", off_target_amplicon_count: 50 },
    })).toEqual({ kind: "off_target_products", count: 1, truncated: false })
  })
  it("keeps a partial observation visibly truncated", () => {
    const summary = describeCandidateScreening({ specificity: blast({
      left_match_count: 100, right_match_count: 10, product_count: 3,
      left_hits_truncated: true, off_target_amplicon_count: 2, specific: false,
    }) })
    expect(summary).toMatchObject({ kind: "off_target_products", truncated: true })
  })
  it("keeps extra hits separate from additional PCR products", () => {
    expect(describeCandidateScreening({ specificity: blast({
      left_match_count: 2, left_hits: [{ mismatches: 0 }, { mismatches: 1 }],
    }) })).toEqual({ kind: "single_side_hits", left: 1, right: 0, truncated: false })
  })
  it("distinguishes local-template evidence and BLAST success", () => {
    expect(describeCandidateScreening({ specificity: { source: "Local template", status: "pass" } }).kind).toBe("local_only")
    expect(describeCandidateScreening({ specificity: blast() }).kind).toBe("no_products_in_scope")
  })
  it("does not give Bowtie power to invalidate completed BLAST", () => {
    expect(describeCandidateScreening({ specificity: blast(), validation: { checks: {
      specificity_evidence: { failed_engines: ["Bowtie 1"] },
    } } }).kind).toBe("no_products_in_scope")
    expect(describeCandidateScreening({ bowtie: { status: "ok" }, validation: { checks: {
      specificity_evidence: { failed_engines: ["NCBI BLAST+"] },
    } } }).kind).toBe("failed")
  })
})
