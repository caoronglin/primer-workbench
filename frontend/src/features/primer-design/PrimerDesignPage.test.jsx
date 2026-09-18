import { describe, expect, it } from "vitest"

import {
  SUPPORTED_GLOBAL_PARAM_COUNT,
  getSupportedGlobalParamSections,
  parseAdvancedGlobalArgs,
  normalizeDesignResultState,
  mergeBowtieReports,
  mergeSpecificityReports,
  mergeCombinedSpecificityReports,
  resolveCoordinateSelection,
  getContextWindowRegion,
  mapContextFeatures,
  getDesignProgressState,
  getSpecificityCandidates,
  genomeHasRepeatAnnotation,
  prioritizeDiversePairs,
  limitRequestedPairs,
  reduceCandidateSelection,
  DESIGN_RESULT_STORAGE_KEY,
  EXAMPLE_SEQUENCE,
} from "./PrimerDesignPage"

function findParameter(sections, name) {
  for (const section of sections) {
    const parameter = section.params.find(([parameterName]) => parameterName === name)
    if (parameter) return { section: section.id, type: parameter[1] }
  }
  return null
}

describe("candidate selection identity (A2/T03)", () => {
  const run1 = "run-a"
  const run2 = "run-b"
  const pairsA = [{ pair_id: 0 }, { pair_id: 1 }, { pair_id: 49 }]

  it("initializes the first candidate explicitly on a new run", () => {
    const next = reduceCandidateSelection({ pairs: pairsA, selectedPairId: null, runId: run1, lastInitializedRunId: null })
    expect(next).toEqual({ selectedPairId: 0, selectionUnavailable: false, lastInitializedRunId: run1 })
  })

  it("keeps the selection across same-run re-ranking", () => {
    const reranked = [{ pair_id: 1 }, { pair_id: 0 }, { pair_id: 49 }]
    const next = reduceCandidateSelection({ pairs: reranked, selectedPairId: 49, runId: run1, lastInitializedRunId: run1 })
    expect(next.selectedPairId).toBe(49)
    expect(next.selectionUnavailable).toBe(false)
  })

  it("clears an explicitly deleted selection and raises the notice, never falls back to item 1", () => {
    const remaining = [{ pair_id: 0 }, { pair_id: 1 }]
    const next = reduceCandidateSelection({ pairs: remaining, selectedPairId: 49, runId: run1, lastInitializedRunId: run1 })
    expect(next.selectedPairId).toBeNull()
    expect(next.selectionUnavailable).toBe(true)
  })

  it("treats a re-used pair_id in a new run as a new entity (fresh init, no inherited evidence)", () => {
    // Old run selected pair_id 0; the new run also has pair_id 0 — the run
    // identity forces re-initialization instead of inheriting the old choice.
    const next = reduceCandidateSelection({ pairs: [{ pair_id: 0 }, { pair_id: 2 }], selectedPairId: 0, runId: run2, lastInitializedRunId: run1 })
    expect(next.selectedPairId).toBe(0)
    expect(next.selectionUnavailable).toBe(false)
    expect(next.lastInitializedRunId).toBe(run2)
  })

  it("stays cleared when there is no result", () => {
    const next = reduceCandidateSelection({ pairs: [], selectedPairId: 3, runId: run1, lastInitializedRunId: run1 })
    expect(next.selectedPairId).toBeNull()
    expect(next.selectionUnavailable).toBe(false)
  })
})

