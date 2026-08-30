// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup } from "@testing-library/react"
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

const pair = {
  pair_id: 0,
  rank: 1,
  left_start: 100,
  left_length: 20,
  right_start: 280,
  right_length: 20,
  product_size: 200,
  left_seq: "ACGTACGTACGTACGTACGT",
  right_seq: "TGCATGCATGCATGCATGCA",
  validation_score: 93.4,
}

describe("GenomeContextPanel", () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it("keeps the context map compact while retaining SVG annotations", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-alpha", type: "gene", start: 500, end: 900 }]}
          pairs={[pair]}
          regions={{ target: [{ start: 100, length: 200 }] }}
        />
      </LanguageProvider>,
    )

    expect(screen.queryByText("mRNA status")).toBeNull()
    expect(screen.queryByText("Gene annotation")).toBeNull()
    expect(screen.queryByText(/Hover over a gene/)).toBeNull()
    expect(screen.queryByText(/10KB window/)).toBeNull()
    const titles = [...container.querySelectorAll("title")].map((node) => node.textContent)
    expect(titles).toContain("gene-alpha")
    expect(titles).toContain("Primer pair #1 100-300")
    const svg = container.querySelector("svg[role=\"img\"]")
    expect(svg?.getAttribute("width")).toBe("1200")
    const exportedSvg = serializeSvgForExport(svg)
    expect(exportedSvg).toContain('xmlns="http://www.w3.org/2000/svg"')
    expect(exportedSvg).toMatch(/style="[^"]*fill:/)
    fireEvent.click(screen.getByRole("button", { name: "Zoom in map" }))
    expect(svg?.getAttribute("width")).toBe("1500")
    fireEvent.click(screen.getByRole("button", { name: "Reset zoom" }))
    expect(svg?.getAttribute("width")).toBe("1200")
    expect(screen.getByText("Primer design detail")).toBeTruthy()
    const detailSvg = container.querySelector('[data-testid="primer-detail-map"]')
    expect(detailSvg?.getAttribute("width")).toBe("1200")
    expect(screen.getByText("F · ACGTAC…ACGT")).toBeTruthy()
    expect(screen.getByText("R · TGCATG…TGCA")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Zoom in primer detail" }))
    expect(detailSvg?.getAttribute("width")).toBe("1800")
    fireEvent.click(screen.getByRole("button", { name: "Reset primer detail zoom" }))
    expect(detailSvg?.getAttribute("width")).toBe("1200")
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
    fireEvent.click(screen.getByRole("button", { name: "Export SVG" }))
    expect(anchorClick).toHaveBeenCalledOnce()
    expect(screen.queryByText("Export failed")).toBeNull()
  })

  it("shows full genomic hover details and supports keyboard focus", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-alpha", type: "gene", source: "GFF3", start: 500, end: 900 }]}
          pairs={[pair]}
        />
      </LanguageProvider>,
    )

    const gene = container.querySelector('[aria-label="gene-alpha"]')
    expect(gene?.getAttribute("tabindex")).toBe("0")
    fireEvent.focus(gene)
    expect(screen.getByRole("tooltip")).toBeTruthy()
    expect(screen.getByText("Genomic range: chr1:501–900")).toBeTruthy()
    expect(screen.getByText("Span: 400 bp")).toBeTruthy()
    expect(screen.getByText("Annotation source: GFF3")).toBeTruthy()
    fireEvent.blur(gene)
    expect(screen.queryByRole("tooltip")).toBeNull()
    fireEvent.click(gene)
    fireEvent.mouseLeave(gene)
    expect(screen.getByRole("tooltip")).toBeTruthy()
    fireEvent.click(gene)
    expect(screen.queryByRole("tooltip")).toBeNull()

    const primer = container.querySelector('[aria-label="Primer pair #1"]')
    fireEvent.mouseEnter(primer)
    expect(screen.getByText("Amplicon: 200 bp")).toBeTruthy()
    expect(screen.getByText("Binding ranges: F chr1:101–120; R chr1:262–281")).toBeTruthy()
  })

  it("renders connected UTR/CDS transcript blocks and primer tracks", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "tx2", type: "mRNA", start: 500, end: 900, attributes: { ID: "tx2", Parent: "gene1" } },
            { feature_id: "tx1", type: "mRNA", start: 100, end: 900, attributes: { ID: "tx1", Parent: "gene1" } },
            { feature_id: "tx2-utr5", type: "five_prime_UTR", start: 100, end: 250, attributes: { Parent: "tx2" } },
            { feature_id: "tx2-cds", type: "CDS", start: 300, end: 700, attributes: { Parent: "tx2" } },
            { feature_id: "tx2-utr3", type: "three_prime_UTR", start: 750, end: 900, attributes: { Parent: "tx2" } },
            { feature_id: "tx1-cds", type: "CDS", start: 300, end: 700, attributes: { Parent: "tx1" } },
          ]}
          pairs={[{ ...pair, bowtie: { left_score: 100, right_score: 80, pair_score: 90 } }]}
        />
      </LanguageProvider>,
    )

    expect(container.querySelector('[aria-label="tx2 transcript model"]' )).toBeTruthy()
    expect(screen.getByText("5′UTR · CDS · 3′UTR")).toBeTruthy()
    expect(container.querySelector('[aria-label="tx1 transcript model"]' )).toBeNull()
    const titles = [...container.querySelectorAll("title")].map((node) => node.textContent)
    expect(titles).toContain("5′UTR 100-250")
    expect(titles).toContain("3′UTR 750-900")
    expect(screen.getAllByText("#1")).toHaveLength(2)
  })
})
