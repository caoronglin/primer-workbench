// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeWorkspace from "./GenomeWorkspace"

const state = vi.hoisted(() => ({ genomes: [], genome: null, selected: null, uploading: false }))
vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isPending: false, error: null, refetch: vi.fn() })
  const mutation = () => ({ isPending: false, mutateAsync: vi.fn() })
  return {
    ...actual,
    useGenomes: () => query(state.genomes),
    useGenome: (id) => {
      state.selected = id
      const selected = state.genomes.find((genome) => genome.genome_id === id)
      return query(state.genome && selected ? { ...state.genome, ...selected } : null)
    },
    useReferenceResources: () => query([{ id: "demo", name: "Demo resource", name_zh: "参考样本", fasta_size: 100 }]),
    useUploadGenome: () => ({ ...mutation(), isPending: state.uploading }),
    useUploadGenomeSupportingFiles: mutation,
    useRenameGenome: mutation,
    useInstallReferenceResource: mutation,
    useLocalDataCatalog: mutation,
    useJob: () => query(null),
  }
})
vi.mock("@/features/jobs/useJobHistory", () => ({ useCancelJob: () => ({ isPending: false }) }))

function setup(selected = false, uploading = false) {
  state.genomes = Array.from({ length: 6 }, (_, i) => ({ genome_id: `g${i}`, name: `Genome ${i}`, sequence_count: 1 }))
  state.genome = selected ? { ...state.genomes[0], indexed: true, seqids: [] } : null
  state.uploading = uploading
  localStorage.clear()
  if (selected) localStorage.setItem("primer3-current-genome", "g0")
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><LanguageProvider initialLang="en"><GenomeWorkspace /></LanguageProvider></QueryClientProvider>)
}

afterEach(cleanup)
describe("genome library reachability", () => {
  it.each([false, true])("keeps the sixth template reachable with selected=%s", (selected) => {
    setup(selected)
    const sixth = screen.getByRole("button", { name: /^Genome 5/ })
    fireEvent.click(sixth)
    expect(state.selected).toBe("g5")
    expect(localStorage.getItem("primer3-current-genome")).toBe("g5")
    expect(sixth.getAttribute("aria-pressed")).toBe("true")
    expect(screen.queryByText("Recent")).toBeNull()
  })
  it("keeps reference installation reachable while viewing an indexed genome", () => {
    setup(true)
    expect(screen.getByText("Demo resource")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Install & index" }).disabled).toBe(false)
  })
  it("blocks selection and reference installation during an upload", () => {
    setup(true, true)
    const sixth = screen.getByRole("button", { name: /^Genome 5/ })
    expect(sixth.disabled).toBe(true)
    fireEvent.click(sixth)
    expect(state.selected).toBe("g0")
    expect(screen.getByRole("button", { name: "Install & index" }).disabled).toBe(true)
  })
})
