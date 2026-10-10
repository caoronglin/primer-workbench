// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeContextPanel from "./GenomeContextPanel"

const context = {
  sequence: "ACGT".repeat(2500),
  seqid: "chr1",
  start: 0,
  end: 10000,
  position: 5000,
  target_start: 4999,
}

const pair = {
  pair_id: 0,
  rank: 1,
  left_start: 100,
  left_length: 20,
  right_start: 280,
  right_length: 20,
  product_size: 200,
  left_seq: "ACGTACGTACGTACGTACGT",
  right_seq: "TGCATGCATGCATGCATGCAT",
  validation_score: 93.4,
}

function renderPanel(props = {}) {
  return render(
    <LanguageProvider initialLang="zh">
      <GenomeContextPanel
        context={context}
        coordinateMode
        coordinateOffset={0}
        features={[{ feature_id: "gene-alpha", type: "gene", start: 500, end: 900 }]}
        pairs={[pair]}
        selectedPairId={0}
        regions={{ target: [{ start: 100, length: 200 }] }}
        // The filter bar only exists once the server reports paging; without
        // these the component correctly renders no controls at all.
        featuresPage={1}
        featuresTotalPages={1}
        featuresLoadedCount={1}
        featuresTotal={1}
        {...props}
      />
    </LanguageProvider>,
  )
}

describe("context filter bar density", () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it("does not offer a type filter it cannot honour", () => {
    // The catalog answered "no types", so the filter can only ever say
    // "全部类型". Offering a control with one option that changes nothing is
    // worse than offering none: it reads as a capability that is missing.
    renderPanel({
      onSelectFeatureType: vi.fn(),
      featureTypes: { available: false, note: "This annotation store predates the type catalog." },
    })

    expect(screen.queryByLabelText("注释类型")).toBeNull()
  })

  it("keeps the unavailable notice short and puts the full note on hover", () => {
    const note = "This annotation store predates the type catalog; re-publish the annotation file to rebuild the counts."
    renderPanel({
      onSelectFeatureType: vi.fn(),
      featureTypes: { available: false, note },
    })

    const notice = screen.getByTestId("feature-type-unavailable")
    // The note is an operator-facing sentence in another language; inline it
    // and it steals 700px of the filter bar from controls that work.
    expect(notice.textContent.length).toBeLessThan(40)
    expect(notice.getAttribute("title")).toContain(note)
  })

  it("gives the filter controls enough room to show what is selected", () => {
    const { container } = renderPanel({
      onFeaturesPageSizeChange: vi.fn(),
      onContextWindowSizeChange: vi.fn(),
    })

    // Measured in Chrome 154 at 1781px: the trigger reserves 50px for padding
    // and chevron, so a 72px control left 22px of text for a 46px label and
    // rendered "500 条" as "5…". A fixed width narrower than the value is the
    // defect; these are the widths that were too small.
    expect(container.innerHTML).not.toContain("w-[4.5rem]")
    expect(container.innerHTML).not.toContain("w-[5.5rem]")
  })

  it("leaves the annotation count out of the type filter's own label", () => {
    // "全部类型（1 条）" is 118px of text in a 128px control, and the count is
    // already stated by the page summary next to it.
    renderPanel({
      onSelectFeatureType: vi.fn(),
      featureTypes: { available: true, types: [{ type: "gene", count: 1 }] },
    })

    expect(screen.getByLabelText("注释类型")).toBeTruthy()
    // The dropdown renders lazily; open it to read the option labels.
    fireEvent.click(screen.getByLabelText("注释类型"))
    const all = screen.getByRole("option", { name: /^全部/ })
    expect(all.textContent).toBe("全部")
  })

  it("states the overview rule on hover instead of as a paragraph", () => {
    renderPanel()

    const hint = screen.getByTestId("context-hint")
    // A three-line paragraph above the map costs more vertical room than the
    // map itself at small window sizes. The full sentence is still reachable:
    // it is the tooltip, and the sr-only span carries it to screen readers.
    expect(hint.querySelector("span:not(.sr-only)")).toBeNull()
    expect(hint.getAttribute("title") || "").toMatch(/基因组窗口/)
    expect(hint.textContent).toMatch(/基因组窗口/)
  })
})
