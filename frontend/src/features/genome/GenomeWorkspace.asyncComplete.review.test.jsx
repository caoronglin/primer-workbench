// @vitest-environment jsdom
// Review tests for the asynchronous chunked-upload completion.
//
// ``POST /uploads/{id}/complete`` answers 202 with ``{job_id, upload_id,
// phase}`` and no genome id: one background job owns finalize *and* indexing.
// These tests pin the three things the workspace must do with that contract:
//
//   1. after the 202 the panel shows the indeterminate "server processing"
//      stage instead of reverting to an idle upload box;
//   2. the published genome id is read from the tracked job's
//      ``result.genome_id`` (the upload response cannot carry it) and becomes
//      the active reference;
//   3. a failed job is surfaced as readable, localised copy derived from the
//      ``<error_code>: <message>`` the backend records on ``job.error``.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider, STRINGS } from "@/shared/lib/i18n"
import GenomeWorkspace from "./GenomeWorkspace"

// Controllable stand-ins for the data hooks. Mutations are owned by each test so
// only the upload/complete wiring is driven for real.
const hk = vi.hoisted(() => ({
  uploadMutation: null,
  job: null,
  genome: null,
}))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const React = await import("react")
  const query = (data) => ({
    data,
    isLoading: false,
    isFetching: false,
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  })
  const mutation = () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false, isError: false, error: null })
  return {
    ...actual,
    useUploadGenome: () => hk.uploadMutation || mutation(),
    // ``useJob`` and ``useGenome`` are backed by real state so a test can push a
    // new job snapshot (running -> completed/failed) and observe the component
    // react, exactly like TanStack Query would after a poll.
    useJob: () => {
      const [job, setJob] = React.useState(hk.job)
      hk.setJob = setJob
      return query(job)
    },
    useGenome: () => {
      const [genome, setGenome] = React.useState(hk.genome)
      hk.setGenome = setGenome
      return query(genome)
    },
    useGenomes: () => query([]),
    useReferenceResources: () => query([]),
    useInstallReferenceResource: mutation,
    useLocalDataCatalog: mutation,
    useUploadGenomeSupportingFiles: mutation,
    useRenameGenome: mutation,
  }
})

vi.mock("@/features/jobs/useJobHistory", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useCancelJob: () => ({ mutate: vi.fn(), isPending: false }) }
})

const FILE_BODY = ">chr1\nACGTACGTACGTACGT"
const GENOME_ID = "7d113b07ef5020bddfb9d9b58b0129a362694ee38d4a581b7ac0829f8b579f7b"
const JOB_ID = "finalize-job-1"

function renderWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <LanguageProvider initialLang="en">
        <GenomeWorkspace />
      </LanguageProvider>
    </QueryClientProvider>,
  )
}

function pickGenomeFile(container) {
  const input = [...container.querySelectorAll('input[type="file"]')]
    .find((candidate) => (candidate.getAttribute("accept") || "").includes(".fasta"))
  expect(input).toBeTruthy()
  fireEvent.change(input, { target: { files: [new File([FILE_BODY], "reference.fa", { type: "text/plain" })] } })
}

/**
 * Render the workspace, pick a genome file, and resolve the upload mutation with
 * ``completion`` while capturing the caller's progress callback.
 *
 * ``options.job`` installs an initial ``useJob`` snapshot. The mock seeds its
 * state on mount, so pushing the snapshot synchronously from the mutation keeps
 * deterministic control of the first state the component observes: ``null``
 * exercises the "202 received, still processing" path, a terminal snapshot
 * exercises the completed/failed paths without waiting for a poll.
 */
function startUpload(completion, options = {}) {
  const captured = {}
  if (options.job) hk.job = options.job
  if (options.genome) hk.genome = options.genome
  hk.uploadMutation = {
    isPending: true,
    mutateAsync: vi.fn((variables) => {
      Object.assign(captured, variables)
      return Promise.resolve(completion)
    }),
  }
  const { container } = renderWorkspace()
  pickGenomeFile(container)
  return { ...captured, container, pushProgress: (event) => captured.uploadProgress?.(event) }
}

