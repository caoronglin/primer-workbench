// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeWorkspace from "./GenomeWorkspace"

const state = vi.hoisted(() => ({ queries: [], rows: [] }))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isPending: false, error: null, refetch: vi.fn() })
  const mutation = () => ({ isPending: false, mutateAsync: vi.fn() })
  return {
    ...actual,
    useGenomes: (options) => {
      state.queries.push(options)
      const limit = options?.limit ?? 50
      const offset = options?.offset ?? 0
      const q = (options?.q ?? "").toLowerCase()
      const source = options?.source ?? "all"
      const matching = state.rows.filter((row) => {
        const reference = Boolean(row.resource_id)
        if (source === "reference" && !reference) return false
        if (source === "upload" && reference) return false
        return !q || row.name.toLowerCase().includes(q)
      })
      return query({ genomes: matching.slice(offset, offset + limit), total: matching.length })
    },
    useGenome: () => query(null),
    useReferenceResources: () => query([]),
    useUploadGenome: mutation,
    useUploadGenomeSupportingFiles: () => ({ ...mutation(), submittedAt: 0 }),
    useRenameGenome: mutation,
    useInstallReferenceResource: mutation,
    useLocalDataCatalog: mutation,
    useJob: () => query(null),
  }
})
vi.mock("@/features/jobs/useJobHistory", () => ({ useCancelJob: () => ({ isPending: false }) }))

function renderWorkspace() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLang="en"><GenomeWorkspace /></LanguageProvider>
    </QueryClientProvider>,
  )
}

function lastQuery() {
  return state.queries[state.queries.length - 1]
}

beforeEach(() => {
  state.queries = []
  state.rows = Array.from({ length: 120 }, (_unused, index) => ({
    genome_id: `${index.toString(16).padStart(64, "0")}`,
    name: `${index % 2 ? "maize" : "soy"} line ${String(index).padStart(3, "0")}`,
    sequence_count: 1,
    resource_id: index < 3 ? `resource-${index}` : undefined,
  }))
  localStorage.clear()
})

afterEach(cleanup)

describe("genome library server pagination", () => {
  it("asks the API for one page and only renders that page", async () => {
    renderWorkspace()
    await waitFor(() => expect(state.queries.length).toBeGreaterThan(0))
    expect(lastQuery()).toMatchObject({ limit: 50, offset: 0, source: "all" })
    expect(document.querySelectorAll("button[aria-pressed]").length).toBe(50)
  })

  it("requests the next page instead of slicing the full list", async () => {
    renderWorkspace()
    await waitFor(() => expect(screen.getByRole("button", { name: "Next page" })).toBeTruthy())
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    await waitFor(() => expect(lastQuery()).toMatchObject({ limit: 50, offset: 50 }))
  })

  it("debounces the search text into the API request and resets to page one", async () => {
    renderWorkspace()
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Search template name or ID" })).toBeTruthy())
    fireEvent.click(screen.getByRole("button", { name: "Next page" }))
    await waitFor(() => expect(lastQuery()).toMatchObject({ offset: 50 }))
    fireEvent.change(screen.getByRole("textbox", { name: "Search template name or ID" }), { target: { value: "maize" } })
    await waitFor(() => expect(lastQuery()).toMatchObject({ q: "maize", offset: 0 }), { timeout: 2000 })
  })

  it("sends the source filter to the API", async () => {
    renderWorkspace()
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Template source" })).toBeTruthy())
    fireEvent.change(screen.getByRole("combobox", { name: "Template source" }), { target: { value: "reference" } })
    await waitFor(() => expect(lastQuery()).toMatchObject({ source: "reference", offset: 0 }))
  })
})
