// @vitest-environment jsdom
// S0 contract regression: whole-genome specificity screening is opt-in.
//
// Before this fix the design page forced the screening switch on and disabled
// it as soon as an indexed reference genome was selected, while the request
// still sent the form value (`screen_specificity: false`). The UI therefore
// promised a BLAST run that the backend contract never authorised, and it also
// hid the mismatch budget the request actually used.
//
// The backend contract (see docs/api/runtime-contract.md) is now: only
// `screen_specificity=true` queues whole-genome screening, `bowtie_enabled`
// only adds Bowtie evidence to a screening that was requested, and the UI must
// send the same mismatch budget the API defaults to.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

const hk = vi.hoisted(() => ({
  designMutate: vi.fn(),
  job: { value: null },
}))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null })
  return {
    ...actual,
    useDesignPrimers: () => ({ mutateAsync: hk.designMutate, isPending: false }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomes: () => query([
      { genome_id: "g1", name: "Indexed demo genome", indexed: true, seqids: ["chr1"] },
    ]),
    useGenome: (genomeId) => query(genomeId === "g1"
      ? { genome_id: "g1", name: "Indexed demo genome", indexed: true, seqids: ["chr1"], has_repeat: false }
      : null),
    useGenomeRegion: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomeRegionWindow: () => query(null),
    useGenomeFeatures: () => query({ items: [], has_more: false }),
    useGenomeFeatureTypes: () => query({ types: [], total: 0, available: true }),
    useUploadGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useUploadGenomeSupportingFiles: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useDeleteGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useJob: () => query(hk.job.value),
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

const { default: PrimerDesignPage } = await import("./PrimerDesignPage")

const WINDOW = "ACGT".repeat(250)

function seedIndexedGenomeDraft() {
  window.localStorage.setItem("primer3-design-draft-v1", JSON.stringify({
    sequence: WINDOW,
    genome_id: "g1",
  }))
}

function renderPage() {
  return render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
}

async function submit() {
  fireEvent.click(screen.getByRole("button", { name: /Design Primers/i }))
  await waitFor(() => expect(hk.designMutate).toHaveBeenCalled())
  return hk.designMutate.mock.calls[0][0]
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  hk.job.value = null
  window.localStorage.clear()
})

describe("S0 screening opt-in", () => {
  it("keeps the screening switch off and editable when an indexed genome is selected", async () => {
    seedIndexedGenomeDraft()
    hk.designMutate.mockResolvedValue({ status: "ok", pairs: [], metrics: {}, pair_count: 0 })
    renderPage()

    const toggle = await screen.findByRole("switch", { name: /Check specificity after design/i })
    // An indexed reference must not silently turn screening on, and must not
    // take the choice away from the user either.
    expect(toggle.getAttribute("aria-checked")).toBe("false")
    expect(toggle.disabled).toBe(false)
  })

  it("sends screen_specificity=false and the API default mismatch budget when screening is off", async () => {
    seedIndexedGenomeDraft()
    hk.designMutate.mockResolvedValue({ status: "ok", pairs: [], metrics: {}, pair_count: 0 })
    renderPage()

    const payload = await submit()
    expect(payload.screen_specificity).toBe(false)
    expect(payload.specificity_max_mismatches).toBe(2)
    expect(payload.bowtie_enabled).toBe(false)
  })

  it("sends screen_specificity=true once the user enables the switch", async () => {
    seedIndexedGenomeDraft()
    hk.designMutate.mockResolvedValue({ status: "ok", pairs: [], metrics: {}, pair_count: 0 })
    renderPage()

    const toggle = await screen.findByRole("switch", { name: /Check specificity after design/i })
    fireEvent.click(toggle)
    expect(toggle.getAttribute("aria-checked")).toBe("true")

    const payload = await submit()
    expect(payload.screen_specificity).toBe(true)
    expect(payload.specificity_max_mismatches).toBe(2)
  })
})