describe("GenomeWorkspace asynchronous complete", () => {
  beforeEach(() => {
    hk.uploadMutation = null
    hk.job = null
    hk.genome = null
  })

  afterEach(() => {
    cleanup()
    hk.uploadMutation = null
    hk.job = null
    hk.genome = null
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  it("keeps the server-processing stage after the 202 instead of going idle", async () => {
    startUpload({ job_id: JOB_ID, upload_id: "upload-1", phase: "finalizing", genome_id: null })

    // The 202 response has no genome id, so the panel must stay in a tracked
    // "server is working" state rather than the idle drop zone.
    await waitFor(() => expect(screen.getByText(STRINGS["genome.finalizing"].en)).toBeTruthy())
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBeNull()
    // The job id is persisted so a refresh can resume polling it.  The write
    // happens in a passive effect, so under a loaded machine the effect can be
    // scheduled after the visible state has already been rendered; waiting for
    // the persisted value keeps the assertion on the same contract (the stored
    // job id must be this job) without depending on effect scheduling order.
    await waitFor(() =>
      expect(JSON.parse(window.localStorage.getItem("primer3-genome-index-progress-v1")).jobId).toBe(JOB_ID),
    )
  })

  it("moves to the indexing stage when the job reports it", async () => {
    startUpload(
      { job_id: JOB_ID, upload_id: "upload-1", phase: "finalizing", genome_id: null },
      { job: { job_id: JOB_ID, status: "running", progress: { percent: 42, stage: "indexing", message: "Indexing genome..." } } },
    )

    // The indexing-stage copy replaces the indeterminate validating text and the
    // job's real indexer percentage is shown as-is.
    await waitFor(() => expect(screen.getByText(STRINGS["genome.indexing"].en)).toBeTruthy())
    expect(screen.queryByText(STRINGS["genome.finalizing"].en)).toBeNull()
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("42")
  })

  it("reads the genome id from the completed job result and activates it", async () => {
    startUpload(
      { job_id: JOB_ID, upload_id: "upload-1", phase: "finalizing", genome_id: null },
      { job: { job_id: JOB_ID, status: "completed", progress: { percent: 100, stage: "indexing" }, result: { genome_id: GENOME_ID } } },
    )

    // The published id is only in ``result.genome_id``; it becomes the active
    // reference and is persisted for the next visit.
    await waitFor(() => expect(window.localStorage.getItem("primer3-current-genome")).toBe(GENOME_ID))
    // Polling stops: neither processing stage is on screen any more, and the
    // progress record that pins the job id is cleared.
    await waitFor(() => expect(screen.queryByText(STRINGS["genome.finalizing"].en)).toBeNull())
    expect(screen.queryByText(STRINGS["genome.indexing"].en)).toBeNull()
    expect(window.localStorage.getItem("primer3-genome-index-progress-v1")).toBeNull()
  })

  it("shows localised copy for a failed finalize job", async () => {
    startUpload(
      { job_id: JOB_ID, upload_id: "upload-1", phase: "finalizing", genome_id: null },
      {
        job: {
          job_id: JOB_ID,
          status: "failed",
          progress: { percent: 10, stage: "finalizing" },
          error: "validation_error: Invalid FASTA upload at line 2: invalid nucleotide character '?'.",
        },
      },
    )

    const expected = `${STRINGS["genome.finalizeInvalidFasta"].en} (Invalid FASTA upload at line 2: invalid nucleotide character '?'.)`
    await waitFor(() => expect(screen.getByText(expected)).toBeTruthy())
    // No fabricated genome is adopted for a failed job.
    expect(window.localStorage.getItem("primer3-current-genome")).toBeNull()
  })

  it("keeps an unmapped backend error verbatim rather than hiding it", async () => {
    startUpload(
      { job_id: JOB_ID, upload_id: "upload-1", phase: "finalizing", genome_id: null },
      { job: { job_id: JOB_ID, status: "failed", progress: {}, error: "some_unmapped_code: kaboom" } },
    )

    await waitFor(() => expect(screen.getByText("some_unmapped_code: kaboom")).toBeTruthy())
  })
})

describe("finalize failure copy is bilingual", () => {
  it("ships both languages for every mapped error code", () => {
    const keys = [
      "genome.finalizeInvalidFasta",
      "genome.finalizeChunksMissing",
      "genome.finalizeSizeExceeded",
      "genome.finalizeSizeMismatch",
      "genome.finalizeHashMismatch",
      "genome.finalizeUploadGone",
      "genome.finalizing",
    ]
    for (const key of keys) {
      expect(STRINGS[key]?.zh, `${key}.zh`).toBeTruthy()
      expect(STRINGS[key]?.en, `${key}.en`).toBeTruthy()
      expect(STRINGS[key].zh).not.toBe(STRINGS[key].en)
    }
    expect(new Set(keys.map((key) => STRINGS[key].zh)).size).toBe(keys.length)
  })
})
