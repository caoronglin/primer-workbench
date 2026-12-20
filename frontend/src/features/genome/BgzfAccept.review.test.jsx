// @vitest-environment jsdom
// Regression test for the BGZF (.bgz / .bgzf) sync line: every biological file
// picker must offer the random-access gzip variant anywhere it already offers
// plain gzip, while non-biological pickers (batch CSV/Excel) must stay
// untouched. See .ai-memory/20260926/fixes/BGZF-C.md.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider, STRINGS } from "@/shared/lib/i18n"

// `genome` is swapped between cases so the same mocked `useGenome` can render
// both the empty upload state and the indexed state with annotation pickers.
const hk = vi.hoisted(() => ({ genome: null, genomes: [] }))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null, refetch: vi.fn() })
  const mutation = () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false, isError: false, error: null })
  return {
    ...actual,
    // GenomeWorkspace
    useUploadGenome: mutation,
    useGenome: () => query(hk.genome),
    useGenomes: () => query(hk.genomes),
    useReferenceResources: () => query([]),
    useInstallReferenceResource: mutation,
    useLocalDataCatalog: mutation,
    useUploadGenomeSupportingFiles: mutation,
    useRenameGenome: mutation,
    useJob: () => query(null),
    // PrimerDesignPage
    useDesignPrimers: mutation,
    useLocalPairSpecificity: mutation,
    useGenomeRegion: mutation,
    useGenomeRegionWindow: () => query(null),
    useGenomeFeatures: () => query({ items: [], has_more: false }),
    useGenomeFeatureTypes: () => query({ types: [], total: 0, available: true }),
    useDeleteGenome: mutation,
    useSaveTemplate: mutation,
    // BatchPage
    useSubmitBatch: mutation,
    useBatchJob: () => query(undefined),
    downloadExport: vi.fn(),
  }
})

vi.mock("@/features/jobs/useJobHistory", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useCancelJob: () => ({ mutate: vi.fn(), isPending: false }) }
})

const {
  default: GenomeWorkspace,
  GENOME_FASTA_ACCEPT,
  ANNOTATION_ACCEPT,
  uploadTypeLabel,
} = await import("./GenomeWorkspace")
const {
  default: PrimerDesignPage,
  REFERENCE_FASTA_ACCEPT,
  REFERENCE_ANNOTATION_ACCEPT,
} = await import("@/features/primer-design/PrimerDesignPage")
const { default: BatchPage } = await import("@/features/batch/BatchPage")

const COMPRESSION_TOKENS = [".gz", ".bgz", ".bgzf"]

function renderWithProviders(ui) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={queryClient}>
      <LanguageProvider initialLang="en">{ui}</LanguageProvider>
    </QueryClientProvider>,
  )
}

function fileInputs(container) {
  return [...container.querySelectorAll('input[type="file"]')]
}

function acceptOf(input) {
  return input?.getAttribute("accept") || ""
}

beforeEach(() => {
  hk.genome = null
  hk.genomes = []
  window.localStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  window.localStorage.clear()
})

describe("BGZF is accepted by every biological upload picker", () => {
  it("Genome Workspace FASTA picker offers .gz, .bgz and .bgzf", () => {
    const { container } = renderWithProviders(<GenomeWorkspace />)

    const genomeInputs = fileInputs(container).filter((input) => acceptOf(input).includes(".fasta"))
    expect(genomeInputs).toHaveLength(1)
    for (const token of COMPRESSION_TOKENS) {
      expect(acceptOf(genomeInputs[0])).toContain(token)
    }
    // The rendered attribute is exactly the exported constant the client-side
    // validator uses, so a picker-accepted file can never be rejected locally.
    expect(acceptOf(genomeInputs[0])).toBe(GENOME_FASTA_ACCEPT)
  })

  it("Genome Workspace annotation and repeat pickers offer .gz, .bgz and .bgzf", () => {
    hk.genome = {
      genome_id: "g1",
      name: "reference.fa",
      indexed: true,
      sequence_count: 1,
      total_length: 10,
      seqids: ["chr1"],
      has_fai: false,
    }
    const { container } = renderWithProviders(<GenomeWorkspace />)

    const annotationInputs = fileInputs(container).filter((input) => acceptOf(input).includes(".gff"))
    expect(annotationInputs).toHaveLength(2)
    for (const input of annotationInputs) {
      for (const token of COMPRESSION_TOKENS) {
        expect(acceptOf(input)).toContain(token)
      }
      expect(acceptOf(input)).toBe(ANNOTATION_ACCEPT)
    }
  })

  it("Primer Design reference picker offers .gz, .bgz and .bgzf", () => {
    const { container } = renderWithProviders(<PrimerDesignPage />)

    // The page also has a plain-text sequence picker, so select the reference
    // upload by its label instead of by extension.
    const referenceLabel = [...container.querySelectorAll("label")].find((label) =>
      label.textContent.includes(STRINGS["genome.uploadReference"].en),
    )
    const referenceInput = referenceLabel?.querySelector('input[type="file"]')
    expect(referenceInput).toBeTruthy()
    for (const token of COMPRESSION_TOKENS) {
      expect(acceptOf(referenceInput)).toContain(token)
    }
    expect(acceptOf(referenceInput)).toBe(REFERENCE_FASTA_ACCEPT)
    // Annotation pickers only mount after a reference is selected; guard the
    // constant they render from instead of driving the whole form.
    for (const token of COMPRESSION_TOKENS) {
      expect(REFERENCE_ANNOTATION_ACCEPT).toContain(token)
    }
  })

  it("Batch CSV/Excel picker never advertises BGZF", () => {
    const { container } = renderWithProviders(<BatchPage />)

    const batchInput = container.querySelector("#batch-file-input")
    expect(batchInput).toBeTruthy()
    expect(acceptOf(batchInput)).toContain(".csv")
    expect(acceptOf(batchInput)).not.toContain(".bgz")
    expect(acceptOf(batchInput)).not.toContain(".bgzf")
  })
})

describe("BGZF copy and labelling", () => {
  it("distinguishes BGZF from gzip and plain FASTA without leaking raw keys", () => {
    const identity = (key) => key
    expect(uploadTypeLabel("ref.fa.bgz", identity)).toBe("genome.uploadTypeFastaBgzf")
    expect(uploadTypeLabel("ref.fa.bgzf", identity)).toBe("genome.uploadTypeFastaBgzf")
    expect(uploadTypeLabel("ref.fa.gz", identity)).toBe("genome.uploadTypeFastaGzip")
    expect(uploadTypeLabel("ref.fa", identity)).toBe("genome.uploadTypeFasta")
  })

  it("defines both zh and en for the new BGZF label and format hints", () => {
    for (const key of ["genome.uploadTypeFastaBgzf", "genome.uploadHint", "genome.uploadFormats"]) {
      expect(STRINGS[key]?.zh, `${key}.zh`).toBeTruthy()
      expect(STRINGS[key]?.en, `${key}.en`).toBeTruthy()
    }
    expect(STRINGS["genome.uploadFormats"].zh).toContain(".bgz")
    expect(STRINGS["genome.uploadFormats"].en).toContain(".bgzf")
  })
})
