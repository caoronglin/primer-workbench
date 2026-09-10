import { describe, expect, it } from "vitest"
import { describeCandidateScreening } from "./screeningSummary"

describe("describeCandidateScreening", () => {
  it("reports not_screened when no engine report is attached", () => {
    expect(describeCandidateScreening({ pair_id: 0 })).toEqual({ kind: "not_screened" })
    // A placeholder report without a status is still "not screened", never a pass.
    expect(describeCandidateScreening({ bowtie: { left_hits: [] } })).toEqual({ kind: "not_screened" })
  })

  it("surfaces failed engines instead of a clean pass", () => {
    const result = describeCandidateScreening({
      bowtie: { status: "ok" },
      validation: { checks: { specificity_evidence: { failed_engines: ["blast", "bowtie"] } } },
    })
    expect(result).toEqual({ kind: "failed", engines: ["blast", "bowtie"] })
  })

  it("uses the larger amplicon-level off-target count and flags truncation", () => {
    const result = describeCandidateScreening({
      bowtie: { status: "ok", off_target_amplicon_count: 2, left_hits_truncated: true },
      specificity: { status: "ok", off_target_amplicon_count: 3 },
    })
    expect(result).toEqual({ kind: "off_target_products", count: 3, truncated: true })
  })

  it("distinguishes single-primer extra hits from product-level evidence", () => {
    const result = describeCandidateScreening({
      bowtie: {
        status: "ok",
        off_target_amplicon_count: 0,
        left_hits: [{ mismatches: 0 }, { mismatches: 2 }],
        right_hits: [{ mismatches: 1, gaps: 1 }],
      },
    })
    expect(result).toEqual({ kind: "single_side_hits", left: 1, right: 1, truncated: false })
  })

  it("prefers explicit per-side counts over hit lists", () => {
    const result = describeCandidateScreening({
      bowtie: { status: "ok", left_off_target_hit_count: 4, right_off_target_hit_count: 0 },
    })
    expect(result).toEqual({ kind: "single_side_hits", left: 4, right: 0, truncated: false })
  })

  it("scopes a clean result to the screened range instead of claiming absolute specificity", () => {
    expect(describeCandidateScreening({ bowtie: { status: "ok", off_target_amplicon_count: 0 } }))
      .toEqual({ kind: "no_products_in_scope", truncated: false })
  })
})