describe("coordinate selection", () => {
  it("supports flanks and exact 1-based inclusive intervals", () => {
    expect(resolveCoordinateSelection({ position: "50000", upstream: "500", downstream: "500" })).toMatchObject({
      position: 50000,
      start: 49500,
      end: 50500,
      upstream: 500,
      downstream: 500,
      customRange: false,
    })
    expect(resolveCoordinateSelection({ customRange: true, position: "50000", intervalStart: "49500", intervalEnd: "50500" })).toMatchObject({
      position: 50000,
      start: 49500,
      end: 50500,
      upstream: 500,
      downstream: 500,
      customRange: true,
    })
    expect(resolveCoordinateSelection({ customRange: true, position: "", intervalStart: "100", intervalEnd: "201" })).toMatchObject({ position: 150 })
    expect(resolveCoordinateSelection({ customRange: true, position: "99", intervalStart: "100", intervalEnd: "201" })).toBeNull()
    expect(resolveCoordinateSelection({ customRange: true, position: "0", intervalStart: "100", intervalEnd: "201" })).toBeNull()
    expect(resolveCoordinateSelection({ customRange: true, position: "100.5", intervalStart: "100", intervalEnd: "201" })).toBeNull()
    expect(resolveCoordinateSelection({ customRange: true, intervalStart: "201", intervalEnd: "100" })).toBeNull()
    expect(resolveCoordinateSelection({ position: "50000", upstream: "-1", downstream: "500" })).toBeNull()
  })
})

describe("repeat annotation capability", () => {
  it("supports both current and legacy genome metadata", () => {
    expect(genomeHasRepeatAnnotation({ has_repeat: true })).toBe(true)
    expect(genomeHasRepeatAnnotation({ annotation_filenames: { repeat: "te.gff3" } })).toBe(true)
    expect(genomeHasRepeatAnnotation({ has_repeat: false, annotation_filenames: {} })).toBe(false)
    expect(genomeHasRepeatAnnotation(null)).toBe(false)
  })
})

describe("genomic context windows", () => {
  it("centers the selected 10, 20, and 50 kb windows on the coordinate", () => {
    expect(getContextWindowRegion(1013087, 10000)).toEqual({ start: 1008088, end: 1018087 })
    expect(getContextWindowRegion(1013087, 20000)).toEqual({ start: 1003088, end: 1023087 })
    expect(getContextWindowRegion(1013087, 50000)).toEqual({ start: 988088, end: 1038087 })
    expect(getContextWindowRegion(100, 12345)).toEqual({ start: 1, end: 5100 })
  })
})

describe("context feature mapping", () => {
  it("keeps canonical feature spans while clipping only the displayed interval", () => {
    const [feature] = mapContextFeatures([
      { feature_id: "Zm00001eb000210", type: "gene", start: 1003108, end: 1014318 },
    ], 1008087, 10000)

    expect(feature).toMatchObject({
      feature_id: "Zm00001eb000210",
      start: 0,
      end: 6231,
      full_start: -4980,
      full_end: 6231,
    })
  })
})

describe("design progress state", () => {
  it("distinguishes Primer3, local specificity, queued, and running states", () => {
    expect(getDesignProgressState({ designPending: true })).toBe("designing")
    expect(getDesignProgressState({ localSpecificityPending: true })).toBe("local_specificity")
    expect(getDesignProgressState({ specificityPending: true })).toBe("specificity_queued")
    expect(getDesignProgressState({ specificityPending: true, specificityJob: { status: "running" } })).toBe("specificity_running")
    expect(getDesignProgressState()).toBeNull()
  })
})

