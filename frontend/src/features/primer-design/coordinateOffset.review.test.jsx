// @vitest-environment jsdom
// Regression test for a defect confirmed by the 2026-09-26 review (see
// docs/optimization/code-review-ablation-2026-09-26.md,
// docs/optimization/wave2-full-repo-review-2026-09-26.md).
// Covered findings:
//   R5-2 / W2 #12 (coordinate_offset zeroed while the loaded template is
//   unchanged) — the two lifecycle assertions below must keep passing.
//   R5-12 (dangling aria-describedby, P3 a11y hygiene) — fixed by F15
//   (2026-09-26): the interval inputs now reference the conditionally mounted
//   `#coordinate-interval-error` only while it is mounted. The two assertions
//   deleted by F9 are restored here in their corrected (green) form.
//
// The coordinate-claim invariant itself (a payload may only advertise
// `coordinate_seqid` when `coordinate_offset`/`coordinate_start`/`end`
// describe the loaded template) is covered by
// coordinateConsistency.review.test.jsx.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

const hk = vi.hoisted(() => ({
  designMutate: vi.fn(),
  regionMutate: vi.fn(),
  panelProps: [],
}))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null })
  return {
    ...actual,
    useDesignPrimers: () => ({ mutateAsync: hk.designMutate, isPending: false }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useGenomes: () => query([{ genome_id: "g1", name: "Demo genome", indexed: true, seqids: ["chr1"] }]),
    useGenome: () => query({ genome_id: "g1", name: "Demo genome", indexed: true, seqids: ["chr1"], has_repeat: false }),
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

vi.mock("./ResultsPanel", async () => {
  const React = await import("react")
  return { default: () => React.createElement("div", { "data-testid": "results" }) }
})

const { default: PrimerDesignPage } = await import("./PrimerDesignPage")

const WINDOW = "ACGT".repeat(250)
const EXTRACTED_OFFSET = 99500

function seedDraft(extra) {
  window.localStorage.setItem("primer3-design-draft-v1", JSON.stringify({
    genome_id: "g1",
    coordinate_mode: true,
    coordinate_seqid: "chr1",
    coordinate_position: 100001,
    coordinate_upstream: 500,
    coordinate_downstream: 500,
    sequence: WINDOW,
    ...extra,
  }))
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  hk.panelProps.length = 0
  window.localStorage.clear()
})

describe("V7 R5-2 coordinate_offset lifecycle", () => {
  beforeEach(() => {
    hk.designMutate.mockResolvedValue({ pairs: [], metrics: {} })
    hk.regionMutate.mockResolvedValue({
      sequence: WINDOW, start: EXTRACTED_OFFSET, end: 100500, length: 1000,
      position: 100001, target_start: 500, target_length: 1,
    })
  })

  function panelOffset() { return hk.panelProps.at(-1)?.coordinateOffset }

  it("keeps the loaded extraction offset when only the position field changes", async () => {
    seedDraft({})
    const { container } = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    await waitFor(() => expect(hk.panelProps.length).toBeGreaterThan(0))
    expect(panelOffset()).toBe(0)

    fireEvent.click(screen.getByRole("button", { name: /Extract region/i }))
    await waitFor(() => expect(hk.regionMutate).toHaveBeenCalled())
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))
    const seqAfterExtract = container.querySelector("#design-sequence").value
    console.log("V7 offset after extract:", panelOffset())

    fireEvent.change(container.querySelector("#coordinate-position"), { target: { value: "100002" } })
    // The loaded template is byte-identical, so its genomic offset still
    // describes it: editing the field only changes the *next* extraction.
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))
    console.log("V7 offset after position edit:", panelOffset(),
      "| sequence byte-identical:", container.querySelector("#design-sequence").value === seqAfterExtract)
    expect(container.querySelector("#design-sequence").value).toBe(seqAfterExtract)
  })

  it("submits the loaded coordinate_offset together with coordinate_seqid", async () => {
    seedDraft({})
    const { container } = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    await waitFor(() => expect(hk.panelProps.length).toBeGreaterThan(0))
    fireEvent.click(screen.getByRole("button", { name: /Extract region/i }))
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))
    fireEvent.change(container.querySelector("#coordinate-position"), { target: { value: "100002" } })
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))

    fireEvent.click(screen.getByRole("button", { name: /Design Primers/i }))
    await waitFor(() => expect(hk.designMutate).toHaveBeenCalled())
    const payload = hk.designMutate.mock.calls[0][0]
    console.log("V7 design payload offset/seqid:", payload.coordinate_offset, payload.coordinate_seqid)
    expect(payload.coordinate_offset).toBe(EXTRACTED_OFFSET)
    expect(payload.coordinate_seqid).toBe("chr1")
    expect(payload.sequence.length).toBe(1000)
    // F15 ND-3: the interval fields must describe the same segment as the
    // offset (1-based inclusive start/end of the loaded template).
    expect(payload.coordinate_start).toBe(EXTRACTED_OFFSET + 1)
    expect(payload.coordinate_end - payload.coordinate_start + 1).toBe(payload.sequence.length)
  })

  it("custom-range extraction keeps the fresh offset after the interval is re-keyed", async () => {
    // position must sit inside the custom interval for the selection to resolve.
    seedDraft({ coordinate_custom_range: true, coordinate_position: 150, coordinate_interval_start: 100, coordinate_interval_end: 200 })
    const { container } = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    await waitFor(() => expect(container.querySelector("#coordinate-interval-start")).toBeTruthy())
    expect(container.querySelector("#coordinate-interval-error")).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: /Extract region/i }))
    await waitFor(() => expect(hk.regionMutate).toHaveBeenCalled())
    // Extraction rewrites the interval fields (line 921-924); that rewrite must
    // not zero the offset it just installed for the loaded segment.
    await waitFor(() => expect(container.querySelector("#coordinate-interval-start").value).toBe("99501"))
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))
    console.log("V7 offset after custom extract:", panelOffset(),
      "| interval now:", container.querySelector("#coordinate-interval-start").value,
      container.querySelector("#coordinate-interval-end").value)
    expect(container.querySelector("#design-sequence").value).toBe(WINDOW)
  })

  it("drops the offset only when the sequence itself is replaced", async () => {
    seedDraft({})
    const { container } = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    await waitFor(() => expect(hk.panelProps.length).toBeGreaterThan(0))
    fireEvent.click(screen.getByRole("button", { name: /Extract region/i }))
    await waitFor(() => expect(panelOffset()).toBe(EXTRACTED_OFFSET))

    // Typing a different template invalidates the loaded segment, so the
    // genomic offset must be released rather than mislabelled.
    fireEvent.change(container.querySelector("#design-sequence"), { target: { value: "ACGT".repeat(100) } })
    await waitFor(() => expect(panelOffset()).toBe(0))
    console.log("V7 offset after sequence replacement:", panelOffset())
  })
})

