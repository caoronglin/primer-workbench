// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import apiClient, { ApiError } from "./client"

describe("apiClient", () => {
  beforeEach(() => {
    window.__PRIMER_API_BASE__ = "http://127.0.0.1:4321/"
    vi.stubGlobal("fetch", vi.fn(async (url, options) => new Response(JSON.stringify({ url, method: options.method }), {
      status: 200,
      headers: { "content-type": "application/json" },
    })))
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    delete window.__PRIMER_API_BASE__
  })

  it("uses the launcher-injected base at call time", async () => {
    const result = await apiClient.get("/api/v1/health")

    expect(result).toEqual({ url: "http://127.0.0.1:4321/api/v1/health", method: "GET" })
    expect(fetch).toHaveBeenCalledWith(
      "http://127.0.0.1:4321/api/v1/health",
      expect.objectContaining({ method: "GET" }),
    )
  })

  it("sends PATCH requests with a JSON body", async () => {
    const payload = { name: "Updated preset", parameters: { PRIMER_OPT_SIZE: 21 } }

    await apiClient.patch("/api/v1/presets/preset-1", payload)

    expect(fetch).toHaveBeenCalledWith(
      "http://127.0.0.1:4321/api/v1/presets/preset-1",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify(payload) }),
    )
    const options = fetch.mock.calls[0][1]
    expect(options.headers.get("Content-Type")).toBe("application/json")
  })

  it("exposes a finite Retry-After header as retryAfter seconds", async () => {
    const payload = { error: { code: "job_queue_full", message: "Job queue is full" } }
    fetch.mockResolvedValueOnce(new Response(JSON.stringify(payload), {
      status: 429,
      headers: { "content-type": "application/json", "Retry-After": "2" },
    }))

    const error = await apiClient.post("/api/v1/genomes/g1/cds/extract", { gene_id: "g1" }).catch((e) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(429)
    expect(error.retryAfter).toBe(2)
  })

  it("leaves retryAfter null when Retry-After is absent or not a finite number", async () => {
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ error: { message: "boom" } }), {
      status: 429,
      headers: { "content-type": "application/json" },
    }))
    expect((await apiClient.get("/api/v1/x").catch((e) => e)).retryAfter).toBeNull()

    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ error: { message: "boom" } }), {
      status: 429,
      headers: { "content-type": "application/json", "Retry-After": "soon" },
    }))
    expect((await apiClient.get("/api/v1/x").catch((e) => e)).retryAfter).toBeNull()
  })

  it.each([
    ["Wed, 21 Oct 2026 07:28:05 GMT", "Wed, 21 Oct 2026 07:28:00 GMT", 5],
    ["Wed, 21 Oct 2026 07:27:59 GMT", "Wed, 21 Oct 2026 07:28:00 GMT", 0],
    ["Wed, 21 Oct 2026 07:28:05 GMT", null, 5],
    ["Wed, 21 Oct 2026 07:28:05 GMT", "invalid", 5],
    ["-1", null, null],
    ["1.5", null, null],
    ["Infinity", null, null],
    ["   ", null, null],
  ])("interprets Retry-After %s with Date %s as %s seconds", async (retryAfter, date, expected) => {
    vi.spyOn(Date, "now").mockReturnValue(Date.parse("Wed, 21 Oct 2026 07:28:00 GMT"))
    const headers = { "content-type": "application/json", "Retry-After": retryAfter }
    if (date) headers.Date = date
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ message: "Queue full" }), {
      status: 429,
      headers,
    }))
    const error = await apiClient.post("/api/v1/jobs", {}).catch((e) => e)
    expect(error.retryAfter).toBe(expected)
  })

  it("uses the server Date for Retry-After despite client clock skew", async () => {
    vi.spyOn(Date, "now").mockReturnValue(Date.parse("Wed, 21 Oct 2026 08:28:00 GMT"))
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ message: "Queue full" }), {
      status: 429,
      headers: {
        "content-type": "application/json",
        "Retry-After": "Wed, 21 Oct 2026 07:28:05 GMT",
        Date: "Wed, 21 Oct 2026 07:28:00 GMT",
      },
    }))
    expect((await apiClient.post("/api/v1/jobs", {}).catch((e) => e)).retryAfter).toBe(5)
  })

  it("parses a JSON error body once and preserves its structured data", async () => {
    const payload = {
      error: { code: "invalid_preset", message: "Preset validation failed" },
      fields: { name: "Name is required" },
    }
    const response = new Response(JSON.stringify(payload), {
      status: 422,
      statusText: "Unprocessable Entity",
      headers: {
        "content-type": "application/problem+json",
        "X-Request-ID": "request-123",
      },
    })
    const jsonSpy = vi.spyOn(response, "json")
    fetch.mockResolvedValueOnce(response)

    const request = apiClient.patch("/api/v1/presets/preset-1", { name: "" })

    await expect(request).rejects.toMatchObject({
      name: "ApiError",
      message: "Preset validation failed",
      status: 422,
      data: payload,
      requestId: "request-123",
    })
    await expect(request).rejects.toBeInstanceOf(ApiError)
    expect(jsonSpy).toHaveBeenCalledTimes(1)
  })
})
