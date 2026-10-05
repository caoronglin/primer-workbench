// @vitest-environment jsdom
// F15 regression tests for the residual coordinate defects that the F9 fix
// (W2 #12) did not cover. Verified independently as V11-ND-1/ND-2/ND-3.
//
// Invariant under test (also documented next to `loadedSegment` in
// PrimerDesignPage.jsx):
//   If the submit payload carries `coordinate_seqid`, then `coordinate_offset`
//   (0-based) and `coordinate_start/end` (1-based inclusive) must describe the
//   very template that is in the editor. Otherwise the payload must not claim a
//   chromosome coordinate system at all.
//
// Covered findings:
//   V11-ND-1  reload / remount restored the template but zeroed coordinate_offset
//   V11-ND-2  switching genome_id kept the previous genome's offset
//   V11-ND-3  coordinate_offset and coordinate_start/end described different intervals
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

const hk = vi.hoisted(() => ({ designMutate: vi.fn(), regionMutate: vi.fn(), panelProps: [] }))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null })
  return {
    ...actual,
    useDesignPrimers: () => ({ mutateAsync: hk.designMutate, isPending: false }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomes: () => query([
      { genome_id: "g1", name: "Genome one", indexed: true, seqids: ["chr1", "chr2"] },
      { genome_id: "g2", name: "Genome two", indexed: true, seqids: ["chr1", "chr2"] },
    ]),
    useGenome: (id) => query({ genome_id: id || "g1", name: "Genome", indexed: true, seqids: ["chr1", "chr2"], has_repeat: false }),
    useGenomeRegion: () => ({ mutateAsync: hk.regionMutate, isPending: false }),
    useGenomeRegionWindow: () => query({ sequence: "ACGT", start: 0, end: 4, length: 4, position: 3 }),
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
  const Stub = (props) => { hk.panelProps.push(props); return React.createElement("div", { "data-testid": "ctx" }) }
  return { ...actual, default: Stub }
})

vi.mock("../results/ResultsPanel", async () => {
  const React = await import("react")
  return { default: () => React.createElement("div", { "data-testid": "results" }) }
})

const { default: PrimerDesignPage } = await import("./PrimerDesignPage")

const WINDOW = "ACGT".repeat(250)
const OTHER_WINDOW = "TGCA".repeat(250)
const EXTRACTED_OFFSET = 99500
const EXTRACTED_END = 100500 // 0-based exclusive == 1-based inclusive end
const EXTRACTED_POSITION = 100001

function seedDraft(extra) {
  // Mirrors the real draft: the active sequence is owned by IndexedDB
  // (`initialSequence`), never persisted into the design draft.
  window.localStorage.setItem("primer3-design-draft-v1", JSON.stringify({
    genome_id: "g1",
    coordinate_mode: true,
    coordinate_seqid: "chr1",
    coordinate_position: EXTRACTED_POSITION,
    coordinate_upstream: 500,
    coordinate_downstream: 500,
    included_regions: "0,1000",
    target_regions: "500,1",
    ...extra,
  }))
}

function page(initialSequence) {
  return (
    <LanguageProvider initialLang="en">
      <PrimerDesignPage initialSequence={initialSequence} />
    </LanguageProvider>
  )
}

function panelOffset() { return hk.panelProps.at(-1)?.coordinateOffset }

async function extractRegion(container) {
  await waitFor(() => expect(hk.panelProps.length).toBeGreaterThan(0))
  fireEvent.click(screen.getByRole("button", { name: /Extract region/i }))
  await waitFor(() => expect(hk.regionMutate).toHaveBeenCalled())
  await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))
  return container.querySelector("#design-sequence").value
}

async function submitPayload() {
  fireEvent.click(screen.getByRole("button", { name: /Design Primers/i }))
  await waitFor(() => expect(hk.designMutate).toHaveBeenCalled())
  return hk.designMutate.mock.calls.at(-1)[0]
}

/**
 * The invariant. A chromosome claim is all-or-nothing and must be internally
 * consistent: offset is the 0-based start of the template, start/end are the
 * same segment written 1-based inclusive, and position falls inside it.
 */
function expectConsistentCoordinateClaims(payload) {
  if (payload.coordinate_seqid == null) {
    expect(payload.coordinate_offset).toBe(0)
    expect(payload.coordinate_start).toBeNull()
    expect(payload.coordinate_end).toBeNull()
    expect(payload.coordinate_position).toBeNull()
    return
  }
  expect(payload.coordinate_offset).toBe(payload.coordinate_start - 1)
  expect(payload.coordinate_end - payload.coordinate_start + 1).toBe(payload.sequence.length)
  expect(payload.coordinate_position).toBeGreaterThanOrEqual(payload.coordinate_start)
  expect(payload.coordinate_position).toBeLessThanOrEqual(payload.coordinate_end)
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  hk.panelProps.length = 0
  window.localStorage.clear()
})

beforeEach(() => {
  hk.designMutate.mockResolvedValue({ pairs: [], metrics: {}, status: "ok" })
  hk.regionMutate.mockResolvedValue({
    sequence: WINDOW, start: EXTRACTED_OFFSET, end: EXTRACTED_END, length: 1000,
    position: EXTRACTED_POSITION, target_start: 500, target_length: 1,
  })
})

