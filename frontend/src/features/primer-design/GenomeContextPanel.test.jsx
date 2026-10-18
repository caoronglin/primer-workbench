// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { apiClient } from "@/shared/api/client"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeContextPanel, { serializeSvgForExport } from "./GenomeContextPanel"
import PrimerDesignPage from "./PrimerDesignPage"
import { findA11yViolations } from "@/test-utils/a11y"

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

/** Pick an option from the shared custom dropdown (trigger button + panel). */
function chooseOption(trigger, optionName) {
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole("option", { name: optionName }))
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
          selectedPairId={0}
          regions={{ target: [{ start: 100, length: 200 }] }}
        />
      </LanguageProvider>,
    )

    expect(screen.queryByText("mRNA status")).toBeNull()
    expect(container.querySelector('[aria-label="gene-alpha"]')).toBeTruthy()
    expect(screen.queryByText(/Hover over a gene/)).toBeNull()
    expect(screen.queryByText(/10KB window/)).toBeNull()
    const titles = [...container.querySelectorAll("title")].map((node) => node.textContent)
    expect(titles).toContain("gene-alpha")
    expect(titles).toContain("Primer pair #1 100-281")
    const svg = screen.getByTestId("genome-context-map")
    expect(svg?.getAttribute("role")).toBe("group")
    expect(svg?.getAttribute("width")).toBe("1200")
    const exportedSvg = serializeSvgForExport(svg)
    expect(exportedSvg).toContain('xmlns="http://www.w3.org/2000/svg"')
    expect(exportedSvg).toMatch(/style="[^"]*fill:/)
    fireEvent.click(screen.getByRole("button", { name: "Zoom in map" }))
    expect(svg?.getAttribute("width")).toBe("1500")
    fireEvent.click(screen.getByRole("button", { name: "Reset zoom" }))
    expect(svg?.getAttribute("width")).toBe("1200")
    // 2026-09-10 design: the merged gene structure and the selected primer
    // track share one coordinate axis; the duplicate detail map is gone.
    expect(container.querySelector('[data-testid="primer-detail-map"]')).toBeNull()
    expect(container.querySelectorAll('[aria-label^="Primer pair #"]')).toHaveLength(1)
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
          selectedPairId={0}
        />
      </LanguageProvider>,
    )

    const gene = container.querySelector('[aria-label="gene-alpha"]')
    expect(gene?.getAttribute("tabindex")).toBe("0")
    expect(gene?.getAttribute("role")).toBe("button")
    fireEvent.focus(gene)
    expect(screen.getByRole("tooltip")).toBeTruthy()
    expect(screen.getByText("Genomic range: chr1:501–900")).toBeTruthy()
    expect(screen.getByText("Span: 400 bp")).toBeTruthy()
    expect(screen.getByText("Annotation source: GFF3")).toBeTruthy()
    expect(screen.getByText("Function/description: this annotation does not provide function, description, product, or Note.")).toBeTruthy()
    fireEvent.blur(gene)
    expect(screen.queryByRole("tooltip")).toBeNull()
    fireEvent.keyDown(gene, { key: "Enter" })
    fireEvent.mouseLeave(gene)
    const detailDialog = screen.getByRole("dialog", { name: "gene-alpha" })
    expect(screen.getByRole("button", { name: "Close annotation details" })).toBeTruthy()
    fireEvent.keyDown(detailDialog, { key: "Escape" })
    expect(screen.queryByRole("dialog")).toBeNull()
    fireEvent.click(gene)
    expect(screen.getByRole("dialog", { name: "gene-alpha" })).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Close annotation details" }))
    expect(screen.queryByRole("dialog")).toBeNull()

    const primer = container.querySelector('[aria-label="Primer pair #1"]')
    fireEvent.mouseEnter(primer)
    expect(screen.getByText("Amplicon: 200 bp")).toBeTruthy()
    expect(screen.getByText("Binding ranges: F chr1:101–120; R chr1:262–281")).toBeTruthy()
  })


  it("inherits functional GFF attributes for a hovered exon and keeps generic metadata", () => {
    const fullDescription = "ATP-dependent DNA repair factor ".repeat(24).trim()
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            {
              feature_id: "gene-alpha",
              type: "gene",
              start: 100,
              end: 900,
              attributes: {
                ID: "gene-alpha",
                Name: "Alpha repair protein",
                biotype: "protein_coding",
                description: fullDescription,
                Dbxref: "GeneID:42",
                custom_evidence: "curator-reviewed",
              },
            },
            {
              feature_id: "tx-alpha",
              type: "mRNA",
              start: 100,
              end: 900,
              attributes: { ID: "tx-alpha", Parent: "gene-alpha", transcript_id: "tx-alpha", canonical_transcript: "1" },
            },
            {
              feature_id: "tx-alpha.exon.7",
              type: "exon",
              start: 500,
              end: 600,
              score: 9.5,
              attributes: { Parent: "tx-alpha", Name: "tx-alpha.exon.7", rank: "7" },
            },
            {
              feature_id: "protein-alpha",
              type: "CDS",
              start: 650,
              end: 700,
              attributes: { ID: "protein-alpha", Parent: "tx-alpha", protein_id: "protein-alpha" },
            },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )

    const exon = container.querySelector('[data-feature-id="tx-alpha.exon.7"]')
    fireEvent.focus(exon)
    expect(screen.getByText("Gene: Alpha repair protein")).toBeTruthy()
    expect(screen.getByText("Transcript: tx-alpha")).toBeTruthy()
    expect(screen.getByText("Biotype: protein_coding")).toBeTruthy()
    expect(screen.getByText("Gene · Description: " + fullDescription)).toBeTruthy()
    expect(screen.getByText("Gene · Database cross-reference: GeneID:42")).toBeTruthy()
    expect(screen.getByText("Gene · Attribute (custom_evidence): curator-reviewed")).toBeTruthy()
    expect(screen.getByText("mRNA / transcript · Canonical transcript: 1")).toBeTruthy()
    expect(screen.getByText("Exon · Attribute (rank): 7")).toBeTruthy()
    expect(screen.getByText("Annotation score: 9.5")).toBeTruthy()
    expect(screen.queryByText("Function/description: this annotation does not provide function, description, product, or Note.")).toBeNull()

    const cds = container.querySelector('[aria-label="CDS 650-700"]')
    fireEvent.focus(cds)
    expect(screen.getByText("Protein: protein-alpha")).toBeTruthy()
  })

  it("keeps duplicate protein IDs attached to their declared transcript ancestry", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "gene-left", type: "gene", start: 100, end: 900, attributes: { ID: "gene-left", Name: "Left gene", description: "left function" } },
            { feature_id: "tx-left", type: "mRNA", start: 100, end: 900, attributes: { ID: "tx-left", Parent: "gene-left" } },
            { feature_id: "shared-protein", type: "CDS", start: 500, end: 550, attributes: { ID: "shared-protein", Parent: "tx-left", protein_id: "shared-protein" } },
            { feature_id: "gene-right", type: "gene", start: 1200, end: 1900, attributes: { ID: "gene-right", Name: "Right gene", description: "right function" } },
            { feature_id: "tx-right", type: "mRNA", start: 1200, end: 1900, attributes: { ID: "tx-right", Parent: "gene-right" } },
            { feature_id: "shared-protein", type: "CDS", start: 1500, end: 1550, attributes: { ID: "shared-protein", Parent: "tx-right", protein_id: "shared-protein" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )

    fireEvent.focus(container.querySelector('[aria-label="CDS 1500-1550"]'))
    expect(screen.getByText("Gene: Right gene")).toBeTruthy()
    expect(screen.getByText("Gene · Description: right function")).toBeTruthy()
    expect(screen.queryByText("Gene: Left gene")).toBeNull()
  })

  it("localizes the shell around arbitrary GFF attribute names", () => {
    const { container } = render(
      <LanguageProvider initialLang="zh">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-zh", type: "gene", start: 500, end: 900, attributes: { ID: "gene-zh", custom_evidence: "人工校验" } }]}
          pairs={[]}
        />
      </LanguageProvider>,
    )

    fireEvent.focus(container.querySelector('[aria-label="gene-zh"]'))
    expect(screen.getByText("基因 · 属性（custom_evidence）：人工校验")).toBeTruthy()
  })

  it("reports unavailable parent annotations and keeps repeated CDS tooltips distinct", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "tx-orphan", type: "mRNA", start: 100, end: 900, attributes: { ID: "tx-orphan", Parent: "gene-not-loaded" } },
            { feature_id: "shared-protein", type: "CDS", start: 500, end: 550, attributes: { ID: "shared-protein", Parent: "tx-orphan", protein_id: "shared-protein" } },
            { feature_id: "shared-protein", type: "CDS", start: 600, end: 650, attributes: { ID: "shared-protein", Parent: "tx-orphan", protein_id: "shared-protein" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )

    const transcript = container.querySelector('[aria-label="tx-orphan"]')
    fireEvent.focus(transcript)
    expect(screen.getByText("Parent annotation is not loaded in this window: gene-not-loaded")).toBeTruthy()
    expect(screen.getByText("Function/description: parent annotation is incomplete, so availability cannot be determined.")).toBeTruthy()

    const firstCds = container.querySelector('[aria-label="CDS 500-550"]')
    const secondCds = container.querySelector('[aria-label="CDS 600-650"]')
    fireEvent.click(firstCds)
    expect(firstCds?.getAttribute("data-pinned")).toBe("true")
    fireEvent.click(secondCds)
    expect(firstCds?.getAttribute("data-pinned")).toBeNull()
    expect(secondCds?.getAttribute("data-pinned")).toBe("true")
  })

  it("shows full clipped annotation spans and offers wider genomic windows", () => {
    const onContextWindowSizeChange = vi.fn()
    const clippedContext = {
      ...context,
      start: 1008087,
      end: 1018087,
      position: 1013087,
      target_start: 4999,
    }
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={clippedContext}
          contextWindowSize={10000}
          onContextWindowSizeChange={onContextWindowSizeChange}
          features={[
            { feature_id: "Zm00001eb000210", type: "gene", source: "NAM", start: 0, end: 6231, full_start: -4980, full_end: 6231 },
            { feature_id: "Zm00001eb000210_T001", type: "mRNA", start: 0, end: 6231, full_start: -4980, full_end: 6231, attributes: { ID: "Zm00001eb000210_T001", Parent: "Zm00001eb000210" } },
            { feature_id: "cds", type: "CDS", start: 0, end: 6000, attributes: { Parent: "Zm00001eb000210_T001" } },
            { feature_id: "utr3", type: "three_prime_UTR", start: 6000, end: 6231, attributes: { Parent: "Zm00001eb000210_T001" } },
          ]}
        />
      </LanguageProvider>,
    )

    expect(screen.getByText("Zm00001eb000210 · 11,211 bp · clipped")).toBeTruthy()
    const windowSelect = screen.getByRole("combobox", { name: "Genome context window" })
    expect(windowSelect.getAttribute("data-select-value")).toBe("10000")
    chooseOption(windowSelect, "20 kb")
    expect(onContextWindowSizeChange).toHaveBeenCalledWith(20000)

    const gene = container.querySelector('[aria-label="Zm00001eb000210"]')
    fireEvent.focus(gene)
    expect(screen.getByText("Genomic range: chr1:1,003,108–1,014,318")).toBeTruthy()
    expect(screen.getByText("Span: 11,211 bp")).toBeTruthy()
    expect(screen.getByText("Visible in this window: 6,231 bp")).toBeTruthy()
    expect(screen.getByText("Annotation extends outside this window.")).toBeTruthy()
  })

  it("renders connected UTR/CDS transcript blocks and primer tracks", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "tx2", type: "mRNA", start: 500, end: 900, strand: "+", attributes: { ID: "tx2", Parent: "gene1" } },
            { feature_id: "tx1", type: "mRNA", start: 100, end: 900, strand: "+", attributes: { ID: "tx1", Parent: "gene1" } },
            { feature_id: "tx2-utr5", type: "five_prime_UTR", start: 100, end: 250, strand: "+", attributes: { Parent: "tx2" } },
            { feature_id: "tx2-cds", type: "CDS", start: 300, end: 700, strand: "+", attributes: { Parent: "tx2" } },
            { feature_id: "tx2-utr3", type: "three_prime_UTR", start: 750, end: 900, strand: "+", attributes: { Parent: "tx2" } },
            { feature_id: "tx1-cds", type: "CDS", start: 300, end: 700, strand: "+", attributes: { Parent: "tx1" } },
          ]}
          pairs={[{ ...pair, bowtie: { left_score: 100, right_score: 80, pair_score: 90 } }]}
          selectedPairId={0}
        />
      </LanguageProvider>,
    )

    // 2026-09-10 design: one merged structure row per gene; only the
    // priority transcript (source order) contributes parts to the structure.
    // (The non-priority tx1-cds still appears on its own custom track.)
    expect(container.querySelector('[aria-label="tx2 structure"] [data-feature-id="tx2-cds"]')).toBeTruthy()
    expect(container.querySelector('[aria-label="tx2 structure"] [data-feature-id="tx1-cds"]')).toBeNull()
    const titles = [...container.querySelectorAll("title")].map((node) => node.textContent)
    expect(titles).toContain("5′UTR 100-250")
    expect(titles).toContain("3′UTR 750-900")
    const fivePrimeUtr = container.querySelector('[aria-label="5′UTR 100-250"] [data-feature-shape="utr-box"]')
    const threePrimeUtr = container.querySelector('[aria-label="3′UTR 750-900"] [data-feature-shape="utr-arrow"]')
    expect(fivePrimeUtr?.getAttribute("height")).toBe("8")
    expect(threePrimeUtr?.tagName.toLowerCase()).toBe("polygon")
    const arrowPoints = threePrimeUtr?.getAttribute("points")?.trim().split(/\s+/) || []
    expect(arrowPoints).toHaveLength(5)
    expect(Number(arrowPoints[2].split(",")[0])).toBeGreaterThan(Number(arrowPoints[0].split(",")[0]))
    // The candidate is drawn as a primer row on the map (the summary list was
    // removed in favour of drawing every candidate).
    expect(container.querySelector('[data-primer-row="0"]')).toBeTruthy()
  })

  it("renders repeat annotations on an independent accessible track with full metadata", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-alpha", type: "gene", start: 500, end: 900, attributes: { ID: "gene-alpha" } }]}
          repeatFeatures={[{
            feature_id: "TE0001",
            annotation_track: "repeat",
            type: "LTR_retrotransposon",
            source: "EDTA",
            start: 1200,
            end: 1800,
            strand: "+",
            score: 99,
            attributes: { ID: "TE0001", Name: "Gypsy42", classification: "LTR/Gypsy", repeat_family: "CRM", evidence: "intact" },
          }]}
          repeatFeaturesTruncated
          pairs={[]}
        />
      </LanguageProvider>,
    )

    // The TE / repeat track is visible by default; no toggle click is needed.
    expect(screen.getByText(/Hide repeats/i)).toBeTruthy()

    expect(screen.getAllByText("TE / repeat").length).toBeGreaterThanOrEqual(1)
    // P2-f retired the "more than 500" claim: the repeat track pages now, so the
    // notice states that records outside the current page are not on the map.
    expect(screen.getByRole("status").textContent).toContain("TE / repeat annotations in this window are paged")
    const repeat = container.querySelector('[aria-label="TE / repeat: Gypsy42"]')
    expect(repeat?.getAttribute("tabindex")).toBe("0")
    expect(repeat?.getAttribute("role")).toBe("button")
    expect(repeat?.getAttribute("data-feature-id")).toBe("TE0001")

    fireEvent.focus(repeat)
    expect(screen.getByRole("tooltip")).toBeTruthy()
    expect(screen.getByText("Genomic range: chr1:1,201–1,800")).toBeTruthy()
    expect(screen.getByText((content) => content.includes("Classification: LTR/Gypsy"))).toBeTruthy()
    expect(screen.getByText((content) => content.includes("Repeat family: CRM"))).toBeTruthy()
    expect(screen.getByText((content) => content.includes("Attribute (evidence): intact"))).toBeTruthy()
    expect(screen.queryByText("No function annotation is present for this feature hierarchy.")).toBeNull()

    fireEvent.keyDown(repeat, { key: "Enter" })
    const dialog = screen.getByRole("dialog")
    fireEvent.keyDown(dialog, { key: "Escape" })
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("bounds keyboard focus while retaining dense repeat pointer overlays", () => {
    const repeatFeatures = Array.from({ length: 55 }, (_, index) => ({
      feature_id: `dense-${index}`,
      annotation_track: "repeat",
      type: "repeat_region",
      start: 100 + index * 20,
      end: 115 + index * 20,
      attributes: { ID: `dense-${index}` },
    }))
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} repeatFeatures={repeatFeatures} pairs={[]} />
      </LanguageProvider>,
    )

    // The TE / repeat track is visible by default; no toggle click is needed.
    expect(screen.getByText(/Hide repeats/i)).toBeTruthy()

    const repeatNodes = [...container.querySelectorAll('[data-feature-id^="dense-"]')]
    expect(repeatNodes).toHaveLength(55)
    expect(repeatNodes.filter((node) => node.getAttribute("tabindex") === "0")).toHaveLength(50)
    expect(repeatNodes.filter((node) => node.getAttribute("aria-hidden") === "true")).toHaveLength(5)
    expect(screen.getByRole("group", { name: new RegExp("55 TE / repeat annotations") })).toBeTruthy()
  })

  it("points three-prime UTR arrows left on the negative strand", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "tx-minus", type: "mRNA", start: 1200, end: 1800, strand: "-", attributes: { ID: "tx-minus", Parent: "gene-minus" } },
            { feature_id: "tx-minus-utr3", type: "three_prime_UTR", start: 1550, end: 1800, strand: "-", attributes: { Parent: "tx-minus" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )

    const arrow = container.querySelector('[aria-label="3′UTR 1550-1800"] [data-feature-shape="utr-arrow"]')
    const points = arrow?.getAttribute("points")?.trim().split(/\s+/) || []
    const xCoordinates = points.map((point) => Number(point.split(",")[0]))
    expect(points).toHaveLength(5)
    expect(xCoordinates[2]).toBe(Math.min(...xCoordinates))
  })

  it("draws every candidate on the main map and selects on click", () => {
    const pairs = Array.from({ length: 10 }, (_, i) => ({
      pair_id: i,
      rank: i + 1,
      left_start: 100 + i * 30,
      left_length: 20,
      right_start: 280 + i * 30,
      right_length: 20,
      product_size: 200,
      left_seq: "ACGTACGTACGTACGTACGT",
      right_seq: "TGCATGCATGCATGCATGCA",
      validation_score: 90 - i,
    }))
    const onSelectPairId = vi.fn()
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[]}
          pairs={pairs}
          selectedPairId={5}
          onSelectPairId={onSelectPairId}
        />
      </LanguageProvider>,
    )

    // Every candidate gets its own primer row on the map.
    const rows = container.querySelectorAll('[data-primer-row]')
    expect(rows.length).toBe(10)

    // Exactly one row is highlighted, and it is the selected candidate (#6),
    // not the first item.
    const selectedRows = container.querySelectorAll('[data-selected="true"]')
    expect(selectedRows.length).toBe(1)
    expect(selectedRows[0].getAttribute("data-primer-row")).toBe("5")
    expect(selectedRows[0].getAttribute("aria-label")).toBe("Primer pair #6")

    // The text list below the map is gone: the map is the candidate overview.
    expect(screen.queryByRole("list", { name: "Candidate summaries" })).toBeNull()

    // Clicking a row asks the control layer to select that candidate; the map
    // never renumbers or falls back to the first item on its own.
    fireEvent.click(container.querySelector('[data-primer-row="0"]'))
    expect(onSelectPairId).toHaveBeenCalledWith(0)
  })

  it("draws annotation tracks inside the map instead of separate columns", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[]}
          pairs={[pair]}
          selectedPairId={0}
        />
      </LanguageProvider>,
    )

    // The candidate is drawn on the map rather than listed below it.
    expect(container.querySelector('[data-primer-row="0"]')).toBeTruthy()
    expect(screen.queryByRole("list", { name: "Candidate summaries" })).toBeNull()

    // Annotation categories are no longer separate card columns above the
    // map: the map is the single annotation surface.
    expect(screen.getByTestId("genome-context-map")).toBeTruthy()
    expect(container.querySelector("#nearby-genes-section")).toBeNull()
    expect(container.querySelector("#repeat-details-section")).toBeNull()
    expect(screen.queryByRole("button", { name: "Nearby genes & transcripts" })).toBeNull()
    expect(screen.queryByRole("button", { name: /Repeat risk|Repeat sequences/i })).toBeNull()
  })

  it("renders no selection when the selected ID is missing (T03: no first-item fallback)", () => {
    const pairs = [
      { pair_id: 0, rank: 1, left_start: 100, left_length: 20, right_start: 280, right_length: 20, product_size: 181, validation_score: 90 },
      { pair_id: 1, rank: 2, left_start: 200, left_length: 20, right_start: 380, right_length: 20, product_size: 181, validation_score: 80 },
    ]
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[]}
          pairs={pairs}
          selectedPairId={49}
        />
      </LanguageProvider>,
    )
    // Every candidate is drawn (the map is an overview), but the control
    // layer's missing ID must not be silently remapped: nothing is highlighted
    // and no "coordinates outside this window" note is invented for an id that
    // does not exist.
    expect(container.querySelectorAll('[data-primer-row]').length).toBe(2)
    expect(container.querySelectorAll('[data-selected="true"]').length).toBe(0)
    expect(screen.queryByText(/fall outside this window/)).toBeNull()
    expect(screen.queryByText("No candidate")).toBeNull()
  })

  it("renders single-primer and probe modes without assuming paired primers", () => {
    const leftOnlyPair = {
      pair_id: 0,
      rank: 1,
      left_start: 100,
      left_length: 20,
      left_seq: "ACGTACGTACGTACGTACGT",
      left_tm: 60,
      left_gc: 50,
      product_size: 20,
      validation_score: 85,
    }
    const probePair = {
      pair_id: 1,
      rank: 1,
      internal_start: 150,
      internal_length: 25,
      internal_seq: "TGCATGCATGCATGCATGCATGCAT",
      internal_tm: 62,
      internal_gc: 48,
      product_size: 25,
      validation_score: 90,
    }
    const { container: leftContainer } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} pairs={[leftOnlyPair]} selectedPairId={0} />
      </LanguageProvider>,
    )
    expect(leftContainer.querySelector('[aria-label="Primer pair #1"]')).toBeTruthy()

    cleanup()
    const { container: probeContainer } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} pairs={[probePair]} selectedPairId={1} />
      </LanguageProvider>,
    )
    expect(probeContainer.querySelector('[aria-label="Primer pair #1"]')).toBeTruthy()
  })

  it("splits exon from CDS and does not label exon as CDS", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "tx-exon-only", type: "mRNA", start: 100, end: 900, strand: "+", attributes: { ID: "tx-exon-only", Parent: "gene1" } },
            { feature_id: "e1", type: "exon", start: 100, end: 300, strand: "+", attributes: { Parent: "tx-exon-only" } },
            { feature_id: "e2", type: "exon", start: 400, end: 600, strand: "+", attributes: { Parent: "tx-exon-only" } },
            { feature_id: "e3", type: "exon", start: 700, end: 900, strand: "+", attributes: { Parent: "tx-exon-only" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )
    const exonBoxes = container.querySelectorAll('[data-feature-shape="exon-box"]')
    expect(exonBoxes).toHaveLength(3)
    const titles = [...container.querySelectorAll("title")].map((n) => n.textContent)
    expect(titles.some((t) => t.includes("Exon"))).toBe(true)
    expect(titles.some((t) => t.includes("CDS"))).toBe(false)
  })

  it("does not draw a false arrow for unknown strand", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "tx-dot", type: "mRNA", start: 100, end: 900, strand: ".", attributes: { ID: "tx-dot", Parent: "gene1" } },
            { feature_id: "u3-dot", type: "three_prime_UTR", start: 750, end: 900, strand: ".", attributes: { Parent: "tx-dot" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )
    // Unknown strand must fall back to rect, not polygon arrow
    const arrow = container.querySelector('[aria-label="3′UTR 750-900"] [data-feature-shape="utr-arrow"]')
    expect(arrow).toBeNull()
    const box = container.querySelector('[aria-label="3′UTR 750-900"] [data-feature-shape="utr-box"]')
    expect(box).toBeTruthy()
  })

  it("T05: dense repeat overlays beyond the focus bound still open persistent details", () => {
    const repeatFeatures = Array.from({ length: 55 }, (_, index) => ({
      feature_id: `dense-${index}`,
      annotation_track: "repeat",
      type: "repeat_region",
      start: 100 + index * 20,
      end: 115 + index * 20,
      attributes: { ID: `dense-${index}`, Name: `TE-${index}` },
    }))
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} repeatFeatures={repeatFeatures} pairs={[pair]} selectedPairId={0} />
      </LanguageProvider>,
    )

    // The TE track is on by default, so the 51st overlay is reachable even
    // though it is beyond the keyboard focus bound.
    const item51 = container.querySelector('[data-feature-id="dense-50"]')
    expect(item51).toBeTruthy()
    expect(item51.getAttribute("aria-hidden")).toBe("true")

    fireEvent.click(item51)
    const dialog = screen.getByRole("dialog")
    expect(dialog.textContent).toContain("TE-50")

    // The detail must survive — the click did not bubble to the blank-area
    // close handler on CardContent (B1/C04).
    expect(screen.getByRole("dialog")).toBeTruthy()

    fireEvent.keyDown(dialog, { key: "Escape" })
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("T06: pinned annotation details survive internal clicks and close on blank map click", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-alpha", type: "gene", start: 500, end: 900, attributes: { ID: "gene-alpha", Name: "Alpha gene" } }]}
          pairs={[pair]}
          selectedPairId={0}
        />
      </LanguageProvider>,
    )
    // The gene track is drawn on the map, so its detail is reachable there.
    const gene = container.querySelector('[aria-label="gene-alpha"]')
    expect(gene).toBeTruthy()
    fireEvent.click(gene)
    expect(screen.getByRole("dialog")).toBeTruthy()

    // Clicks inside the pinned dialog (text selection / copy area) do not
    // close it — the tooltip stops propagation before CardContent sees it.
    fireEvent.click(screen.getByRole("dialog"))
    expect(screen.getByRole("dialog")).toBeTruthy()

    // A click on the blank map area closes the detail.
    fireEvent.click(container.querySelector("[data-testid='genome-context-map']"))
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("T07: repeat demand follows the panel coordinate and the legend reports honest empty state", () => {
    const onRepeatDemandChange = vi.fn()
    const { rerender } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          repeatFeatures={[]}
          pairs={[pair]}
          selectedPairId={0}
          onRepeatDemandChange={onRepeatDemandChange}
          repeatDataArrived={false}
        />
      </LanguageProvider>,
    )
    // The TE track needs detailed data as soon as the panel has a coordinate;
    // no track/detail toggle gates the request anymore.
    expect(onRepeatDemandChange).toHaveBeenLastCalledWith(true)

    // Honest state: "not loaded", never "no repeat risk" (H-A.8).
    expect(screen.getByText(/not loaded/i)).toBeTruthy()

    // After a fetch, an empty window may legitimately say "no repeats".
    rerender(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          repeatFeatures={[]}
          pairs={[pair]}
          selectedPairId={0}
          onRepeatDemandChange={onRepeatDemandChange}
          repeatDataArrived
        />
      </LanguageProvider>,
    )
    expect(screen.queryByText(/not loaded/i)).toBeNull()
  })





  it("draws a custom annotation category as its own track inside the map", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "gene-alpha", type: "gene", start: 100, end: 900, attributes: { ID: "gene-alpha" } },
            { feature_id: "conservation-1", name: "phastCons", annotation_track: "conservation", type: "conservation_score", start: 200, end: 400, attributes: { ID: "conservation-1" } },
          ]}
          pairs={[pair]}
          selectedPairId={0}
        />
      </LanguageProvider>,
    )

    // A non-gene/transcript/repeat category gets its own SVG track keyed by
    // its annotation track, aligned to the shared genomic axis.
    const track = container.querySelector('svg [role="group"][aria-label="conservation"]')
    expect(track).toBeTruthy()
    expect(track.textContent).toContain("conservation")

    const feature = container.querySelector('[data-feature-id="conservation-1"]')
    expect(feature).toBeTruthy()
    expect(feature.querySelector("title").textContent).toContain("phastCons")
    expect(feature.querySelector("title").textContent).toContain("200-400")

    fireEvent.click(feature)
    expect(screen.getByRole("dialog").textContent).toContain("phastCons")
  })

  it("gives a protein-family custom track a distinct tone", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "protein-1", name: "polypeptide", annotation_track: "polypeptide", type: "polypeptide", start: 300, end: 600, attributes: { ID: "protein-1" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )

    const feature = container.querySelector('[data-feature-id="protein-1"]')
    expect(feature).toBeTruthy()
    expect(feature.querySelector("rect").getAttribute("class")).toContain("fill-warning/60")
    expect(container.querySelector('svg [role="group"][aria-label="polypeptide"]')).toBeTruthy()
  })

  it("shows unresolved parent when parent ID cannot be resolved", () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[
            { feature_id: "orphan-cds", type: "CDS", start: 300, end: 700, attributes: { ID: "orphan-cds", Parent: "missing-tx" } },
          ]}
          pairs={[]}
        />
      </LanguageProvider>,
    )
    const cds = container.querySelector('[aria-label="CDS 300-700"]')
    expect(cds).toBeTruthy()
    fireEvent.focus(cds)
    expect(screen.getByText((content) => content.includes("Parent annotation is not loaded"))).toBeTruthy()
  })

  it("has no axe violations in the context preview", async () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-alpha", type: "gene", start: 500, end: 900 }]}
          pairs={[pair]}
          selectedPairId={0}
          regions={{ target: [{ start: 100, length: 200 }] }}
        />
      </LanguageProvider>,
    )
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})

