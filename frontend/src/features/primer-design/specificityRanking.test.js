import { describe, expect, it } from "vitest"
import {
  blastSpecificityScore,
  mergeCombinedSpecificityReports,
  mergeSpecificityReports,
  scoreComponents,
} from "./specificityRanking"

const validation = {
  components: {
    primer3: 100, template_match: 100, tm: 100, gc: 100, product_size: 100,
    thermodynamics: 100, sequence_complexity: 100, terminal_gc: 100,
  },
  checks: { thermo_risks: [] },
}

describe("specificityRanking", () => {
  it("uses pair_id rather than report position when keys are out of order", () => {
    const merged = mergeSpecificityReports(
      [{ pair_id: "target-a", validation }, { pair_id: "target-b", validation }],
      { engine: "NCBI BLAST+", reports: [
        { pair_id: "target-b", left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true },
        { pair_id: "unknown", left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: false },
      ] },
    )

    expect(merged.find((pair) => pair.pair_id === "target-a").validation_status).toBe("not_screened")
    expect(merged.find((pair) => pair.pair_id === "target-b").specificity.product_count).toBe(1)
    expect(merged.reportWarning).toMatchObject({
      code: "specificity_report_missing",
      candidate_count: 2,
      matched_count: 1,
      missing_count: 1,
      extra_report_count: 1,
      unmatched_pair_ids: ["target-a"],
    })
  })

  it("rejects a candidate whose truncated hit list already proves non-specificity", () => {
    // 100 sites reached the site cap: the score is an upper bound and it is
    // already a hard fail, so the candidate must be rejected instead of staying
    // in "pending specificity verification" forever.
    const report = {
      pair_id: 1, status: "multiple_binding_sites",
      left_match_count: 100, right_match_count: 11, product_count: 1,
      left_hits: [{}], right_hits: [{}], amplicons: [{}],
      left_hits_truncated: true, right_hits_truncated: false,
    }
    const score = blastSpecificityScore(report)
    expect(score).not.toBeNull()
    expect(score).toBeLessThan(45)

    const merged = mergeSpecificityReports([{ pair_id: 1, validation }],
      { engine: "NCBI BLAST+", reports: [report] })
    expect(merged[0].validation_status).toBe("fail")
    expect(merged[0].validation.checks.hard_fail).toBe(true)
    expect(merged[0].validation.checks.hard_fail_reasons).toContain("blast_truncated_non_specific")
  })

  it("keeps truncated evidence unscored when it cannot prove a fail", () => {
    // One site per primer and one amplicon, but the amplicon list was clipped:
    // the boundary proves nothing, so the candidate stays not_screened.
    const report = {
      pair_id: 1, status: "single_amplicon",
      left_match_count: 1, right_match_count: 1, product_count: 1,
      left_hits: [{}], right_hits: [{}], amplicons: [{}],
      amplicons_truncated: true,
    }
    expect(blastSpecificityScore(report)).toBeNull()
    const merged = mergeSpecificityReports([{ pair_id: 1, validation }],
      { engine: "NCBI BLAST+", reports: [report] })
    expect(merged[0].validation_status).toBe("not_screened")
    expect(merged[0].validation.checks.hard_fail).toBe(false)
  })

  it("does not warn when extra screening-pool reports cover every returned candidate", () => {
    // The backend screens screening_candidates (here 30) but returns 3 pairs;
    // only a returned candidate without a report is missing evidence.
    const reports = Array.from({ length: 30 }, (_, index) => ({
      pair_id: index,
      left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true,
    }))
    const merged = mergeSpecificityReports(
      [{ pair_id: 0, validation }, { pair_id: 1, validation }, { pair_id: 2, validation }],
      { engine: "NCBI BLAST+", reports },
    )

    expect(merged).toHaveLength(3)
    expect(merged.every((pair) => pair.validation_status === "pass")).toBe(true)
    expect(merged.reportWarning ?? null).toBeNull()
  })

  it("warns only when a returned candidate has no report (pool size is irrelevant)", () => {
    const reports = Array.from({ length: 30 }, (_, index) => ({
      pair_id: index,
      left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true,
    }))
    const merged = mergeSpecificityReports(
      [{ pair_id: 0, validation }, { pair_id: 1, validation }, { pair_id: 99, validation }],
      { engine: "NCBI BLAST+", reports },
    )

    expect(merged.reportWarning).toMatchObject({
      code: "specificity_report_missing",
      candidate_count: 3,
      report_count: 30,
      matched_count: 2,
      missing_count: 1,
      extra_report_count: 28,
      unmatched_pair_ids: ["99"],
    })
    expect(merged.reportWarning.message.zh).toContain("未检测")
    expect(merged.reportWarning.message.en).toContain("not screened")
  })

  it("marks candidates without a report not_screened and warns on count mismatch", () => {
    const merged = mergeSpecificityReports(
      [{ pair_id: 1, validation }, { pair_id: 2, validation }, { pair_id: 3, validation }],
      { engine: "NCBI BLAST+", reports: [
        { pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true },
      ] },
    )

    expect(merged.map((pair) => pair.pair_id)).toEqual([1, 2, 3])
    expect(merged.slice(1).every((pair) => pair.validation_status === "not_screened")).toBe(true)
    expect(merged.reportWarning).toMatchObject({
      code: "specificity_report_missing", candidate_count: 3, report_count: 1,
      matched_count: 1, missing_count: 2, extra_report_count: 0,
    })
    expect(merged.reportWarning.message.zh).toContain("未检测")
    expect(merged.reportWarning.message.en).toContain("not screened")
  })

  it("uses an explicit fallback and renormalizes missing score components", () => {
    expect(scoreComponents({ primer3: 100, tm: null }, { primer3: 0.2, tm: 0.8 }, { fallback: null })).toBe(100)
    expect(scoreComponents({ primer3: 100, tm: null }, { primer3: 0.2, tm: 0.8 }, { fallback: 50 })).toBe(60)
  })

  it("lets the authoritative BLAST verdict govern an unscreened Bowtie report", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }],
      { requested_engines: ["Bowtie 1", "NCBI BLAST+"], engine_status: { "Bowtie 1": "completed", "NCBI BLAST+": "completed" },
        results: [
          { engine: "Bowtie 1", reports: [{ pair_id: 1, status: "not_screened", pair_score: 0 }] },
          { engine: "NCBI BLAST+", reports: [{ pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true }] },
        ] },
    )
    expect(merged[0].validation_status).not.toBe("not_screened")
    expect(merged[0].validation_score).not.toBeNull()
    expect(merged[0].validation.checks.specificity_evidence.authority).toBe("NCBI BLAST+")
    expect(merged[0].validation.checks.specificity_evidence.unscreened_engines).toEqual([])
    expect(merged[0].bowtie.status).toBe("not_screened")
  })

  it("still marks a present-but-unclassified Bowtie report as BLAST-authoritative", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }],
      { requested_engines: ["Bowtie 1", "NCBI BLAST+"], engine_status: { "Bowtie 1": "completed", "NCBI BLAST+": "completed" },
        results: [
          { engine: "Bowtie 1", reports: [{ pair_id: 1, target_status: "unclassified", pair_score: 100 }] },
          { engine: "NCBI BLAST+", reports: [{ pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true }] },
        ] },
    )
    expect(merged[0].validation_status).not.toBe("not_screened")
    expect(merged[0].validation.checks.specificity_evidence.authority).toBe("NCBI BLAST+")
  })

  it("keeps BLAST-screened candidates verified when the Bowtie report is missing", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }],
      { requested_engines: ["Bowtie 1", "NCBI BLAST+"], engine_status: { "Bowtie 1": "completed", "NCBI BLAST+": "completed" },
        results: [
          { engine: "NCBI BLAST+", reports: [{ pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true }] },
        ] },
    )
    expect(merged[0].validation_status).toBe("pass")
    expect(merged[0].bowtie.missing).toBe(true)
    expect(merged[0].validation.checks.specificity_evidence.authority).toBe("NCBI BLAST+")
    expect(merged[0].validation_score).not.toBeNull()
  })

  it("uses the BLAST score while keeping Bowtie's score outside the ranking", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }],
      { requested_engines: ["Bowtie 1", "NCBI BLAST+"], engine_status: { "Bowtie 1": "completed", "NCBI BLAST+": "completed" },
        results: [
          { engine: "Bowtie 1", reports: [{ pair_id: 1, status: "warning", on_target_amplicon_count: 0, off_target_amplicon_count: 1, pair_score: 40 }] },
          { engine: "NCBI BLAST+", reports: [{ pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true }] },
        ] },
    )
    const pair = merged[0]
    expect(pair.specificity_conflict).toBe(false)
    expect(pair.validation.components.specificity).toBe(100)
    expect(pair.validation.checks.specificity_evidence.blast_score).toBe(100)
    expect(pair.validation.checks.specificity_evidence.bowtie_score).toBeNull()
    expect(pair.validation.checks.specificity_evidence.authority).toBe("NCBI BLAST+")
    expect(pair.bowtie.pair_score).toBe(40)
  })

  it("keeps the conservative merge when BLAST did not screen the pair", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }],
      { requested_engines: ["Bowtie 1", "NCBI BLAST+"], engine_status: { "Bowtie 1": "completed", "NCBI BLAST+": "completed" },
        results: [
          { engine: "Bowtie 1", reports: [{ pair_id: 1, status: "warning", on_target_amplicon_count: 1, off_target_amplicon_count: 0, pair_score: 100 }] },
          { engine: "NCBI BLAST+", reports: [{ pair_id: 1, status: "not_screened" }] },
        ] },
    )
    expect(merged[0].validation_status).toBe("not_screened")
    expect(merged[0].validation.checks.specificity_evidence.authority).toBe(null)
  })

  it("uses BLAST score, rejects multiple products, and ranks not_screened last", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }, { pair_id: 2, validation }, { pair_id: 3, validation }],
      { results: [
        { engine: "Bowtie 1", reports: [
          { pair_id: 1, on_target_amplicon_count: 1, off_target_amplicon_count: 0, pair_score: 100 },
          { pair_id: 2, on_target_amplicon_count: 1, off_target_amplicon_count: 0, pair_score: 100 },
        ] },
        { engine: "NCBI BLAST+", reports: [
          { pair_id: 1, left_hits: [{}], right_hits: [{}], amplicons: [{}], specific: true },
          { pair_id: 2, left_hits: [{}, {}], right_hits: [{}], amplicons: [{}, {}], specific: false },
        ] },
      ] },
    )

    const pair1 = merged.find((pair) => pair.pair_id === 1)
    const pair2 = merged.find((pair) => pair.pair_id === 2)
    const pair3 = merged.find((pair) => pair.pair_id === 3)
    expect(pair1.specificity_conflict).toBe(false)
    expect(pair2.validation.components.specificity).toBe(33.33)
    expect(pair2.validation_status).toBe("fail")
    expect(pair2.validation.checks.hard_fail).toBe(true)
    expect(pair2.validation.checks.hard_fail_reasons).toContain("product_count_gt_one")
    expect(pair2.validation.checks.specificity_evidence.blast_score).toBe(33.33)
    expect(pair2.validation.checks.specificity_evidence.bowtie_score).toBeNull()
    expect(pair2.validation.components).not.toHaveProperty("bowtie")
    expect(pair3.validation_status).toBe("not_screened")
    expect(merged.map((pair) => pair.pair_id)).toEqual([1, 3, 2])
    expect(merged.at(-1).pair_id).toBe(2)
    expect(pair2.recommendation_tier).toBe("rejected")
    expect(pair2.recommendation_eligible).toBe(false)
  })

  it("does not recommend a candidate when one requested engine failed", () => {
    const merged = mergeCombinedSpecificityReports(
      [{ pair_id: 1, validation }],
      {
        requested_engines: ["Bowtie 1", "NCBI BLAST+"],
        engine_status: { "Bowtie 1": "completed", "NCBI BLAST+": "failed" },
        results: [{
          engine: "Bowtie 1",
          reports: [{
            pair_id: 1,
            status: "pass",
            pair_score: 100,
            target_status: "expected_size_match",
            on_target_amplicon_count: 1,
            off_target_amplicon_count: 0,
          }],
        }],
      },
    )

    expect(merged[0].validation_status).toBe("not_screened")
    expect(merged[0].recommendation_tier).toBe("pending")
    expect(merged[0].recommendation_eligible).toBe(false)
    expect(merged[0].verification_score).toBeNull()
    expect(merged[0].exclusion_reasons).toContain("engine_failed:NCBI BLAST+")
  })
})
