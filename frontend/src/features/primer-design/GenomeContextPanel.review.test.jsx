// @vitest-environment jsdom
// Regression test for a defect confirmed by the 2026-09-26 review (see docs/optimization/code-review-ablation-2026-09-26.md,
// docs/optimization/wave2-full-repo-review-2026-09-26.md).
// Covered findings: V3-1, V3-2, V3-3, V3-4.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeContextPanel, { serializeSvgForExport } from "./GenomeContextPanel"

const context = {
  sequence: "ACGT".repeat(2500),
  seqid: "chr1",
  start: 0,
  end: 10000,
  position: 5000,
  target_start: 4999,
}

const leftOnlyPair = {
  pair_id: 0,
  rank: 1,
  left_start: 100,
  left_length: 20,
  left_seq: "ACGTACGTACGTACGTACGT",
}

function renderPanel(props) {
  return render(
    <LanguageProvider initialLang="en">
      <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} {...props} />
    </LanguageProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("V3-2 binding evidence", () => {
  it("shows a missing right binding range rather than a fabricated origin", () => {
    const { container } = renderPanel({ pairs: [leftOnlyPair], selectedPairId: 0 })
    const row = container.querySelector('[aria-label^="Primer pair #"]')
    fireEvent.mouseEnter(row)
    const tooltip = document.getElementById("genome-context-hover-tooltip")
    expect(tooltip.textContent).toContain("Binding ranges: F chr1:101–120; R —")
    expect(tooltip.textContent).not.toMatch(/R chr1:/)
    expect(container.querySelectorAll("line[marker-start]")).toHaveLength(0)
  })

  it("shows a right-only binding without inventing a left binding", () => {
    const rightOnly = { pair_id: 1, rank: 1, right_start: 219, right_length: 20, right_seq: "ACGT".repeat(5) }
    const { container } = renderPanel({ pairs: [rightOnly] })
    fireEvent.focus(container.querySelector('[aria-label^="Primer pair #"]'))
    const tooltip = document.getElementById("genome-context-hover-tooltip")
    expect(tooltip.textContent).toContain("Binding ranges: F —; R chr1:201–220")
    expect(tooltip.textContent).not.toMatch(/F chr1:/)
  })

  it("keeps a real zero-origin binding and the right inclusive-start conversion", () => {
    const pair = { ...leftOnlyPair, left_start: 0, right_start: 39, right_length: 20, right_seq: "ACGT".repeat(5) }
    const { container } = renderPanel({ pairs: [pair] })
    fireEvent.mouseEnter(container.querySelector('[aria-label^="Primer pair #"]'))
    expect(document.getElementById("genome-context-hover-tooltip").textContent)
      .toContain("Binding ranges: F chr1:1–20; R chr1:21–40")
  })

  it("preserves the actual genomic offset while the other side stays unknown", () => {
    const { container } = renderPanel({ context: { ...context, start: 99500, end: 109500 }, coordinateOffset: 99500, pairs: [leftOnlyPair] })
    fireEvent.mouseEnter(container.querySelector('[aria-label^="Primer pair #"]'))
    expect(document.getElementById("genome-context-hover-tooltip").textContent)
      .toContain(`Binding ranges: F chr1:${(99601).toLocaleString()}–${(99620).toLocaleString()}; R —`)
  })
})

describe("V3-4", () => {
  it("aria-describedby dangles while no tooltip is mounted", () => {
    const { container } = renderPanel({ pairs: [leftOnlyPair], selectedPairId: 0 })
    const described = container.querySelectorAll('[aria-describedby="genome-context-hover-tooltip"]')
    expect(described.length).toBeGreaterThan(0)
    expect(document.getElementById("genome-context-hover-tooltip")).toBeNull()
    fireEvent.focus(described[0])
    expect(document.getElementById("genome-context-hover-tooltip")).toBeTruthy()
    fireEvent.blur(described[0])
    expect(document.getElementById("genome-context-hover-tooltip")).toBeNull()
  })
})

describe("V3-1", () => {
  it("clamps a partially-outside pair and silently drops a fully-outside pair", () => {
    const partial = { pair_id: 0, rank: 1, left_start: -50, left_length: 20, right_start: 200, right_length: 20, product_size: 251 }
    const outside = { pair_id: 1, rank: 2, left_start: 20000, left_length: 20, right_start: 20100, right_length: 20, product_size: 121 }
    const { container } = renderPanel({ pairs: [partial, outside] })
    const rows = container.querySelectorAll('[aria-label^="Primer pair #"]')
    console.log("V3-1 rows rendered:", rows.length, "labels:", [...rows].map((r) => r.getAttribute("aria-label")))
    expect(rows.length).toBe(1)
    // mapX clamps -50 to the left edge (190) instead of drawing off-canvas.
    const ampLine = [...container.querySelectorAll("line")].find((node) => node.getAttribute("stroke-width") === "3")
    console.log("V3-1 first amplicon line x1/x2:", ampLine?.getAttribute("x1"), ampLine?.getAttribute("x2"))
    expect(ampLine.getAttribute("x1")).toBe("190")
    // No "1 of 2" style hidden counter exists.
    expect(container.textContent).not.toMatch(/of 2/iu)
    // vm.status==="out_of_bounds" and statusReason are never rendered.
    expect(container.textContent).not.toContain("outside template")
  })
})

function modelFeatures(count) {
  return Array.from({ length: count }, (_, index) => {
    const i = index + 1
    const start = 100 + i * 40
    return [
      { feature_id: `g${i}`, type: "gene", start, end: start + 30 },
      { feature_id: `T${i}`, type: "mRNA", attributes: { Parent: `g${i}` }, start, end: start + 30 },
      { feature_id: `E${i}`, type: "exon", attributes: { Parent: `T${i}` }, start, end: start + 20 },
    ]
  }).flat()
}

describe("V3-3 model completeness", () => {
  it.each([13, 25, 166])("renders all %i loaded gene structures with their exon evidence", (count) => {
    const { container } = renderPanel({ features: modelFeatures(count) })
    expect(container.querySelectorAll('[data-feature-shape="exon-box"]')).toHaveLength(count)
    expect(container.querySelectorAll('[aria-label$=" structure"]')).toHaveLength(count)
    expect(container.querySelector(`[aria-label="g${count} structure"] [data-feature-shape="exon-box"]`)).toBeTruthy()
  })

  it("includes the thirteenth model in the exported SVG", () => {
    const { container } = renderPanel({ features: modelFeatures(13) })
    const exported = new DOMParser().parseFromString(serializeSvgForExport(container.querySelector('[data-testid="genome-context-map"]')), "image/svg+xml")
    expect(exported.querySelector("parsererror")).toBeNull()
    expect(exported.querySelectorAll('[data-feature-shape="exon-box"]')).toHaveLength(13)
    expect(exported.querySelector('[aria-label="g13 structure"] [data-feature-shape="exon-box"]')).toBeTruthy()
  })

  it("rebuilds loaded structures when the feature window shrinks", () => {
    const { container, rerender } = renderPanel({ features: modelFeatures(25) })
    rerender(<LanguageProvider initialLang="en"><GenomeContextPanel context={context} coordinateMode coordinateOffset={0} features={modelFeatures(13)} /></LanguageProvider>)
    expect(container.querySelectorAll('[data-feature-shape="exon-box"]')).toHaveLength(13)
    expect(container.querySelector('[aria-label="g25 structure"]')).toBeNull()
    expect(container.querySelector('[aria-label="g13 structure"] [data-feature-shape="exon-box"]')).toBeTruthy()
  })

  it.each([false, true])("keeps all orphan parts when transcript records are absent=%s", (withoutTranscript) => {
    const features = modelFeatures(14).filter((f) => f.type !== "gene" && (!withoutTranscript || f.type !== "mRNA"))
    const { container } = renderPanel({ features })
    expect(container.querySelectorAll('[aria-label$=" structure"]')).toHaveLength(14)
    expect(container.querySelectorAll('[data-feature-shape="exon-box"]')).toHaveLength(14)
  })

  it("retains the source-first isoform rule beyond the old model limit", () => {
    const features = modelFeatures(14)
    features.push(
      { feature_id: "T14-alt", type: "mRNA", start: 660, end: 690, attributes: { Parent: "g14" } },
      { feature_id: "E14-alt", type: "exon", start: 670, end: 675, attributes: { Parent: "T14-alt" } },
    )
    const { container } = renderPanel({ features })
    const structure = container.querySelector('[aria-label="g14 structure"]')
    expect(structure.querySelector('[data-feature-id="E14"]')).toBeTruthy()
    expect(structure.querySelector('[data-feature-id="E14-alt"]')).toBeNull()
    expect(container.querySelectorAll('[data-feature-shape="exon-box"]')).toHaveLength(14)
  })
})
