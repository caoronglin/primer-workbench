import { describe, expect, it } from "vitest"
import { buildPrimerViewModel, computeViewDomain, buildPrimerViewModels } from "./primerViewModel"

describe("buildPrimerViewModel", () => {
  it("N01/T01: normal pair with consistent coordinates", () => {
    const vm = buildPrimerViewModel({
      pair_id: 0,
      left_start: 100,
      left_length: 20,
      right_start: 280,
      right_length: 20,
      product_size: 181,
    })
    expect(vm.hasLeft).toBe(true)
    expect(vm.hasRight).toBe(true)
    expect(vm.leftInterval).toEqual({ start: 100, end: 120 })
    expect(vm.rightInterval).toEqual({ start: 261, end: 281 })
    // Geometric length is always end-start
    expect(vm.ampliconInterval.start).toBe(100)
    expect(vm.ampliconInterval.end).toBe(281)
    expect(vm.ampliconInterval.length).toBe(vm.ampliconInterval.end - vm.ampliconInterval.start)
    expect(vm.ampliconInterval.length).toBe(181)
    expect(vm.reportedProductSize).toBe(181)
    expect(vm.status).toBe("ok")
    expect(vm.lengthConflict).toBe(false)
  })

  it("T01: 1 bp report discrepancy is a conflict (no implicit tolerance)", () => {
    // Geometry: left [100,120), right [261,281), product [100,281) = 181 bp.
    // Report says 182 — exactly 1 bp off — must be flagged, never tolerated.
    const vm = buildPrimerViewModel({
      pair_id: 0,
      left_start: 100,
      left_length: 20,
      right_start: 280,
      right_length: 20,
      product_size: 182,
    })
    expect(vm.ampliconInterval).toEqual({ start: 100, end: 281, length: 181 })
    expect(vm.lengthConflict).toBe(true)
    expect(vm.status).toBe("length_conflict")
    expect(vm.reportedProductSize).toBe(182)
  })

  it("T01: 2 bp report discrepancy is a conflict; report value preserved", () => {
    const vm = buildPrimerViewModel({
      pair_id: 0,
      left_start: 100,
      left_length: 20,
      right_start: 280,
      right_length: 20,
      product_size: 183,
    })
    expect(vm.lengthConflict).toBe(true)
    expect(vm.status).toBe("length_conflict")
    // Drawn geometry stays 181 bp — never stretched to the report value.
    expect(vm.ampliconInterval.length).toBe(181)
    expect(vm.reportedProductSize).toBe(183)
    expect(vm.statusReason).toContain("183")
  })

  it("N02: pair with product_size conflict keeps geometric length", () => {
    const vm = buildPrimerViewModel({
      pair_id: 0,
      left_start: 100,
      left_length: 20,
      right_start: 280,
      right_length: 20,
      product_size: 200,
    })
    expect(vm.status).toBe("length_conflict")
    expect(vm.lengthConflict).toBe(true)
    expect(vm.statusReason).toContain("200")
    // Geometry is the template span, not the reported number (A1.1).
    expect(vm.ampliconInterval.length).toBe(181)
    expect(vm.ampliconInterval.length).toBe(vm.ampliconInterval.end - vm.ampliconInterval.start)
    expect(vm.reportedProductSize).toBe(200)
  })

  it("T04: left-only has binding interval and no fabricated amplicon", () => {
    const vm = buildPrimerViewModel({
      pair_id: 3,
      left_start: 100,
      left_length: 20,
    })
    expect(vm.hasLeft).toBe(true)
    expect(vm.hasRight).toBe(false)
    expect(vm.leftInterval).toEqual({ start: 100, end: 120 })
    // A1.4: single-primer runs must not fabricate a product bridge.
    expect(vm.ampliconInterval).toBeNull()
    expect(vm.status).toBe("missing_right")
  })

  it("N03/T04: right-only primer keeps binding interval, no amplicon", () => {
    const vm = buildPrimerViewModel({
      pair_id: 1,
      right_start: 280,
      right_length: 20,
    })
    expect(vm.hasLeft).toBe(false)
    expect(vm.hasRight).toBe(true)
    expect(vm.hasProbe).toBe(false)
    expect(vm.leftInterval).toBeNull()
    expect(vm.rightInterval).toEqual({ start: 261, end: 281 })
    expect(vm.ampliconInterval).toBeNull()
    expect(vm.status).toBe("missing_left")
  })

  it("N04/T04: probe-only keeps probe interval, no amplicon, no F/R", () => {
    const vm = buildPrimerViewModel({
      pair_id: 2,
      internal_start: 150,
      internal_length: 25,
    })
    expect(vm.hasLeft).toBe(false)
    expect(vm.hasRight).toBe(false)
    expect(vm.hasProbe).toBe(true)
    expect(vm.probeInterval).toEqual({ start: 150, end: 175 })
    expect(vm.ampliconInterval).toBeNull()
    expect(vm.status).toBe("probe_only")
  })

  it("detects out of bounds", () => {
    const vm = buildPrimerViewModel(
      { left_start: 100, left_length: 20, right_start: 1000, right_length: 20 },
      { templateLength: 500 },
    )
    expect(vm.status).toBe("out_of_bounds")
  })

  it("handles null pair_id", () => {
    const vm = buildPrimerViewModel({ left_start: 0, left_length: 10 })
    expect(vm.pair_id).toBeNull()
    expect(vm.status).toBe("missing_right")
  })

  it("handles template offset", () => {
    const vm = buildPrimerViewModel(
      { left_start: 100, left_length: 20 },
      { templateOffset: 1000 },
    )
    expect(vm.leftInterval).toEqual({ start: 1100, end: 1120 })
  })

  it("treats missing coordinates as not having that end", () => {
    const vm = buildPrimerViewModel({ left_start: 100, left_length: 0, right_start: 200, right_length: 0 })
    expect(vm.hasLeft).toBe(false)
    expect(vm.hasRight).toBe(false)
    expect(vm.status).toBe("missing_both")
  })

  it("T02: non-finite coordinates never produce non-finite intervals", () => {
    const vm = buildPrimerViewModel({
      left_start: Number.POSITIVE_INFINITY,
      left_length: 20,
      right_start: 280,
      right_length: Number.NaN,
    })
    // Infinity start with length 20 → hasLeft true but interval values must
    // not leak non-finite numbers into consumers.
    if (vm.leftInterval) {
      expect(Number.isFinite(vm.leftInterval.start)).toBe(true)
      expect(Number.isFinite(vm.leftInterval.end)).toBe(true)
    }
    expect(vm.rightInterval).toBeNull()
  })
})

