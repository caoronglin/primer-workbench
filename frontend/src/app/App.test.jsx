// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { readHashView, resolveInitialView } from "./App"
import { DEFAULT_VIEW, NAV_ITEMS } from "./navigation"

function setLocation(path = "/") {
  window.history.replaceState(null, "", path)
}

afterEach(() => setLocation("/"))

describe("app route restoration", () => {
  it("uses the persisted view when the URL has no hash", () => {
    setLocation("/")

    expect(readHashView()).toBeNull()
    expect(resolveInitialView("genome")).toBe("genome")
  })

  it("prefers a valid URL hash over persisted state", () => {
    setLocation("/#/thermo")

    expect(readHashView()).toBe("thermo")
    expect(resolveInitialView("genome")).toBe("thermo")
  })

  it("falls back to the default for an invalid persisted view", () => {
    setLocation("/")

    expect(resolveInitialView("not-a-view")).toBe(DEFAULT_VIEW)
  })

  it("recognizes the job history route", () => {
    setLocation("/#/jobs")

    expect(readHashView()).toBe("jobs")
    expect(resolveInitialView("sequence-prep")).toBe("jobs")
  })

  it("hides methylation design from visible navigation", () => {
    expect(NAV_ITEMS.some((item) => item.id === "methylation")).toBe(false)
    expect(resolveInitialView("methylation")).toBe(DEFAULT_VIEW)
  })

  it("opens methylation design instead of falling back to single design", () => {
    setLocation("/#/methylation")

    expect(readHashView()).toBe("methylation")
    expect(resolveInitialView("primer-design")).toBe("methylation")
  })

  it("keeps the previous methylation-design bookmark working", () => {
    setLocation("/#/methylation-design")

    expect(readHashView()).toBe("methylation")
  })
})
