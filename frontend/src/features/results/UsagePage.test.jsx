// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { NAV_BY_ID, NAV_ITEMS } from "@/app/navigation"
import { LanguageProvider } from "@/shared/lib/i18n"
import UsagePage from "./UsagePage"
import { GUIDE_COPY, filterGuideEntries } from "./usageGuideContent"
import { findA11yViolations } from "@/test-utils/a11y"

function renderGuide(language = "zh") {
  return render(
    <LanguageProvider initialLang={language}>
      <UsagePage />
    </LanguageProvider>,
  )
}

describe("in-app user guide", () => {
  afterEach(cleanup)

  it("uses real in-app routes in both language variants", () => {
    for (const copy of Object.values(GUIDE_COPY)) {
      expect(copy.steps).toHaveLength(4)
      expect(copy.topics.length).toBeGreaterThanOrEqual(7)
      expect(copy.evidence).toHaveLength(3)
      const ids = copy.topics.map((topic) => topic.id)
      expect(new Set(ids).size).toBe(ids.length)
      for (const entry of [...copy.steps, ...copy.topics, ...copy.faqs]) {
        expect(NAV_BY_ID[entry.routeId]?.path).toMatch(/^#\//)
      }
    }
    expect(NAV_BY_ID.usage.path).toBe("#/usage")
    // The guide is no longer a sidebar row: it is a document, not a workspace,
    // and it cost a full row on every screen. The route and every link into it
    // still resolve — only the nav slot is gone.
    expect(NAV_ITEMS.find((item) => item.id === "usage")?.hidden).toBe(true)
  })

  it("renders the quick-start and navigates to real feature routes", () => {
    renderGuide()
    expect(screen.getByRole("heading", { name: "四步完成第一次设计" })).toBeTruthy()
    expect(screen.getByRole("link", { name: /打开单序列设计/ }).getAttribute("href"))
      .toBe("#/primer-design")
    expect(screen.getByRole("link", { name: /管理模板库/ }).getAttribute("href"))
      .toBe("#/genome")
    expect(screen.getByText("not_screened / failed / truncated ≠ 通过")).toBeTruthy()
    expect(screen.getByText("100,50")).toBeTruthy()
  })

  it("filters topic and troubleshooting content without fake matches", () => {
    renderGuide()
    const input = screen.getByRole("searchbox")
    fireEvent.change(input, { target: { value: "BLAST" } })
    expect(screen.getByRole("heading", { name: "BLAST / Bowtie 特异性" })).toBeTruthy()
    expect(screen.queryByRole("heading", { name: "批量引物设计" })).toBeNull()
    expect(screen.queryByRole("heading", { name: "坐标怎么填？" })).toBeNull()
    fireEvent.change(input, { target: { value: "this-search-never-matches-12345" } })
    expect(screen.getByText(/没有匹配结果/)).toBeTruthy()
    fireEvent.change(input, { target: { value: "" } })
    expect(screen.getByRole("heading", { name: "坐标怎么填？" })).toBeTruthy()
  })

  it("opens troubleshooting questions on demand and links to the relevant route", () => {
    renderGuide()
    const question = screen.getByText("为什么任务排队、失败或提示 429？")
    const disclosure = question.closest("details")
    expect(disclosure.open).toBe(false)
    fireEvent.click(question)
    expect(disclosure.open).toBe(true)
    expect(disclosure.querySelector('a[href="#/jobs"]')).not.toBeNull()
  })

  it("supports English text and Unicode-normalized search", () => {
    renderGuide("en")
    expect(screen.getByRole("heading", { name: "Your first design in four steps" })).toBeTruthy()
    expect(screen.getByText("not_screened / failed / truncated ≠ passed")).toBeTruthy()
    expect(filterGuideEntries(GUIDE_COPY.en.topics, "  ＢＬＡＳＴ  ").some((topic) => topic.id === "specificity")).toBe(true)
  })

  it("contains no obvious automated accessibility violations", async () => {
    const { container } = renderGuide()
    expect(await findA11yViolations(container)).toEqual([])
  })
})
