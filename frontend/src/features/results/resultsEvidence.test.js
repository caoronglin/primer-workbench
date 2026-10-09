import { describe, expect, it } from "vitest"
import { previewUnverifiedPairs } from "./resultsEvidence"
describe("pending genome screening UI", () => {
  it("keeps design values but strips unverified recommendations", () => {
    const original = [{ pair_id: 4, quality_score: 93, validation_score: 97,
      validation_status: "pass", recommendation_tier: "recommended",
      specificity: { source: "NCBI BLAST+", status: "single_amplicon" } }]
    const projected = previewUnverifiedPairs(original, true)
    expect(projected[0]).toMatchObject({ pair_id: 4, quality_score: 93,
      validation_status: "not_screened", recommendation_tier: "pending",
      recommendation_eligible: false, validation_score: null, specificity: null })
    expect(original[0].validation_status).toBe("pass")
  })
  it("returns original data after screening", () => {
    const original = [{ pair_id: 1 }]
    expect(previewUnverifiedPairs(original, false)).toBe(original)
  })
})
