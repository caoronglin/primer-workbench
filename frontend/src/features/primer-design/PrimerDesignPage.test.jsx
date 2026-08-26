import { describe, expect, it } from "vitest"

import {
  SUPPORTED_GLOBAL_PARAM_COUNT,
  getSupportedGlobalParamSections,
  parseAdvancedGlobalArgs,
  normalizeDesignResultState,
  DESIGN_RESULT_STORAGE_KEY,
} from "./PrimerDesignPage"

function findParameter(sections, name) {
  for (const section of sections) {
    const parameter = section.params.find(([parameterName]) => parameterName === name)
    if (parameter) return { section: section.id, type: parameter[1] }
  }
  return null
}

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
