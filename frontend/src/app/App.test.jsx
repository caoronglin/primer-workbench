// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import App, { readHashView, resolveInitialView } from "./App"
import { DEFAULT_VIEW, NAV_ITEMS } from "./navigation"
import Sidebar from "@/shared/components/layout/Sidebar"
import Header from "@/shared/components/layout/Header"
import { LanguageProvider } from "@/shared/lib/i18n"
import { findA11yViolations } from "@/test-utils/a11y"

vi.mock("@/shared/api/hooks", () => ({
  useEngineHealth: () => ({ data: { engine_version: "2.6.1" }, isLoading: false }),
  useBlastAvailability: () => ({ data: { available: true, version: "2.17.0+" }, isLoading: false }),
  useBowtieAvailability: () => ({ data: { available: true, version: "1.3.1" }, isLoading: false }),
  useEngineInfo: () => ({ data: { subprocess_available: true, bindings_available: true, primer3_version: "2.6.1", primer3_py_version: "2.3.0" } }),
}))

vi.mock("@/shared/hooks/usePersistentSequence", () => ({
  usePersistentSequence: () => ["", () => {}, { name: "", ready: true }],
}))

vi.mock("@/features/thermo/ThermoPage", () => ({
  default: () => <section aria-label="Thermo shell fixture">Thermo shell fixture</section>,
}))

function setLocation(path = "/") {
  window.history.replaceState(null, "", path)
}

const initialInnerWidth = window.innerWidth

afterEach(() => {
  cleanup()
  setLocation("/")
  window.innerWidth = initialInnerWidth
  window.localStorage?.clear()
})

