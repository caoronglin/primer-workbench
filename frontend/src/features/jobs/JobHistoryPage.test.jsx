// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { formatDuration, formatJobType, hasJobDetails, QueueSummary, serializeJobValue } from "./JobHistoryPage"

afterEach(cleanup)

const translate = (key, values = {}) => ({
  "jobs.unknownType": "Unknown type",
  "jobs.type.batchDesign": "Batch design",
  "jobs.type.geneCdsExtract": "Extract gene CDS",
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
    expect(formatJobType("gene_cds_extract", translate)).toBe("Extract gene CDS")
    expect(formatJobType("custom_job", translate)).toBe("custom job")
  })


  it("renders bounded queue totals and per-priority activity", () => {
    const labels = {
      "jobs.queueTitle": "Job queue", "jobs.queueDescription": "Live queue",
      "jobs.queueRunning": "Running", "jobs.queueQueued": "Queued",
      "jobs.queueAvailable": "Available slots", "jobs.queueCapacity": "Queue capacity", "jobs.queueOldestWait": "Oldest wait",
      "jobs.queueDeduplicated": "Deduplicated", "jobs.queueRunningShort": "run",
      "jobs.queueQueuedShort": "queued", "jobs.priority.interactive": "Interactive",
      "jobs.priority.normal": "Normal", "jobs.priority.background": "Background",
    }
    const t = (key, values = {}) => key === "jobs.queueSeconds" ? `${values.count} sec` : labels[key] || key
    render(<QueueSummary queue={{
      running: 2, queued: 3, capacity: 8, available_slots: null, oldest_queued_wait_seconds: 5.25,
      submissions: { deduplicated: 6 },
      priorities: {
        interactive: { running: 1, queued: 2 },
        normal: { running: 1, queued: 1 },
        background: { running: 0, queued: 0 },
      },
    }} isPending={false} isError={false} t={t} />)

    expect(screen.getByText("Job queue")).toBeTruthy()
    expect(screen.getByText("5.3 sec")).toBeTruthy()
    expect(screen.getByText("Interactive · 1 run / 2 queued")).toBeTruthy()
  })

  it("formats completed job duration and omits incomplete duration", () => {
    expect(formatDuration("2025-01-01T00:00:00Z", "2025-01-01T00:01:05Z", translate)).toBe("1 min 5 sec")
    expect(formatDuration("2025-01-01T00:00:00Z", null, translate)).toBe("—")
  })
})
