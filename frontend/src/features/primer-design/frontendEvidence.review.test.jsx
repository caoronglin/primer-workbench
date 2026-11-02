// @vitest-environment jsdom
// Regression test for defects confirmed by the 2026-09-26 review (see docs/optimization/code-review-ablation-2026-09-26.md,
// docs/optimization/wave2-full-repo-review-2026-09-26.md).
// Covered findings: R5-6 (i18n $&), R5-7 (theme listener), R5-8 (incomplete_pair badge),
// R5-9 (export base), R5-10 (detached anchor), V7-extra-1 (dntp_conc 0.6).
//
// NAMING CONVENTION — a test whose name starts with "KNOWN DEFECT" asserts that
// the defect is STILL PRESENT: it documents current (wrong) behaviour so the
// regression is recorded, and it must be inverted when the defect is fixed.
// Such a test passing is not evidence that the behaviour is correct. Tests
// named otherwise assert intended behaviour. Nothing here is skipped and no
// coverage is removed.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider, t as staticT, useT } from "@/shared/lib/i18n"
import { ThemeProvider, useTheme } from "@/shared/hooks/useTheme"
import { getExportUrl, downloadExport } from "@/shared/api/hooks"

const hk = vi.hoisted(() => ({
  blastMutate: vi.fn(),
  exportMutate: vi.fn(),
  thermoMutate: vi.fn(),
  blastJob: { value: null },
  qualityMutate: vi.fn(),
}))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    useBlastAvailability: () => ({ data: { available: true, version: "2.17.0+" }, isLoading: false }),
    useBlastSpecificity: () => ({
      mutateAsync: (...args) => { console.log("V7 blastMutate invoked"); return hk.blastMutate(...args) },
      isPending: false,
    }),
    useBowtieAvailability: () => ({ data: { available: false }, isLoading: false }),
    useBowtieSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useLocalSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false, data: null }),
    useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false, data: null }),
    useGenomes: () => ({ data: [{ genome_id: "g1", name: "Demo genome", indexed: true }] }),
    useJob: () => ({ data: hk.blastJob.value }),
    useSaveTemplate: () => ({ mutateAsync: vi.fn(), isPending: false }),
    useThermoCheck: () => ({ mutateAsync: hk.thermoMutate, isPending: false }),
    useAnalysisExport: () => ({ mutateAsync: hk.exportMutate, isPending: false }),
    useQualityAnalyze: () => ({ mutateAsync: hk.qualityMutate, isPending: false }),
  }
})

const { default: SpecificityPage } = await import("@/features/specificity/SpecificityPage")
const { default: ThermoPage } = await import("@/features/thermo/ThermoPage")
const { default: QualityReviewPage } = await import("@/features/results/QualityReviewPage")
const { default: ResultsPanel } = await import("@/features/results/ResultsPanel")

/** Minimal single-pair result for the real ResultsPanel client-export path. */
const PANEL_PAIR = {
  pair_id: 0,
  left_seq: "ACGTACGTACGTACGT",
  right_seq: "TGCATGCATGCATGCA",
  left_length: 16,
  right_length: 16,
  left_start: 0,
  right_start: 40,
  product_size: 56,
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  delete window.__PRIMER_API_BASE__
})

/* ------------------------------------------------------------------ R5-6 */
// KNOWN DEFECT: i18n `t()` interpolates variables with String.replace and never
// escapes `$&`, `` $` ``, `$'` or `$$` in the *value*, so a file name containing
// them corrupts the rendered string. The two tests below assert the corrupted
// output; invert them when the interpolation is escaped.
describe("KNOWN DEFECT (R5-6) t() replacement-string expansion", () => {
  function Probe({ value, name }) {
    const t = useT()
    return <span data-testid={name}>{t("upload.fileReady", { name: value, size: "1 KB" })}</span>
  }

  it("KNOWN DEFECT: $& in a variable value expands to the matched placeholder literal", () => {
    // Baseline: plain String.replace semantics, no React involved.
    expect("Selected {name} ({size})".replace(/\{name\}/g, "a$&b")).toBe("Selected a{name}b ({size})")

    render(
      <LanguageProvider initialLang="en">
        <Probe name="amp" value="a$&b" />
      </LanguageProvider>,
    )
    const out = screen.getByTestId("amp").textContent
    console.log("V7 i18n $& output:", out)
    // Wrong on purpose: the value should render literally as "a$&b".
    expect(out).toBe("Selected a{name}b (1 KB)")
  })

  it("KNOWN DEFECT: $` leaks the text preceding the match", () => {
    render(
      <LanguageProvider initialLang="en">
        <Probe name="tick" value="x$`y" />
      </LanguageProvider>,
    )
    const out = screen.getByTestId("tick").textContent
    console.log("V7 i18n $` output:", out)
    expect(out).not.toBe("Selected x$`y (1 KB)")
    expect(out).toBe("Selected xSelected y (1 KB)")
  })

  it("the plain static helper is unaffected (no vars)", () => {
    expect(staticT("upload.fileReady", "en")).toContain("{name}")
  })
})