function withLanguage(language, children) {
  return <LanguageProvider initialLang={language}>{children}</LanguageProvider>
}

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

  it("keeps methylation design out of the primary navigation but reachable from history", () => {
    const methylation = NAV_ITEMS.find((item) => item.id === "methylation")
    expect(methylation).toBeDefined()
    expect(methylation.hidden).toBe(true)
    // Not part of the restored primary workflow, but the hash route still wins.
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

describe("app shell navigation accessibility", () => {
  it("marks the active expanded navigation item and passes axe", async () => {
    const { container } = render(withLanguage("en", <Sidebar activeView="specificity" />))

    expect(container.querySelector('[aria-current="page"]')?.textContent).toContain("Specificity")
    expect(container.querySelectorAll('[aria-current="page"]')).toHaveLength(1)
    expect(await findA11yViolations(container)).toEqual([])
  })

  it("gives collapsed navigation controls accessible names and passes axe", async () => {
    const { container } = render(withLanguage("zh", <Sidebar activeView="jobs" collapsed />))

    expect(screen.getByRole("button", { name: "任务历史" }).getAttribute("aria-current")).toBe("page")
    expect(screen.getByRole("button", { name: "特异性检查" })).toBeTruthy()
    expect(await findA11yViolations(container)).toEqual([])
  })

  it("keeps the workspaces in the primary list and folds only the archived page away", async () => {
    const { container } = render(withLanguage("zh", <Sidebar activeView="primer-design" />))

    // The primary list is the list of things the user came here to do, so the
    // cloning check and the synthesis optimisation are part of it. Sections are
    // grouped, so "the primary list" is every group in the nav — but never the
    // folded-away section.
    const primaryList = container.querySelector("nav")
    for (const label of ["克隆检查", "合成优化"]) {
      expect(primaryList?.textContent).toContain(label)
    }
    // The archived experimental page stays out of it...
    const primaryText = [...container.querySelectorAll("nav [data-nav-group]")].map((node) => node.textContent).join(" ")
    expect(primaryText).not.toContain("甲基化引物（实验）")
    // ...behind a collapsed <details> that keeps its bookmark working.
    const other = container.querySelector('[data-testid="nav-other"]')
    expect(other).toBeTruthy()
    expect(other?.querySelector("details")?.hasAttribute("open")).toBe(false)
    expect(other?.textContent).toContain("其他功能")
    expect(other?.textContent).toContain("甲基化引物（实验）")
    expect(other?.textContent).not.toContain("克隆检查")

    fireEvent.click(screen.getByText("其他功能"))
    expect(container.querySelector('[data-testid="nav-other-group"]')?.hasAttribute("open")).toBe(true)
    expect(screen.getByRole("button", { name: "甲基化引物（实验）" })).toBeTruthy()
    expect(await findA11yViolations(container)).toEqual([])
  })

  it("auto-opens the other section when one of its views is active", async () => {
    const { container } = render(withLanguage("zh", <Sidebar activeView="methylation" />))

    const other = container.querySelector('[data-testid="nav-other-group"]')
    expect(other?.hasAttribute("open")).toBe(true)
    expect(screen.getByRole("button", { name: "甲基化引物（实验）" }).getAttribute("aria-current")).toBe("page")
    expect(await findA11yViolations(container)).toEqual([])
  })

  it.each([
    ["zh", "切换导航栏", "展开导航栏", "收起导航栏", "切换主题"],
    ["en", "Toggle sidebar", "Expand sidebar", "Collapse sidebar", "Toggle theme"],
  ])("localizes Header accessible labels for %s", async (language, mobile, expand, collapse, theme) => {
    const collapsed = render(withLanguage(language, <Header sidebarCollapsed={false} />))

    expect(screen.getByRole("button", { name: mobile })).toBeTruthy()
    expect(screen.getByRole("button", { name: collapse })).toBeTruthy()
    expect(screen.getByRole("button", { name: theme })).toBeTruthy()
    expect(await findA11yViolations(collapsed.container)).toEqual([])
    cleanup()

    const expanded = render(withLanguage(language, <Header sidebarCollapsed />))
    expect(screen.getByRole("button", { name: expand })).toBeTruthy()
    expect(await findA11yViolations(expanded.container)).toEqual([])
  })

  it("offers a keyboard skip link to the scrollable content area", async () => {
    setLocation("/#/thermo")
    const { container } = render(withLanguage("en", <App />))
    expect(screen.getByRole("link", { name: "Skip to main content" }).getAttribute("href")).toBe("#workbench-main")
    const main = container.querySelector("main#workbench-main")
    expect(main).toBeTruthy()
    fireEvent.click(screen.getByRole("link", { name: "Skip to main content" }))
    expect(document.activeElement).toBe(main)
    expect(readHashView()).toBe("thermo")
    expect(await findA11yViolations(container)).toEqual([])
  })

  it("starts with the sidebar collapsed and can expand it", async () => {
    window.innerWidth = 1280
    setLocation("/#/primer-design")
    const { container } = render(withLanguage("zh", <App />))

    // Collapsed default: icon-only rail. The label is not set as visible text,
    // it rides along on the tooltip that appears on hover — jsdom applies no
    // CSS, so the tooltip's own visibility cannot be asserted here, which is
    // why the contract under test is the rail width plus the tooltip name.
    expect(container.querySelector('[data-sidebar="true"]')?.className).toContain("w-14")
    expect(container.querySelector('nav a, nav button')?.className).toBeTruthy()
    expect(screen.getByRole("button", { name: "特异性检查" }).getAttribute("data-tooltip")).toBe("特异性检查")
    expect(screen.getByRole("button", { name: "展开导航栏" })).toBeTruthy()

    fireEvent.click(screen.getByRole("button", { name: "展开导航栏" }))
    expect(await screen.findByText("特异性检查")).toBeTruthy()
    expect(container.querySelector('[data-sidebar="true"]')?.className).toContain("w-56")
  })

  it("does not inherit an open mobile drawer when a desktop window becomes narrow", async () => {
    window.innerWidth = 1280
    setLocation("/#/thermo")
    render(withLanguage("zh", <App />))
    await screen.findByText("Thermo shell fixture")
    window.innerWidth = 375
    fireEvent(window, new Event("resize"))
    expect(screen.queryByRole("button", { name: "关闭导航" })).toBeNull()
  })

  it("opens the narrow drawer only on demand and closes it after navigation", async () => {
    window.innerWidth = 375
    setLocation("/#/thermo")
    render(withLanguage("zh", <App />))
    await screen.findByText("Thermo shell fixture")
    expect(screen.queryByRole("button", { name: "关闭导航" })).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "切换导航栏" }))
    expect(screen.getByRole("button", { name: "关闭导航" })).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "热力学检查" }))
    await waitFor(() => expect(screen.queryByRole("button", { name: "关闭导航" })).toBeNull())
  })

  it("keeps the mobile close control reachable at 320px", async () => {
    window.innerWidth = 320
    setLocation("/#/thermo")
    const { container } = render(withLanguage("zh", <App />))

    fireEvent.click(screen.getByRole("button", { name: "切换导航栏" }))
    expect(await screen.findByRole("button", { name: "关闭导航" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "热力学检查" }).getAttribute("aria-current")).toBe("page")

    expect(await findA11yViolations(container)).toEqual([])

    fireEvent.click(screen.getByRole("button", { name: "关闭导航" }))
    await waitFor(() => expect(screen.queryByRole("button", { name: "关闭导航" })).toBeNull())
  })
})