// ---------------------------------------------------------------------------
// R5-12 (P3 a11y hygiene), fixed by F15. The two `it(...)` blocks below replace
// the defect-asserting probes F9 deleted. The invariant is the ARIA one, not the
// DOM shape: every id listed in `aria-describedby` must resolve to a mounted
// element.
// ---------------------------------------------------------------------------
describe("V7 R5-12 custom interval aria-describedby", () => {
  function danglingReferences(container) {
    const referenced = new Set()
    container.querySelectorAll("#coordinate-interval-start, #coordinate-interval-end").forEach((input) => {
      const describedBy = input.getAttribute("aria-describedby") || ""
      describedBy.split(/\s+/).filter(Boolean).forEach((id) => referenced.add(id))
    })
    return [...referenced].filter((id) => !container.querySelector(`#${id}`))
  }

  it("does not reference a mounted-out error node while the interval is valid", async () => {
    seedDraft({ coordinate_custom_range: true, coordinate_position: 150, coordinate_interval_start: 100, coordinate_interval_end: 200 })
    const { container } = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    await waitFor(() => expect(container.querySelector("#coordinate-interval-start")).toBeTruthy())
    expect(container.querySelector("#coordinate-interval-error")).toBeNull()
    const describedBy = container.querySelector("#coordinate-interval-start").getAttribute("aria-describedby")
    console.log("V7 aria-describedby:", describedBy, "| dangling:", JSON.stringify(danglingReferences(container)))
    expect(danglingReferences(container)).toEqual([])
    expect(describedBy).not.toContain("coordinate-interval-error")
    // The always-mounted hint stays referenced.
    expect(describedBy).toContain("coordinate-custom-interval-hint")
  })

  it("references the error node once the interval is invalid (and only then)", async () => {
    seedDraft({ coordinate_custom_range: true, coordinate_position: 150, coordinate_interval_start: 200, coordinate_interval_end: 100 })
    const { container } = render(<LanguageProvider initialLang="en"><PrimerDesignPage /></LanguageProvider>)
    await waitFor(() => expect(container.querySelector("#coordinate-interval-error")).toBeTruthy())
    const describedBy = container.querySelector("#coordinate-interval-end").getAttribute("aria-describedby") || ""
    console.log("V7 aria-describedby when invalid:", describedBy, "| dangling:", JSON.stringify(danglingReferences(container)))
    expect(describedBy).toContain("coordinate-interval-error")
    expect(danglingReferences(container)).toEqual([])
  })
})