/* ------------------------------------------------------------------ R5-7 */
// KNOWN DEFECT: ThemeProvider mounts its persistence effect *before* the
// system-preference effect, so `primer3-theme` is always already written by the
// time the listener effect reads it (useTheme.jsx:99 early-returns). The
// `(prefers-color-scheme: dark)` change listener is therefore never registered
// and a live system theme change is ignored. The tests below assert the
// behaviour the code actually has — invert them when useTheme is fixed.
describe("KNOWN DEFECT (R5-7) useTheme never registers the system listener", () => {
  function makeMedia(matches) {
    const listeners = []
    const mql = {
      matches,
      addEventListener: vi.fn((type, fn) => listeners.push(fn)),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
    }
    return { mql, listeners }
  }

  function Probe() {
    const { theme } = useTheme()
    return <span data-testid="theme">{theme}</span>
  }

  beforeEach(() => { window.localStorage.clear() })

  it("a cold mount consults matchMedia but registers no listener, so a system flip is ignored", () => {
    const { mql, listeners } = makeMedia(false)
    const matchMedia = vi.fn(() => mql)
    window.matchMedia = matchMedia
    render(<ThemeProvider><Probe /></ThemeProvider>)
    console.log("V7 stored theme:", window.localStorage.getItem("primer3-theme"),
      "| addEventListener calls:", mql.addEventListener.mock.calls.length)
    // The media query really is consulted, so a "missing API" bug would fail here.
    expect(matchMedia).toHaveBeenCalledWith("(prefers-color-scheme: dark)")
    // ...yet the change listener is genuinely absent.
    expect(listeners).toHaveLength(0)
    expect(mql.addEventListener).toHaveBeenCalledTimes(0)
    // Behavioural consequence: a dark system preference is not followed. If the
    // listener were registered this would become "dark" and the test would fail.
    act(() => { listeners.forEach((fn) => fn({ matches: true })) })
    expect(screen.getByTestId("theme").textContent).toBe("light")
  })

  it("an explicit stored theme outranks the system preference and attaches no listener", () => {
    // Intended behaviour (independent of the defect above): an explicit choice
    // wins over the OS preference. The system reports dark here; the stored
    // "light" must survive.
    window.localStorage.setItem("primer3-theme", "light")
    const { mql, listeners } = makeMedia(true)
    window.matchMedia = vi.fn(() => mql)
    render(<ThemeProvider><Probe /></ThemeProvider>)
    console.log("V7 addEventListener calls on warm mount:", mql.addEventListener.mock.calls.length)
    expect(mql.addEventListener).toHaveBeenCalledTimes(0)
    expect(listeners).toHaveLength(0)
    act(() => { listeners.forEach((fn) => fn({ matches: true })) })
    expect(screen.getByTestId("theme").textContent).toBe("light")
  })

  it("control: with the persistence write blocked, the same mount effect does register the listener", () => {
    // Proves the registration path itself works and that the early-return —
    // not a missing API or a broken mock — is what blocks it. Blocking
    // Storage.setItem keeps storage empty when the listener effect reads it.
    const { mql, listeners } = makeMedia(false)
    window.matchMedia = vi.fn(() => mql)
    const persist = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {})
    try {
      render(<ThemeProvider><Probe /></ThemeProvider>)
    } finally {
      persist.mockRestore()
    }
    expect(mql.addEventListener).toHaveBeenCalledTimes(1)
    expect(listeners).toHaveLength(1)
    act(() => { listeners[0]({ matches: true }) })
    expect(screen.getByTestId("theme").textContent).toBe("dark")
  })
})

