// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, cleanup } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeContextPanel, { serializeSvgForExport } from "./GenomeContextPanel"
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
    expect(screen.queryByText("Gene annotation")).toBeNull()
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
    expect(windowSelect.value).toBe("10000")
    fireEvent.change(windowSelect, { target: { value: "20000" } })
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
    // priority transcript (source order) contributes parts.
    expect(container.querySelector('[data-feature-id="tx2-cds"]')).toBeTruthy()
    expect(container.querySelector('[data-feature-id="tx1-cds"]')).toBeNull()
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
    // The selected candidate is drawn once in the merged map and once in the
    // summary list.
    expect(screen.getAllByText("#1").length).toBeGreaterThanOrEqual(2)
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

    const showRepeatButton = screen.getByText(/Show repeats/i)
    expect(showRepeatButton).toBeTruthy()
    fireEvent.click(showRepeatButton)

    expect(screen.getAllByText("TE / repeat").length).toBeGreaterThanOrEqual(1)
    expect(screen.getByRole("status").textContent).toContain("more than 500 TE annotations")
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

    const showRepeatButton = screen.getByText(/Show repeats/i)
    expect(showRepeatButton).toBeTruthy()
    fireEvent.click(showRepeatButton)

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

  it("shows only the selected candidate in the main map and supports switching", () => {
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

    // Only one primer track should be rendered for the selected candidate
    const primerTracks = container.querySelectorAll('[aria-label^="Primer pair #"]')
    expect(primerTracks.length).toBe(1)
    expect(primerTracks[0]?.getAttribute("aria-label")).toBe("Primer pair #6")

    // The candidate summary list renders every candidate and highlights the
    // current one without renumbering.
    const summaryList = screen.getByRole("list", { name: "Candidate summaries" })
    expect(summaryList.querySelectorAll('[role="listitem"]').length).toBe(10)
    const selectedSummary = screen.getByRole("button", { pressed: true })
    expect(selectedSummary.textContent).toContain("#6")

    // Selecting another candidate is a control-layer action; the map itself
    // does not renumber or fall back to the first item.
    fireEvent.click(screen.getByRole("button", { name: /#1\b/ }))
    expect(onSelectPairId).toHaveBeenCalledWith(0)
  })

  it("renders collapsible sections and lazy-mounts primer detail map", () => {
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

    // Candidate details are collapsed by default (design §4).
    expect(screen.queryByText("ACGTACGTACGTACGTACGT")).toBeNull()

    // Expanding this candidate's details does not change the selection.
    fireEvent.click(screen.getByRole("button", { name: "Expand details" }))
    expect(screen.getByText("ACGTACGTACGTACGTACGT")).toBeTruthy()
    expect(screen.getAllByText("Copy sequence").length).toBeGreaterThanOrEqual(1)
    fireEvent.click(screen.getByRole("button", { name: "Collapse details" }))
    expect(screen.queryByText("ACGTACGTACGTACGTACGT")).toBeNull()

    // The nearby-genes section is expanded by default; it still collapses.
    const nearbySection = container.querySelector("#nearby-genes-section")
    expect(nearbySection?.textContent).toContain("No annotation in the window.")
    fireEvent.click(screen.getByRole("button", { name: "Nearby genes & transcripts" }))
    expect(container.querySelector("#nearby-genes-section")).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Nearby genes & transcripts" }))
    expect(container.querySelector("#nearby-genes-section")?.textContent).toContain("No annotation in the window.")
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
    // No candidate row is drawn — the control layer's missing ID must not be
    // silently remapped to pair 0 or any renumbered item.
    expect(container.querySelector('[aria-label="Primer pair #1"]')).toBeNull()
    expect(container.querySelector('[aria-label="Primer pair #2"]')).toBeNull()
    expect(screen.getByText("No candidate")).toBeTruthy()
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

  it("T05: 51st repeat list item opens a persistent detail and Esc restores focus", () => {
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

    // Expand the repeat detail section (independent of the track switch —
    // the toggle reads "Repeat risk" while the track is hidden).
    fireEvent.click(screen.getByRole("button", { name: /Repeat risk|Repeat sequences/i }))
    const listButtons = container.querySelectorAll("#repeat-details-section button[type='button']")
    const item51 = listButtons[50]
    expect(item51).toBeTruthy()

    // Click (also covers native Enter/Space which dispatch click)
    fireEvent.click(item51)
    const dialog = screen.getByRole("dialog")
    expect(dialog.textContent).toContain("TE-50")

    // The detail must survive — the click did not bubble to the blank-area
    // close handler on CardContent (B1/C04).
    expect(screen.getByRole("dialog")).toBeTruthy()

    // Esc closes and restores focus to the originating list button.
    fireEvent.keyDown(dialog, { key: "Escape" })
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(document.activeElement).toBe(item51)
  })

  it("T06: gene list details share the same event chain and internal clicks keep the dialog open", () => {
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
    // The gene section is expanded by default, so the list is already mounted.
    const geneButton = container.querySelector("#nearby-genes-section button[type='button']")
    expect(geneButton).toBeTruthy()
    fireEvent.click(geneButton)
    expect(screen.getByRole("dialog")).toBeTruthy()

    // Clicks inside the pinned dialog (text selection / copy area) do not
    // close it — the tooltip stops propagation before CardContent sees it.
    fireEvent.click(screen.getByRole("dialog"))
    expect(screen.getByRole("dialog")).toBeTruthy()

    // A click on the blank card area closes the detail.
    fireEvent.click(container.querySelector("[data-testid='genome-context-map']"))
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("T07: repeat demand follows track visibility or detail list, not both-off", () => {
    const onRepeatDemandChange = vi.fn()
    const repeats = [
      { feature_id: "te-a", annotation_track: "repeat", type: "repeat_region", start: 100, end: 200, attributes: { Name: "TE-A" } },
      { feature_id: "te-b", annotation_track: "repeat", type: "repeat_region", start: 300, end: 380, attributes: { Name: "TE-B" } },
    ]
    const { container, rerender } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          repeatFeatures={repeats}
          pairs={[pair]}
          selectedPairId={0}
          onRepeatDemandChange={onRepeatDemandChange}
          repeatDataArrived={false}
        />
      </LanguageProvider>,
    )
    // Both closed → no detailed data needed.
    expect(onRepeatDemandChange).toHaveBeenLastCalledWith(false)

    // Opening the detail list creates demand without the track.
    fireEvent.click(screen.getByRole("button", { name: /Repeat risk|Repeat sequences/i }))
    expect(onRepeatDemandChange).toHaveBeenLastCalledWith(true)
    // Honest state: "not loaded", never "no repeat risk" (H-A.8).
    const sectionBody = container.querySelector("#repeat-details-section")
    expect(sectionBody.textContent).toContain("not loaded")
    fireEvent.click(screen.getByRole("button", { name: /Repeat risk|Repeat sequences/i }))

    // The track switch alone also creates demand.
    const trackToggle = screen.getByText(/Show repeats/i)
    fireEvent.click(trackToggle)
    expect(onRepeatDemandChange).toHaveBeenLastCalledWith(true)
    fireEvent.click(screen.getByText(/Hide repeats/i))
    expect(onRepeatDemandChange).toHaveBeenLastCalledWith(false)

    // After a fetch, an empty window may legitimately say "no repeats".
    rerender(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          repeatFeatures={repeats}
          pairs={[pair]}
          selectedPairId={0}
          onRepeatDemandChange={onRepeatDemandChange}
          repeatDataArrived
        />
      </LanguageProvider>,
    )
    fireEvent.click(screen.getByRole("button", { name: /Repeat risk|Repeat sequences/i }))
    const arrivedBody = container.querySelector("#repeat-details-section")
    expect(arrivedBody.textContent).not.toContain("not loaded")
  })

  it("T12: nearby list paginates over every transcript record, not only the first per gene", () => {
    const features = [
      { feature_id: "gene-multi", type: "gene", start: 100, end: 2000, attributes: { ID: "gene-multi" } },
      ...Array.from({ length: 25 }, (_, i) => ({
        feature_id: `tx-${String(i).padStart(2, "0")}`,
        type: "mRNA",
        start: 100 + i,
        end: 2000,
        attributes: { ID: `tx-${String(i).padStart(2, "0")}`, Parent: "gene-multi" },
      })),
    ]
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} features={features} pairs={[pair]} selectedPairId={0} />
      </LanguageProvider>,
    )
    // The gene section is expanded by default; the transcript list is paged.
    const section = container.querySelector("#nearby-genes-section")
    // First page shows 20 of the 25 transcript records plus the count line.
    expect(section.textContent).toContain("Loaded transcripts 20/25")
    const firstPageIds = [...section.querySelectorAll("button[type='button']")].map((b) => b.textContent)
    expect(firstPageIds.some((text) => text.includes("tx-00"))).toBe(true)
    expect(firstPageIds.some((text) => text.includes("tx-24"))).toBe(false)

    // Load more reveals the rest of the window records.
    fireEvent.click(screen.getByRole("button", { name: "Load more transcripts" }))
    expect(container.querySelector("#nearby-genes-section").textContent).toContain("25/25")
    expect(container.querySelector("#nearby-genes-section").textContent).toContain("tx-24")
  })

  it("T12b: the default-expanded gene list is paged instead of rendering every gene", () => {
    const features = Array.from({ length: 25 }, (_, i) => ({
      feature_id: `gene-${String(i).padStart(2, "0")}`,
      type: "gene",
      start: 100 + i * 10,
      end: 300 + i * 10,
      attributes: { ID: `gene-${String(i).padStart(2, "0")}` },
    }))
    const { container } = render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel context={context} coordinateMode coordinateOffset={0} features={features} pairs={[pair]} selectedPairId={0} />
      </LanguageProvider>,
    )

    // Expanded by default without a click, but bounded to the first page.
    const section = container.querySelector("#nearby-genes-section")
    expect(section).toBeTruthy()
    expect(section.textContent).toContain("Loaded genes 20/25")
    const labels = [...section.querySelectorAll("button[type='button']")].map((node) => node.textContent)
    expect(labels.filter((text) => text.includes("gene-")).length).toBe(20)
    expect(labels.some((text) => text.includes("gene-24"))).toBe(false)

    fireEvent.click(screen.getByRole("button", { name: "Load more genes" }))
    expect(container.querySelector("#nearby-genes-section").textContent).toContain("25/25")
    expect(container.querySelector("#nearby-genes-section").textContent).toContain("gene-24")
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

  it("shows a two-line candidate summary with honest screening evidence", () => {
    const screened = {
      pair_id: 0,
      rank: 1,
      left_start: 100,
      left_length: 20,
      right_start: 280,
      right_length: 20,
      product_size: 200,
      left_tm: 60.1,
      right_tm: 60.5,
      bowtie: { status: "ok", off_target_amplicon_count: 2 },
    }
    const unscreened = {
      pair_id: 1,
      rank: 2,
      left_start: 200,
      left_length: 20,
      right_start: 400,
      right_length: 20,
      product_size: 200,
      left_tm: 59.8,
      right_tm: 60.2,
    }
    render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[]}
          pairs={[screened, unscreened]}
          selectedPairId={0}
        />
      </LanguageProvider>,
    )
    const items = screen.getByRole("list", { name: "Candidate summaries" }).querySelectorAll('[role="listitem"]')
    expect(items).toHaveLength(2)
    // Line 1: identity facts; line 2: screening state. A screened candidate
    // with off-target products shows the factual count, never a hidden pass.
    expect(items[0].textContent).toContain("Product 200 bp")
    expect(items[0].textContent).toContain("Tm F/R 60.1/60.5 °C")
    expect(items[0].textContent).toContain("Found 2 potential off-target amplicon(s).")
    // A candidate without evidence is distinguished instead of shown as 0.
    expect(items[1].textContent).toContain("Specificity screening not completed.")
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
