// @vitest-environment jsdom
// Evidence-honesty regression: a BLAST specificity result carries a top-level
// `warnings` list (primer3/web/services/blast_service.py:667-677, "R1-4") that
// explains *why* the evidence is incomplete — e.g. a single-strand search can
// never assemble a forward-plus/reverse-minus product, so every pair comes back
// as incomplete_pair with no amplicons. SpecificityPage used to render only the
// per-pair `report.warnings` of the *local* pair check, so this explanation
// never reached the user and the empty result looked like a finding rather than
// an unmeasured one.
//
// These tests render the real page; the assertion is on text the user can read.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"

const hk = vi.hoisted(() => ({ blastJob: { value: null }, blastMutate: vi.fn() }))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useBlastAvailability: () => ({ data: { available: true, version: "2.17.0+" }, isLoading: false }),
    useBlastSpecificity: () => ({ mutateAsync: hk.blastMutate, isPending: false }),
    useBowtieAvailability: () => ({ data: { available: false }, isLoading: false }),
    useBowtieSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useLocalSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false, data: null }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false, data: null }),
    useGenomes: () => ({ data: [{ genome_id: "g1", name: "Demo genome", indexed: true }] }),
    useJob: () => ({ data: hk.blastJob.value }),
    useSaveTemplate: () => ({ mutateAsync: vi.fn(), isPending: false }),
  }
})

const { default: SpecificityPage } = await import("@/features/specificity/SpecificityPage")

const STRAND_WARNING =
  "strand='plus' restricts blastn to a single strand, so no complete forward-plus/reverse-minus "
  + "product can be assembled: amplicons stays empty and the pair is reported incomplete_pair. "
  + "Use strand='both' for primer-pair specificity."

const STRAND_WARNING_PROBE = /restricts blastn to a single strand/

function makeJob({ warnings }) {
  return {
    status: "completed",
    result: {
      blast_version: "2.17.0+",
      source: "template",
      genome_id: "g1",
      warnings,
      summary: {
        pair_count: 1,
        specific_pairs: 0,
        on_target_pairs: 0,
        off_target_pairs: 0,
        incomplete_pairs: 1,
        multiple_binding_site_pairs: 0,
        truncated_hit_pairs: 0,
        off_target_hit_pairs: 0,
      },
      reports: [{
        pair_index: 0,
        pair_id: "p0",
        specific: false,
        status: "incomplete_pair",
        left_hits: [{ seqid: "chr1", start: 100, end: 120, strand: "plus", mismatches: 0 }],
        right_hits: [],
        amplicons: [],
        left_exact_hit_count: 1,
        right_exact_hit_count: 0,
      }],
    },
  }
}

async function renderBlast(warnings, lang = "en") {
  hk.blastJob.value = makeJob({ warnings })
  render(<LanguageProvider initialLang={lang}><SpecificityPage /></LanguageProvider>)
  // The BLAST card headline proves the result panel is on screen.
  await waitFor(() => expect(screen.getByText(lang === "zh" ? "NCBI BLAST+ 结果" : "NCBI BLAST+ results")).toBeTruthy())
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe("BLAST top-level warnings reach the user", () => {
  it("renders the single-strand search warning returned by the backend", async () => {
    await renderBlast([STRAND_WARNING])
    const node = screen.getByText(STRAND_WARNING_PROBE)
    console.log("BLAST warning rendered:", node.textContent)
    expect(node.textContent).toContain("Use strand='both' for primer-pair specificity.")
  })

  it("renders every warning in the list, not only the first", async () => {
    const second = "second warning: amplicon assembly was skipped for this job."
    await renderBlast([STRAND_WARNING, second])
    expect(screen.getByText(STRAND_WARNING_PROBE)).toBeTruthy()
    expect(screen.getByText(second)).toBeTruthy()
  })

  it("renders no warning block when the backend reports no warnings", async () => {
    // Discrimination control: an empty list must not produce an empty alert
    // box that would imply there *was* something to flag.
    await renderBlast([])
    expect(screen.queryByText(STRAND_WARNING_PROBE)).toBeNull()
    expect(screen.queryByText("Warning")).toBeNull()
  })

  it("honours an empty-string warning list from an older backend", async () => {
    // Older payloads omit the field entirely; an absent field must not crash
    // the page or fabricate a warning.
    hk.blastJob.value = makeJob({ warnings: undefined })
    render(<LanguageProvider initialLang="en"><SpecificityPage /></LanguageProvider>)
    await waitFor(() => expect(screen.getByText("NCBI BLAST+ results")).toBeTruthy())
    expect(screen.queryByText("Warning")).toBeNull()
  })
})