describe("computeViewDomain", () => {
  it("covers all intervals for a pair", () => {
    const vms = [buildPrimerViewModel({ left_start: 100, left_length: 20, right_start: 280, right_length: 20 })]
    const domain = computeViewDomain(vms, { templateLength: 1000 })
    expect(domain.start).toBeLessThanOrEqual(100)
    expect(domain.end).toBeGreaterThanOrEqual(281)
    expect(Number.isFinite(domain.start)).toBe(true)
    expect(Number.isFinite(domain.end)).toBe(true)
    expect(domain.empty).toBe(false)
  })

  it("T02: domain is finite even when a view model has no valid endpoints", () => {
    // Repro from closeout plan C02: vm built from a pair with no coordinates.
    const vm = buildPrimerViewModel({ pair_id: 1 })
    const domain = computeViewDomain([vm], { templateLength: 1000 })
    expect(Number.isFinite(domain.start)).toBe(true)
    expect(Number.isFinite(domain.end)).toBe(true)
    expect(domain.end).toBeGreaterThan(domain.start)
    expect(domain.start).toBeGreaterThanOrEqual(0)
    expect(domain.empty).toBe(true)
  })

  it("T02: non-finite interval values are filtered out of the domain", () => {
    const broken = { leftInterval: { start: Infinity, end: Infinity }, rightInterval: null, probeInterval: null, ampliconInterval: null }
    const domain = computeViewDomain([broken], { templateLength: 1000 })
    expect(Number.isFinite(domain.start)).toBe(true)
    expect(Number.isFinite(domain.end)).toBe(true)
    expect(domain.start).toBe(0)
    expect(domain.end).toBe(1000)
  })

  it("covers probe-only without assuming 0", () => {
    const vms = [buildPrimerViewModel({ internal_start: 400, internal_length: 25 })]
    const domain = computeViewDomain(vms, { templateLength: 1000 })
    expect(domain.start).toBeLessThanOrEqual(400)
    expect(domain.end).toBeGreaterThanOrEqual(425)
    expect(domain.start).toBeGreaterThanOrEqual(0)
  })

  it("falls back to explicit finite template domain for empty list", () => {
    expect(computeViewDomain([], { templateLength: 500 })).toEqual({ start: 0, end: 500, empty: true })
  })

  it("falls back to explicit finite domain for non-finite template length", () => {
    const domain = computeViewDomain([], { templateLength: Number.NaN })
    expect(Number.isFinite(domain.start)).toBe(true)
    expect(Number.isFinite(domain.end)).toBe(true)
    expect(domain.end).toBeGreaterThan(0)
  })
})

describe("buildPrimerViewModels", () => {
  it("maps all pairs", () => {
    const pairs = [
      { left_start: 100, left_length: 20 },
      { right_start: 200, right_length: 20 },
    ]
    const vms = buildPrimerViewModels(pairs)
    expect(vms).toHaveLength(2)
    expect(vms[0].status).toBe("missing_right")
    expect(vms[1].status).toBe("missing_left")
  })
})