// The hovered / pinned feature detail is the one piece of the panel that
// outlives the rows behind it: it holds a text snapshot taken when the feature
// was clicked. Coordinates alone cannot say when that snapshot stops being
// true — a second genome and a re-published annotation of the same genome both
// serve the same window coordinates with different rows — so the scope the
// panel is looking at has to be part of the identity, and the owner has to hand
// it over. See the PrimerDesignPage call-chain test below for the wiring.
describe("GenomeContextPanel detail scope", () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  const gene = (id, name) => ({ feature_id: id, type: "gene", start: 500, end: 900, attributes: { ID: id, Name: name } })
  const tree = (props) => (
    <LanguageProvider initialLang="en">
      <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} pairs={[pair]} selectedPairId={0} {...props} />
    </LanguageProvider>
  )

  it("releases the pinned detail when the scope genome changes at the same coordinate", () => {
    const { container, rerender } = render(tree({ scopeKey: "gA|rev1", features: [gene("gene-alpha", "Alpha gene")] }))

    fireEvent.click(container.querySelector('[aria-label="gene-alpha"]'))
    expect(screen.getByRole("dialog")).toBeTruthy()

    // Same window, same coordinates, different genome. The coordinates are not
    // what moved, so a coordinate-only release rule leaves a text snapshot of
    // the previous genome's annotation standing over the new one's map.
    rerender(tree({ scopeKey: "gB|rev1", features: [gene("gene-beta", "Beta gene")] }))
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("releases the pinned detail when the annotation revision behind the scope changes", () => {
    const { container, rerender } = render(tree({ scopeKey: "gA|rev1", features: [gene("gene-alpha", "Alpha gene")] }))

    fireEvent.click(container.querySelector('[aria-label="gene-alpha"]'))
    expect(screen.getByRole("dialog").textContent).toContain("Alpha gene")

    // The window is untouched — the annotation store under it was republished,
    // so the same coordinates now serve a different set of rows.
    rerender(tree({ scopeKey: "gA|rev2", features: [gene("gene-beta", "Beta gene")] }))
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("keeps the pinned detail across a page flip inside the same scope", () => {
    const { container, rerender } = render(tree({ scopeKey: "gA|rev1", features: [gene("gene-alpha", "Alpha gene")] }))

    fireEvent.click(container.querySelector('[aria-label="gene-alpha"]'))
    expect(screen.getByRole("dialog")).toBeTruthy()

    // The other half of the rule: paging inside one scope replaces the rows but
    // not the window they describe, so the pinned detail stays (T06 covers the
    // internal-click case).
    rerender(tree({ scopeKey: "gA|rev1", features: [gene("gene-gamma", "Gamma gene")] }))
    expect(screen.getByRole("dialog").textContent).toContain("Alpha gene")
  })

  it("keeps the previous behaviour for a caller that owns no scope", () => {
    const { container, rerender } = render(tree({ features: [gene("gene-alpha", "Alpha gene")] }))

    fireEvent.click(container.querySelector('[aria-label="gene-alpha"]'))
    expect(screen.getByRole("dialog")).toBeTruthy()

    rerender(tree({ features: [gene("gene-beta", "Beta gene")] }))
    expect(screen.getByRole("dialog").textContent).toContain("Alpha gene")
  })
})

// Owner wiring. The tests above fix the panel's contract; this one fails unless
// PrimerDesignPage actually keeps that contract alive, which no prop-level test
// can see. So the real page, the real hooks and a real QueryClient run here and
// only the transport (`apiClient.get`) is replaced — the annotation re-publish
// is driven the way the app is driven: the catalog revision changes, and the
// query that owns it is refetched.
describe("PrimerDesignPage hands the context panel a real scope", () => {
  const DRAFT_KEY = "primer3-design-draft-v1"
  const GENOME = { genome_id: "gA", name: "ref-a.fa", indexed: true, seqids: ["chr1"], sequence_count: 1 }
  const WINDOW = { seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 }
  const annotationPage = (id, name) => ({
    items: [{ feature_id: id, seqid: "chr1", type: "gene", start: 501, end: 900, attributes: { ID: id, Name: name } }],
    total: 1, offset: 0, limit: 500, page: 1, page_size: 500, total_pages: 1, has_more: false,
    annotation_context: { ancestors_included: 0, unresolved_parent_ids: [], complete: true },
  })
  const catalog = (revision) => ({
    genome_id: GENOME.genome_id, genome_name: GENOME.name, track: "reference", seqid: "chr1",
    annotation_revision: revision, types: [{ type: "gene", count: 1 }], total: 1,
    available: true, rebuild_required: false, note: "",
  })

  let store

  beforeEach(() => {
    store = { revision: "gff:first" }
    vi.spyOn(apiClient, "get").mockImplementation((url) => {
      const { pathname } = new URL(url, "http://x")
      if (pathname.endsWith("/region")) return Promise.resolve(WINDOW)
      if (pathname.endsWith("/feature-types")) return Promise.resolve(catalog(store.revision))
      if (pathname.endsWith("/features")) {
        return Promise.resolve(store.revision === "gff:first"
          ? annotationPage("g-alpha", "Alpha gene")
          : annotationPage("g-beta", "Beta gene"))
      }
      if (pathname === "/api/v1/genomes") return Promise.resolve({ genomes: [GENOME] })
      return Promise.resolve(GENOME)
    })
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it("releases a pinned feature when the annotation under the window is re-published", async () => {
    // The page restores its design draft from localStorage, so seeding one puts
    // the workspace straight into a genome context — the same state a refresh
    // restores, without driving the form.
    localStorage.setItem(DRAFT_KEY, JSON.stringify({
      genome_id: GENOME.genome_id, coordinate_mode: true, coordinate_seqid: "chr1", coordinate_position: "5000",
    }))
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
    const view = render(
      <QueryClientProvider client={client}>
        <LanguageProvider initialLang="en">
          <PrimerDesignPage />
        </LanguageProvider>
      </QueryClientProvider>,
    )

    await waitFor(() => expect(view.container.querySelector('[aria-label="g-alpha"]')).toBeTruthy(), { timeout: 5000 })
    await act(async () => { fireEvent.click(view.container.querySelector('[aria-label="g-alpha"]')) })
    expect(screen.getByRole("dialog").textContent).toContain("Alpha gene")

    // Re-publish the annotation: same genome, same window, same coordinates,
    // a new catalog revision and therefore a different feature page. Nothing
    // about the coordinates changed, so a release rule that only watches them
    // leaves "Alpha gene" standing over the map that no longer holds it.
    store.revision = "gff:second"
    await act(async () => { await client.invalidateQueries({ queryKey: ["genomes", GENOME.genome_id, "feature-types"] }) })
    await waitFor(() => expect(view.container.querySelector('[aria-label="g-beta"]')).toBeTruthy(), { timeout: 5000 })
    expect(screen.queryByRole("dialog")).toBeNull()

    client.clear()
  })
})
