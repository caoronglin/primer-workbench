/** Display-only projection: never persist preliminary candidates as verified. */
export function previewUnverifiedPairs(pairs, pending) {
  if (!pending) return pairs
  return pairs.map((pair) => ({
    ...pair, validation_status: "not_screened", specificity_status: "not_screened",
    validation_score: null, verification_score: null, recommendation_score: null,
    recommendation_eligible: false, recommendation_tier: "pending", specificity: null,
    validation: { ...(pair.validation || {}), status: "not_screened" },
  }))
}
