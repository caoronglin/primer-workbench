import { describe, expect, it } from "vitest"
import { formatJobType, hasJobDetails, serializeJobValue } from "./JobHistoryPage"

const translate = (key) => ({
  "jobs.unknownType": "Unknown type",
  "jobs.type.batchDesign": "Batch design",
}[key] || key)

describe("job history helpers", () => {
  it("detects expandable result, error, and metadata payloads", () => {
    expect(hasJobDetails({ result: { pairs: [] } })).toBe(true)
    expect(hasJobDetails({ error: "failed" })).toBe(true)
    expect(hasJobDetails({ metadata: { source: "test" } })).toBe(true)
    expect(hasJobDetails({ result: null, error: null, metadata: {} })).toBe(false)
  })

  it("serializes structured values without losing readable formatting", () => {
    expect(serializeJobValue({ pairs: 2 })).toBe('{\n  "pairs": 2\n}')
    expect(serializeJobValue("already readable")).toBe("already readable")
  })

  it("translates known job types and formats unknown ones", () => {
    expect(formatJobType("batch_design", translate)).toBe("Batch design")
    expect(formatJobType("custom_job", translate)).toBe("custom job")
  })
})