describe("app shell navigation groups", () => {
  it("labels the rail sections so twelve entries are not read as one list", async () => {
    const { container } = render(withLanguage("zh", <Sidebar activeView="primer-design" />))

    const headings = [...container.querySelectorAll("[data-nav-heading]")].map((node) => node.textContent)
    expect(headings).toEqual(["设计", "评估", "资料"])

    // The design group holds the three workflows the app is built around.
    const design = container.querySelector('[data-nav-group="design"]')
    for (const label of ["引物设计（单）", "引物设计（多）", "环状扩增"]) {
      expect(design?.textContent).toContain(label)
    }
    // Resources keep the libraries and the history together.
    expect(container.querySelector('[data-nav-group="resources"]')?.textContent).toContain("任务历史")
    expect(await findA11yViolations(container)).toEqual([])
  })

  it("names each rail section for assistive technology and marks the active one", async () => {
    const { container } = render(withLanguage("en", <Sidebar activeView="thermo" />))

    const evidence = container.querySelector('[data-nav-group="evidence"]')
    expect(evidence?.getAttribute("aria-label")).toBe("Evaluate")
    expect(evidence?.querySelector('[aria-current="page"]')?.textContent).toContain("Thermo Check")
    expect(evidence?.hasAttribute("data-nav-group-active")).toBe(true)
    expect(container.querySelector('[data-nav-group="design"]')?.hasAttribute("data-nav-group-active")).toBe(false)
    expect(await findA11yViolations(container)).toEqual([])
  })

  it("drops the section headings in the collapsed icon rail", () => {
    const { container } = render(withLanguage("zh", <Sidebar activeView="jobs" collapsed />))

    expect(container.querySelectorAll("[data-nav-heading]")).toHaveLength(0)
    expect(container.querySelector('[data-nav-group="design"]')).toBeTruthy()
  })
})

describe("app shell page transitions and drawer behaviour", () => {
  it("remounts the page region per view so the enter transition replays", async () => {
    window.innerWidth = 1280
    setLocation("/#/thermo")
    const { container } = render(withLanguage("en", <App />))
    await screen.findByText("Thermo shell fixture")

    const main = container.querySelector("main#workbench-main")
    const first = main?.firstElementChild
    expect(first?.hasAttribute("data-page-transition")).toBe(true)

    // Changing the route has to produce a new wrapper: React reuses an element
    // in the same slot, and an element that is never remounted never replays a
    // CSS animation.
    await act(async () => {
      window.location.hash = "#/thermo"
      window.location.hash = "#/primer-design"
      window.dispatchEvent(new HashChangeEvent("hashchange"))
    })
    await waitFor(() => {
      const next = container.querySelector("main#workbench-main")?.firstElementChild
      expect(next).toBeTruthy()
      expect(next).not.toBe(first)
    })
    expect(container.querySelector("main#workbench-main")?.firstElementChild?.hasAttribute("data-page-transition")).toBe(true)
  })

  it("returns focus to the navigation toggle after Escape closes the narrow drawer", async () => {
    window.innerWidth = 375
    setLocation("/#/thermo")
    render(withLanguage("zh", <App />))
    await screen.findByText("Thermo shell fixture")

    const toggle = screen.getByRole("button", { name: "切换导航栏" })
    fireEvent.click(toggle)
    const close = await screen.findByRole("button", { name: "关闭导航" })

    await act(async () => {
      fireEvent.keyDown(close, { key: "Escape" })
    })

    await waitFor(() => expect(screen.queryByRole("button", { name: "关闭导航" })).toBeNull())
    expect(document.activeElement).toBe(toggle)
  })
})
