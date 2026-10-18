// @vitest-environment jsdom
// The template selectors fetch the lightweight summary view instead of the full
// metadata list (10,000-row libraries: ~2.5 MB vs ~5.6 MB, no per-row manifest
// refresh).  This test mounts the real design page with summary-shaped rows —
// only the selector fields, no annotation filename maps / specificity / feature
// counts — and proves template selection and the chromosome options still work.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

const GENOMES = [
  {
    genome_id: "summary-genome-1",
    name: "B73 summary",
    indexed: true,
    sequence_count: 685,
    seqids: ["chr1", "chr2"],
    has_gff: true,
    has_bed: false,
    has_fai: true,
    status: "indexed",
    name_conflict: false,
    name_conflict_count: 1,
  },
  {
    genome_id: "summary-genome-2",
    name: "Soy summary",
    indexed: true,
    sequence_count: 20,
    seqids: ["Gm01"],
    has_gff: false,
    has_bed: false,
    has_fai: false,
    status: "indexed",
    name_conflict: false,
    name_conflict_count: 1,
  },
]

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null })
  return {
    ...actual,
    useDesignPrimers: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomes: () => query(GENOMES),
    useGenome: (id) => query(GENOMES.find((genome) => genome.genome_id === id) || null),
    useGenomeRegion: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomeRegionWindow: () => query(null),
    useGenomeFeatures: () => query({ items: [], has_more: false }),
    useGenomeFeatureTypes: () => query({ types: [], total: 0, available: true }),
    useUploadGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useUploadGenomeSupportingFiles: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useDeleteGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useJob: () => query(null),
    useSaveTemplate: () => ({ mutateAsync: vi.fn(), isPending: false }),
  }
})
vi.mock("@/features/jobs/useJobHistory", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useCancelJob: () => ({ mutate: vi.fn(), isPending: false }) }
})
vi.mock("./GenomeContextPanel", async (importOriginal) => {
  const actual = await importOriginal()
  const React = await import("react")
  return { ...actual, default: () => React.createElement("div", { "data-testid": "ctx" }) }
})
vi.mock("./ResultsPanel", async () => {
  const React = await import("react")
  return { default: () => React.createElement("div", { "data-testid": "results" }) }
})

const { default: PrimerDesignPage } = await import("./PrimerDesignPage")

afterEach(() => {
  cleanup()
  localStorage.clear()
})

describe("summary-shaped genome list", () => {
  it("selects a template and renders its chromosome options", async () => {
    const { container } = render(
      <LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>,
    )

    const template = await screen.findByRole("combobox", { name: "Reference template" })
    fireEvent.click(template)
    fireEvent.click(await screen.findByRole("option", { name: "B73 summary" }))
    await waitFor(() => expect(document.querySelector("#coordinate-seqid")).toBeNull())

    // Turn on coordinate design: the chromosome selector then gets its options
    // from the summary row's `seqids`.
    fireEvent.click(screen.getByRole("switch", { name: "Design by chromosome coordinate" }))
    const chromosome = await waitFor(() => {
      const element = container.querySelector("#coordinate-seqid")
      expect(element).toBeTruthy()
      return element
    })
    fireEvent.click(chromosome)
    await waitFor(() => {
      const labels = [...document.querySelectorAll('[role="option"]')].map((option) => option.textContent.trim())
      expect(labels).toContain("chr1")
      expect(labels).toContain("chr2")
    })
  })
})