/* ------------------------------------------------------------------ R5-8 */
// FIXED in this round: `specific === false` + `status === "incomplete_pair"`
// used to render the destructive "Potential off-target" badge (and the raw
// `incomplete_pair` token) even though the pair was never evaluated. These
// assertions are the inverted form of the original pin-defect tests.
describe("R5-8 incomplete_pair BLAST badge (fixed)", () => {
  const incompleteReport = {
    pair_index: 0,
    pair_id: "p0",
    specific: false,
    status: "incomplete_pair",
    left_hits: [{ seqid: "chr1", start: 100, end: 120, strand: "plus", mismatches: 0 }],
    right_hits: [],
    amplicons: [],
    left_exact_hit_count: 1,
    right_exact_hit_count: 0,
    on_target_amplicon_count: 0,
    off_target_amplicon_count: 0,
  }

  async function renderBlastResult(lang) {
    hk.blastJob.value = {
      status: "completed",
      result: {
        blast_version: "2.17.0+",
        summary: { pair_count: 1, specific_pairs: 0, on_target_pairs: 0, off_target_pairs: 0, incomplete_pairs: 1, multiple_binding_site_pairs: 0, truncated_hit_pairs: 0, off_target_hit_pairs: 0 },
        reports: [incompleteReport],
      },
    }
    render(<LanguageProvider initialLang={lang}><SpecificityPage /></LanguageProvider>)
    await waitFor(() => expect(screen.getByText(lang === "zh" ? "引物对不完整" : "Incomplete pair")).toBeTruthy())
  }

  it("labels an incomplete pair as incomplete evidence, never as a confirmed off-target", async () => {
    await renderBlastResult("zh")
    const badge = screen.getByText("引物对不完整")
    console.log("R5-8 badge class:", badge.className)
    // Evidence honesty: `specific === false` on an incomplete_pair means the
    // pair could not be evaluated, not that it was shown to be off-target.
    expect(badge.className).toContain("--warn")
    expect(badge.className).not.toContain("--danger")
    // No badge may claim a confirmed off-target for this pair.
    const offTargetBadges = screen.queryAllByText("潜在非特异")
      .filter((el) => (el.className || "").includes("--danger"))
    expect(offTargetBadges).toHaveLength(0)
  })

  it("renders the translated status label instead of the raw English enum", async () => {
    await renderBlastResult("zh")
    expect(screen.queryByText(/incomplete_pair/)).toBeNull()
    // The summary metric label is still "潜在非特异"; only the pair badge and
    // the pair-status line changed.
    expect(screen.getByText("引物对不完整")).toBeTruthy()
  })

  it("counts the incomplete pair separately in the summary metrics", async () => {
    await renderBlastResult("en")
    // Real render assertion: the "Incomplete pairs" metric must show 1.
    const metricRoot = screen.getByText("Incomplete pairs").closest("div.rounded-md")
    expect(metricRoot).toBeTruthy()
    expect(metricRoot.textContent).toContain("1")
    expect(metricRoot.textContent).not.toContain("0")
  })
})

/* ------------------------------------------------------------------ R5-9 */
// KNOWN DEFECT: export URLs are built from the Vite base alone and ignore
// `window.__PRIMER_API_BASE__`, so exports break whenever the API is served
// from a different origin. The tests below assert that base-less URL; invert
// them when the export path honours the configured API base.
describe("KNOWN DEFECT (R5-9) export URL base", () => {
  it("getExportUrl ignores window.__PRIMER_API_BASE__", () => {
    window.__PRIMER_API_BASE__ = "http://127.0.0.1:4321/"
    const url = getExportUrl("job-1", "csv")
    console.log("V7 export url:", url)
    expect(url).toBe("/api/v1/exports/job-1?format=csv")
    expect(url.startsWith("http://127.0.0.1:4321")).toBe(false)
  })

  it("downloadExport navigates to that same base-less URL", () => {
    window.__PRIMER_API_BASE__ = "http://127.0.0.1:4321/"
    let clickedHref = null
    const spy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () { clickedHref = this.href })
    downloadExport("job-abcdefgh", "csv")
    spy.mockRestore()
    console.log("V7 download href:", clickedHref)
    expect(clickedHref).toContain("/api/v1/exports/job-abcdefgh")
    expect(clickedHref).not.toContain("4321")
  })
})

