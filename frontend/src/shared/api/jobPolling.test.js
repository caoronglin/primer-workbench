import { describe, expect, it } from "vitest"
import { jobPollingInterval } from "./jobPolling"
const state = (status, fetchFailureCount = 0) => ({ state: { data: { status }, fetchFailureCount } })
describe("bounded concurrency polling", () => {
  it("stops at all terminal states", () => {
    for (const status of ["completed", "succeeded", "failed", "cancelled", "interrupted"]) {
      expect(jobPollingInterval(state(status), "job-a")).toBe(false)
    }
  })
  it("slows queued jobs and disperses simultaneous requests by id", () => {
    const queued = jobPollingInterval(state("queued"), "job-a")
    expect(queued).toBeGreaterThan(jobPollingInterval(state("running"), "job-a"))
    expect(jobPollingInterval(state("queued"), "job-b")).not.toBe(queued)
    expect(jobPollingInterval(state("queued"), "job-a")).toBe(queued)
  })
  it("caps exponential backoff", () => {
    expect(jobPollingInterval(state("running", 2), "job-a")).toBeGreaterThan(2000)
    expect(jobPollingInterval(state("queued", 100), "job-a")).toBeLessThanOrEqual(20996)
    expect(jobPollingInterval({ state: {} }, "job-a")).toBeGreaterThan(0)
  })
})