describe("PrimerDesignPage full global parameter registry", () => {
  it("normalizes a persisted result and restores its specificity job id", () => {
    const result = { job_id: "design-1", specificity_job_id: "blast-1", pairs: [{ left_seq: "ACGT" }] }

    expect(DESIGN_RESULT_STORAGE_KEY).toBe("primer3-design-result-v1")
    expect(normalizeDesignResultState({ result })).toEqual({
      result,
      specificityJobId: "blast-1",
    })
    expect(normalizeDesignResultState({ result: null, specificityJobId: "blast-2" })).toEqual({
      result: null,
      specificityJobId: "blast-2",
    })
    expect(normalizeDesignResultState("corrupted")).toEqual({ result: null, specificityJobId: null })
  })
  it("uses the screened pool for specificity and limits the final display", () => {
    const result = {
      requested_pair_count: 2,
      pairs: [{ pair_id: 0 }],
      screening_candidates: [{ pair_id: 0 }, { pair_id: 1 }, { pair_id: 2 }],
    }

    const candidates = getSpecificityCandidates(result)
    expect(candidates).toHaveLength(3)
    expect(limitRequestedPairs(candidates, result).map((pair) => pair.pair_id)).toEqual([0, 1])
    expect(getSpecificityCandidates({ pairs: [{ pair_id: 9 }] })).toEqual([{ pair_id: 9 }])
  })

  it("puts pairs reusing one primer after independent pairs", () => {
    expect(prioritizeDiversePairs([
      { pair_id: 0, left_seq: "ACGT", right_seq: "TGCA" },
      { pair_id: 1, left_seq: "CGTA", right_seq: "TGCA" },
      { pair_id: 2, left_seq: "GATC", right_seq: "CATG" },
    ]).map((pair) => pair.pair_id)).toEqual([0, 2, 1])
  })

  it("merges asynchronous Bowtie reports back into matching candidate pairs", () => {
    const pairs = [{ pair_id: 4, left_seq: "ACGT" }, { pair_id: 9, left_seq: "TGCA" }]
    const merged = mergeBowtieReports(pairs, {
      scope: "whole_genome",
      reports: [{ pair_id: 9, left_score: 55 }, { pair_id: 4, left_score: 100 }],
    })

    expect(merged[0].bowtie).toMatchObject({ scope: "whole_genome", pair_id: 4, left_score: 100 })
    expect(merged[1].bowtie).toMatchObject({ scope: "whole_genome", pair_id: 9, left_score: 55 })
  })

  it("reranks candidates when whole-genome specificity reports arrive", () => {
    const validation = {
      components: {
        primer3: 100, template_match: 100, tm: 100, gc: 100, product_size: 100,
        thermodynamics: 100, sequence_complexity: 100, terminal_gc: 100, specificity: 50,
      },
      checks: { thermo_risks: [] },
    }
    const merged = mergeSpecificityReports(
      [{ pair_id: 0, validation }, { pair_id: 1, validation }],
      {
        engine: "NCBI BLAST+",
        reports: [
          { pair_id: 0, left_hits: [{}, {}, {}], right_hits: [{}, {}, {}], amplicons: [{}, {}, {}], specific: false },
          { pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true },
        ],
      },
    )

    expect(merged.map((pair) => pair.pair_id)).toEqual([1, 0])
    expect(merged[0].validation.components.specificity).toBe(100)
    expect(merged[1].validation.components.specificity).toBe(50)
    expect(merged[1].validation_status).toBe("fail")
    expect(merged[0].specificity.source).toBe("NCBI BLAST+")
  })

  it("uses both whole-genome reports before reranking candidates", () => {
    const validation = {
      components: {
        primer3: 100, template_match: 100, tm: 100, gc: 100, product_size: 100,
        thermodynamics: 100, sequence_complexity: 100, terminal_gc: 100, specificity: 50,
      },
      checks: { thermo_risks: [] },
    }
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 0, validation }, { pair_id: 1, validation }],
      {
        engine: "Bowtie 1 + NCBI BLAST+",
        results: [
          {
            engine: "Bowtie 1",
            scope: "whole_genome",
            reports: [
              { pair_id: 0, pair_score: 25, target_status: "off_target_only" },
              { pair_id: 1, pair_score: 100, target_status: "on_target" },
            ],
          },
          {
            engine: "NCBI BLAST+",
            reports: [
              { pair_id: 0, left_hits: [{}, {}], right_hits: [{}], amplicons: [{}, {}], specific: false },
              { pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true },
            ],
          },
        ],
      },
    )

    expect(merged.map((pair) => pair.pair_id)).toEqual([1, 0])
    expect(merged[0].bowtie).toMatchObject({ scope: "whole_genome", pair_score: 100 })
    expect(merged[0].specificity.source).toBe("NCBI BLAST+")
    // Owner decision: BLAST is the authoritative engine for the combined
    // verdict, so its score governs while the Bowtie score stays as evidence.
    expect(merged[0].validation.components.specificity).toBe(100)
    expect(merged[0].validation.checks.specificity_evidence.authority).toBe("NCBI BLAST+")
    expect(merged[0].validation.checks.specificity_evidence.bowtie_score).toBe(50)
    expect(merged[0].validation.components.bowtie).toBe(100)
  })

  it("exposes representative supported parameters from multiple sections", () => {
    const sections = getSupportedGlobalParamSections()

    expect(SUPPORTED_GLOBAL_PARAM_COUNT).toBeGreaterThan(150)
    expect(findParameter(sections, "PRIMER_PICK_LEFT_PRIMER")).toEqual({ section: "task", type: "boolean" })
    expect(findParameter(sections, "PRIMER_PRODUCT_SIZE_RANGE")).toEqual({ section: "product", type: "range-list" })
    expect(findParameter(sections, "PRIMER_SALT_MONOVALENT")).toEqual({ section: "chemistry", type: "number" })

    expect(findParameter(sections, "SEQUENCE_TEMPLATE")).toBeNull()
    expect(findParameter(sections, "PRIMER_THERMODYNAMIC_PARAMETERS_PATH")).toBeNull()
  })

  it("parses boolean, range-list, and chemistry values for submission", () => {
    const result = parseAdvancedGlobalArgs({
      PRIMER_PICK_LEFT_PRIMER: "true",
      PRIMER_PRODUCT_SIZE_RANGE: "80-200 300-500",
      PRIMER_SALT_MONOVALENT: "50.0",
    })

    expect(result.errors).toEqual([])
    expect(result.values).toEqual({
      PRIMER_PICK_LEFT_PRIMER: 1,
      PRIMER_PRODUCT_SIZE_RANGE: [[80, 200], [300, 500]],
      PRIMER_SALT_MONOVALENT: 50,
    })
  })

  it("rejects partial structured values without crashing submission", () => {
    const result = parseAdvancedGlobalArgs({
      PRIMER_PRODUCT_SIZE_RANGE: "80-200 invalid",
      PRIMER_NUM_RETURN: "4.5",
    })

    expect(result.values).toEqual({})
    expect(result.errors.map(({ key }) => key)).toEqual([
      "PRIMER_PRODUCT_SIZE_RANGE",
      "PRIMER_NUM_RETURN",
    ])
  })

  it("reports invalid JSON/object values without throwing", () => {
    const objectSections = [{
      id: "object-test",
      title: { zh: "对象", en: "Object" },
      target: "global_args",
      params: [["PRIMER_CUSTOM_OBJECT", "json-object"]],
    }]

    expect(() => parseAdvancedGlobalArgs({ PRIMER_CUSTOM_OBJECT: "{bad json" }, objectSections)).not.toThrow()
    expect(parseAdvancedGlobalArgs({ PRIMER_CUSTOM_OBJECT: "{bad json" }, objectSections)).toMatchObject({
      values: {},
      errors: [{ key: "PRIMER_CUSTOM_OBJECT" }],
    })
    expect(parseAdvancedGlobalArgs({ PRIMER_CUSTOM_OBJECT: { source: "manual" } }, objectSections)).toEqual({
      values: { PRIMER_CUSTOM_OBJECT: { source: "manual" } },
      errors: [],
    })
  })
})

describe("example sequence", () => {
  it("is a plain DNA template long enough for a demo design", () => {
    expect(EXAMPLE_SEQUENCE).toMatch(/^[ACGT]+$/)
    expect(EXAMPLE_SEQUENCE.length).toBeGreaterThanOrEqual(200)
  })
})
