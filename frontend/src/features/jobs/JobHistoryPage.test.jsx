import { describe, expect, it } from "vitest"
import { formatDuration, formatJobType, hasJobDetails, serializeJobValue } from "./JobHistoryPage"

const translate = (key, values = {}) => ({
  "jobs.unknownType": "Unknown type",
  "jobs.type.batchDesign": "Batch design",
  "jobs.durationSeconds": values.count + " sec",
  "jobs.durationMinutes": values.count + " min",
  "jobs.durationMinutesSeconds": values.minutes + " min " + values.seconds + " sec",
}[key] || key)

describe("job history helpers", () => {
  it("detects compact-summary detail flags and legacy detail payloads", () => {
    expect(hasJobDetails({ has_result: true })).toBe(true)
    expect(hasJobDetails({ has_error: true })).toBe(true)
    expect(hasJobDetails({ has_metadata: true })).toBe(true)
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

  it("formats completed job duration and omits incomplete duration", () => {
    expect(formatDuration("2025-01-01T00:00:00Z", "2025-01-01T00:01:05Z", translate)).toBe("1 min 5 sec")
    expect(formatDuration("2025-01-01T00:00:00Z", null, translate)).toBe("—")
  })
})
