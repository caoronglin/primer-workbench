/**
 * Unified primer view model — pure transform from API pair to visual geometry.
 * All coordinates are 0-based half-open on the template.
 *
 * Contract:
 *   - left_interval:  [left_start, left_start + left_length)   if left exists
 *   - right_interval: [right_start - right_length + 1, right_start + 1) if right exists
 *   - probe_interval: [internal_start, internal_start + internal_length) if probe exists
 *   - amplicon_interval: [min_start, max_end) for pair mode only
 *   - status: one of "ok" | "missing_left" | "missing_right" | "probe_only" | "length_conflict" | "out_of_bounds"
 */

function number(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

export function buildPrimerViewModel(pair, { templateLength = null, templateOffset = 0 } = {}) {
  const hasLeft = pair.left_start != null && number(pair.left_length) > 0
  const hasRight = pair.right_start != null && number(pair.right_length) > 0
  const hasProbe = pair.internal_start != null && number(pair.internal_length) > 0

  const leftStart = hasLeft ? number(pair.left_start) + templateOffset : null
  const leftEnd = hasLeft ? leftStart + number(pair.left_length) : null
  const rightThreePrime = hasRight ? number(pair.right_start) + templateOffset : null
  const rightStart = hasRight ? rightThreePrime - number(pair.right_length) + 1 : null
  const rightEnd = hasRight ? rightThreePrime + 1 : null
  const probeStart = hasProbe ? number(pair.internal_start) + templateOffset : null
  const probeEnd = hasProbe ? probeStart + number(pair.internal_length) : null

  // Amplicon exists only for genuine pair mode. Single-primer and probe
  // runs must not fabricate a product bridge — their binding/probe
  // intervals still feed the view domain (A1.4).
  let ampliconStart = null
  let ampliconEnd = null
  let ampliconLength = null
  let lengthConflict = false

  if (hasLeft && hasRight) {
    ampliconStart = Math.min(leftStart, rightStart)
    ampliconEnd = Math.max(leftEnd, rightEnd)
    // Geometric length is always end-start so the drawn span and the
    // reported length cannot silently disagree (A1.1).
    ampliconLength = ampliconEnd - ampliconStart
    const reportedSize = number(pair.product_size)
    // Exact comparison: a 1 bp or 2 bp discrepancy is a conflict, never
    // tolerated implicitly. The raw reported value is preserved separately.
    if (reportedSize > 0 && reportedSize !== ampliconLength) {
      lengthConflict = true
    }
  }

  let status = "ok"
  let statusReason = null
  if (!hasLeft && !hasRight && !hasProbe) {
    status = "missing_both"
    statusReason = "No primer or probe coordinates"
  } else if (hasLeft && !hasRight && !hasProbe) {
    status = "missing_right"
  } else if (!hasLeft && hasRight && !hasProbe) {
    status = "missing_left"
  } else if (!hasLeft && !hasRight && hasProbe) {
    status = "probe_only"
  }

  if (lengthConflict) {
    status = "length_conflict"
    statusReason = `Reported product_size ${number(pair.product_size)} bp differs from computed span ${ampliconEnd - ampliconStart} bp`
  }

  if (templateLength != null) {
    const maxEnd = Math.max(leftEnd ?? 0, rightEnd ?? 0, probeEnd ?? 0)
    const minStart = Math.min(leftStart ?? Infinity, rightStart ?? Infinity, probeStart ?? Infinity)
    if (maxEnd > templateLength || minStart < 0) {
      status = "out_of_bounds"
      statusReason = `Coordinates extend outside template [0, ${templateLength})`
    }
  }

  return {
    pair_id: pair.pair_id ?? null,
    rank: pair.rank ?? null,
    hasLeft,
    hasRight,
    hasProbe,
    leftInterval: hasLeft ? { start: leftStart, end: leftEnd } : null,
    rightInterval: hasRight ? { start: rightStart, end: rightEnd } : null,
    probeInterval: hasProbe ? { start: probeStart, end: probeEnd } : null,
    ampliconInterval: ampliconStart != null ? { start: ampliconStart, end: ampliconEnd, length: ampliconLength } : null,
    leftSeq: pair.left_seq || null,
    rightSeq: pair.right_seq || null,
    probeSeq: pair.internal_seq || null,
    status,
    statusReason,
    lengthConflict,
    // Independent field: what the engine reported, even when it disagrees
    // with the drawn geometry (A1.1 — never overwrite the report).
    reportedProductSize: pair.product_size != null && Number.isFinite(Number(pair.product_size))
      ? Number(pair.product_size)
      : null,
    validationScore: pair.validation_score != null ? Number(pair.validation_score) : null,
    validationStatus: pair.validation_status || "not_screened",
    recommendationTier: pair.recommendation_tier || null,
    productSize: number(pair.product_size) || null,
  }
}

/**
 * Compute SVG domain for a list of view models.
 * Respects mode: pair shows amplicon, single shows binding, probe shows probe.
 */
export function computeViewDomain(viewModels, { templateLength, paddingRatio = 0.2, minPadding = 25 } = {}) {
  const fallbackLength = Number(templateLength)
  const safeTemplateLength = Number.isFinite(fallbackLength) && fallbackLength > 0 ? fallbackLength : 1
  if (!Array.isArray(viewModels) || viewModels.length === 0 || !safeTemplateLength) {
    return { start: 0, end: safeTemplateLength, empty: true }
  }
  const positions = viewModels.flatMap((vm) => {
    const pts = []
    if (vm.leftInterval) pts.push(vm.leftInterval.start, vm.leftInterval.end)
    if (vm.rightInterval) pts.push(vm.rightInterval.start, vm.rightInterval.end)
    if (vm.probeInterval) pts.push(vm.probeInterval.start, vm.probeInterval.end)
    if (vm.ampliconInterval) pts.push(vm.ampliconInterval.start, vm.ampliconInterval.end)
    return pts
  }).filter((value) => Number.isFinite(value))
  if (!positions.length) {
    // No valid endpoints at all (missing coordinates / all out of window):
    // return an explicit finite default domain instead of Infinity/NaN (A1.3/C02).
    return { start: 0, end: safeTemplateLength, empty: true }
  }
  const rawStart = Math.min(...positions)
  const rawEnd = Math.max(...positions)
  const span = Math.max(1, rawEnd - rawStart)
  const padding = Math.max(minPadding, Math.round(span * paddingRatio))
  const start = Math.max(0, rawStart - padding)
  const end = Math.min(safeTemplateLength, rawEnd + padding)
  return { start, end: end > start ? end : Math.min(safeTemplateLength, start + 1), empty: false }
}

/**
 * Build a view model list from raw pairs, applying template offset.
 */
export function buildPrimerViewModels(pairs, options = {}) {
  return pairs.map((pair) => buildPrimerViewModel(pair, options))
}