describe("F15 V11-ND-1: refresh / remount keeps the coordinate claim self-consistent", () => {
  it("restores the extracted segment's offset when the same template comes back from IndexedDB", async () => {
    seedDraft({})
    const first = render(page(""))
    await extractRegion(first.container)
    // Navigation/refresh: the claim written by the extraction has to survive
    // unmount, and the template has to come back through `initialSequence`
    // (App hydrates it from IndexedDB after the form is already mounted).
    first.unmount()

    const second = render(page(""))
    second.rerender(page(WINDOW))
    await waitFor(() => expect(second.container.querySelector("#design-sequence").value).toBe(WINDOW))
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))

    const payload = await submitPayload()
    console.log("F15 reload payload:", JSON.stringify({
      seqid: payload.coordinate_seqid, offset: payload.coordinate_offset,
      start: payload.coordinate_start, end: payload.coordinate_end, len: payload.sequence.length,
    }))
    expect(payload.coordinate_seqid).toBe("chr1")
    expect(payload.coordinate_offset).toBe(EXTRACTED_OFFSET)
    expect(payload.coordinate_start).toBe(EXTRACTED_OFFSET + 1)
    expect(payload.coordinate_end).toBe(EXTRACTED_END)
    expectConsistentCoordinateClaims(payload)
  })

  it("drops the chromosome claim when the restored template is not the extracted segment", async () => {
    seedDraft({})
    const first = render(page(""))
    await extractRegion(first.container)
    first.unmount()

    const second = render(page(""))
    second.rerender(page(OTHER_WINDOW))
    await waitFor(() => expect(second.container.querySelector("#design-sequence").value).toBe(OTHER_WINDOW))
    // A different template cannot be described by the old genomic offset.
    await waitFor(() => expect(panelOffset()).toBe(0))

    const payload = await submitPayload()
    console.log("F15 mismatched-reload payload:", JSON.stringify({
      seqid: payload.coordinate_seqid, offset: payload.coordinate_offset,
      start: payload.coordinate_start, end: payload.coordinate_end,
    }))
    expect(payload.coordinate_seqid).toBeNull()
    expectConsistentCoordinateClaims(payload)
  })
})

describe("F15 V11-ND-2: switching the reference genome releases the coordinate claim", () => {
  it("releases the previous genome's offset instead of mislabelling the new genome", async () => {
    seedDraft({})
    const view = render(page(""))
    await extractRegion(view.container)

    fireEvent.click(screen.getByRole("combobox", { name: /Reference template/i }))
    fireEvent.click(await screen.findByRole("option", { name: "Genome two" }))
    await waitFor(() => expect(panelOffset()).toBe(0))

    const payload = await submitPayload()
    console.log("F15 genome-switch payload:", JSON.stringify({
      genome_id: payload.genome_id, seqid: payload.coordinate_seqid,
      offset: payload.coordinate_offset, start: payload.coordinate_start,
    }))
    expect(payload.genome_id).toBe("g2")
    expect(payload.coordinate_offset).toBe(0)
    expect(payload.coordinate_seqid).toBeNull()
    expectConsistentCoordinateClaims(payload)
  })
})

describe("F15 V11-ND-3: offset and interval describe the same segment", () => {
  it("submits start/end/position derived from the loaded segment, not from the edited form", async () => {
    seedDraft({})
    const view = render(page(""))
    await extractRegion(view.container)

    // Editing the position only changes the *next* extraction request; the
    // bytes in the editor are still the segment starting at EXTRACTED_OFFSET.
    fireEvent.change(view.container.querySelector("#coordinate-position"), { target: { value: "100002" } })
    await waitFor(() => expect(view.container.querySelector("#coordinate-position").value).toBe("100002"))

    const payload = await submitPayload()
    console.log("F15 payload offset/start/end/position:", JSON.stringify({
      offset: payload.coordinate_offset, start: payload.coordinate_start,
      end: payload.coordinate_end, position: payload.coordinate_position,
    }))
    expect(payload.coordinate_offset).toBe(EXTRACTED_OFFSET)
    expect(payload.coordinate_start).toBe(EXTRACTED_OFFSET + 1)
    expect(payload.coordinate_end).toBe(EXTRACTED_END)
    expectConsistentCoordinateClaims(payload)
  })

  it("does not claim chromosome coordinates before any segment is loaded", async () => {
    seedDraft({})
    render(page(WINDOW))
    await waitFor(() => expect(hk.panelProps.length).toBeGreaterThan(0))

    const payload = await submitPayload()
    console.log("F15 un-extracted payload:", JSON.stringify({
      seqid: payload.coordinate_seqid, offset: payload.coordinate_offset,
      start: payload.coordinate_start, end: payload.coordinate_end,
    }))
    expectConsistentCoordinateClaims(payload)
    expect(payload.coordinate_seqid).toBeNull()
    expect(panelOffset()).toBe(0)
  })
})