/* ------------------------------------------------- V7-extra-1 (not in R5) */
describe("V7-extra-1 QualityReviewPage dntp_conc engine default", () => {
  it("auto-analysis leaves dntp_conc to the backend/engine default", async () => {
    // Keep the mutation pending on purpose: this test only asserts the request
    // payload, and a resolved value without a complete analysis shape would send
    // the result render into `result.thermodynamics.left` (undefined) after the
    // test finished, leaking an unhandled exception into the whole run.
    hk.qualityMutate.mockReturnValue(new Promise(() => {}))
    render(
      <LanguageProvider initialLang="en">
        <QualityReviewPage initialLeft="ACGTACGTACGTACGTACGT" initialRight="TGCATGCATGCATGCATGCA" />
      </LanguageProvider>,
    )
    await waitFor(() => expect(hk.qualityMutate).toHaveBeenCalled())
    const payload = hk.qualityMutate.mock.calls[0][0]
    console.log("V7-extra quality payload dntp:", payload.dntp_conc, "| mv/dv:", payload.mv_conc, payload.dv_conc)
    expect(payload.dntp_conc).toBeUndefined()
    // The wire body must not carry the field at all, so the backend keeps its
    // `PRIMER_LEGACY_DNTP`-aware default (0.25 / 0.6) instead of being overridden.
    expect(JSON.stringify(payload)).not.toContain("dntp_conc")
    expect(payload.mv_conc).toBe(50)
    expect(payload.dv_conc).toBe(1.5)
  })

  it("submits an explicit dntp_conc when the user provides one", async () => {
    hk.qualityMutate.mockReturnValue(new Promise(() => {}))
    render(
      <LanguageProvider initialLang="en">
        <QualityReviewPage initialLeft="ACGTACGTACGTACGTACGT" initialRight="TGCATGCATGCATGCATGCA" />
      </LanguageProvider>,
    )
    await waitFor(() => expect(hk.qualityMutate).toHaveBeenCalled())
    const input = document.querySelector("#quality-dntp-conc")
    expect(input.value).toBe("")
    fireEvent.change(input, { target: { value: "0.25" } })
    fireEvent.click(screen.getByRole("button", { name: /Analyze quality/ }))
    await waitFor(() => expect(hk.qualityMutate.mock.calls.length).toBeGreaterThan(1))
    const payload = hk.qualityMutate.mock.calls.at(-1)[0]
    console.log("V7-extra explicit dntp payload:", payload.dntp_conc)
    expect(payload.dntp_conc).toBe(0.25)
  })
})

/* ------------------------------------------------------------------ R5-10 */
// KNOWN DEFECT: ThermoPage clicks a detached anchor and revokes the object URL
// synchronously, so the download can be dropped by the browser. The test below
// asserts that lifetime; invert it when the anchor is appended first.
describe("KNOWN DEFECT (R5-10) Thermo export anchor lifetime", () => {
  it("KNOWN DEFECT: clicks an anchor that is not in the document, then revokes synchronously", async () => {
    hk.thermoMutate.mockResolvedValue({ tm: 60 })
    hk.exportMutate.mockResolvedValue({ blob: new Blob(["x"]), filename: "thermo.xlsx" })
    const anchors = []
    const spy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
      anchors.push({ inDocument: document.body.contains(this), href: this.href })
    })
    const revoke = vi.fn()
    window.URL.createObjectURL = vi.fn(() => "blob:thermo")
    window.URL.revokeObjectURL = revoke

    render(<LanguageProvider initialLang="en"><ThermoPage /></LanguageProvider>)
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "ACGTACGTACGT" } })
    fireEvent.click(screen.getByRole("button", { name: /Run check/ }))
    await waitFor(() => expect(hk.thermoMutate).toHaveBeenCalled())
    fireEvent.click(await screen.findByRole("button", { name: /Excel|Export/i }))
    await waitFor(() => expect(anchors.length).toBe(1))
    spy.mockRestore()
    console.log("V7 thermo anchor:", JSON.stringify(anchors[0]), "| revoke calls:", revoke.mock.calls.length)
    expect(anchors[0].inDocument).toBe(false)
    expect(revoke).toHaveBeenCalledTimes(1)
  })

  it("contrast: the real ResultsPanel client export appends the anchor before clicking", async () => {
    // Real render of the other in-repo export path. No static string matching:
    // the download anchor must be inside document.body at click time (jsdom
    // only fires the click default action for attached anchors).
    const attached = []
    window.URL.createObjectURL = vi.fn(() => "blob:results")
    window.URL.revokeObjectURL = vi.fn()
    const spy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
      attached.push(document.body.contains(this))
    })
    render(
      <LanguageProvider initialLang="en">
        <ResultsPanel result={{ sequence_name: "chr1", sequence_id: "s1", pairs: [PANEL_PAIR] }} />
      </LanguageProvider>,
    )
    fireEvent.click(screen.getByRole("button", { name: /Download results/ }))
    fireEvent.click(screen.getByRole("menuitem", { name: /Export CSV/ }))
    await waitFor(() => expect(attached).toHaveLength(1))
    spy.mockRestore()
    console.log("R5-10 contrast: ResultsPanel anchor in document:", attached[0])
    expect(attached[0]).toBe(true)
  })
})
