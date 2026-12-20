// @vitest-environment jsdom
// A reference install runs on the server and can take minutes. Indexing already
// survives a page refresh (its job id is persisted); a reference install did
// not, so refreshing mid-install left the job running with nothing on screen
// tracking it — no progress, no result, no failure, and an install button that
// looked free again. These tests pin the recovery.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import GenomeWorkspace from "./GenomeWorkspace"

const STORAGE_KEY = "primer3-genome-resource-install-v1"

const state = vi.hoisted(() => ({
  job: undefined,
  install: vi.fn(),
  jobIdsSeen: [],
}))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isPending: false, error: null, refetch: vi.fn() })
  return {
    ...actual,
    useGenomes: () => query([]),
    useGenome: () => query(null),
    useGenomeFeatures: () => query(null),
    useDeleteGenome: () => ({ mutate: vi.fn(), isPending: false }),
    useReferenceResources: () => query([{ id: "demo", name: "Demo reference", name_zh: "示例参考", description: "d", description_zh: "d", fasta_size: 1024, has_annotation: true }]),
    useInstallReferenceResource: () => ({ isPending: false, mutateAsync: state.install }),
    useLocalDataCatalog: () => ({ isPending: false, mutateAsync: vi.fn() }),
    useUploadGenome: () => ({ isPending: false, mutateAsync: vi.fn() }),
    useUploadGenomeSupportingFiles: () => ({ isPending: false, mutateAsync: vi.fn() }),
    useJob: (jobId) => {
      if (!jobId) return query(null)
      state.jobIdsSeen.push(jobId)
      return query(state.job)
    },
  }
})
vi.mock("@/features/jobs/useJobHistory", () => ({ useCancelJob: () => ({ isPending: false }) }))

vi.mock("@/shared/lib/i18n", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useI18n: () => ({ language: "en", setLanguage: vi.fn() }) }
})

function renderWorkspace() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <GenomeWorkspace />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  window.localStorage.clear()
  state.install.mockReset()
  state.job = undefined
  state.jobIdsSeen = []
})

afterEach(() => {
  cleanup()
  window.localStorage.clear()
})

describe("reference install recovery", () => {
  it("records the job id so a refresh can pick the install back up", async () => {
    state.install.mockResolvedValue({ job_id: "install-1" })
    renderWorkspace()
    fireEvent.click(screen.getByText("genome.bundledResources"))
    fireEvent.click(await screen.findByRole("button", { name: "genome.installResource" }))
    await waitFor(() => expect(window.localStorage.getItem(STORAGE_KEY)).toContain("install-1"))
    expect(state.install).toHaveBeenCalledWith("demo")
  })

  it("resumes polling a job that was already running when the page loaded", async () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ jobId: "install-2" }))
    state.job = { status: "completed", result: { genome_id: "g" + "a".repeat(63) } }
    renderWorkspace()
    // The restored id has to be the one queried, or recovery is cosmetic.
    await waitFor(() => expect(state.jobIdsSeen).toContain("install-2"))
  })

  it("adopts the installed genome after a refresh, not just without one", async () => {
    const genomeId = "b" + "c".repeat(63)
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ jobId: "install-3" }))
    state.job = { status: "completed", result: { genome_id: genomeId } }
    renderWorkspace()
    await waitFor(() => expect(window.localStorage.getItem("primer3-current-genome")).toBe(genomeId))
  })

  it("clears the record once the job delivers, so a finished install is not re-claimed", async () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ jobId: "install-4" }))
    state.job = { status: "failed", error: { message: "index build failed" } }
    renderWorkspace()
    await waitFor(() => expect(window.localStorage.getItem(STORAGE_KEY)).toBeNull())
    expect(screen.getByText(/index build failed/)).toBeTruthy()
  })


})
