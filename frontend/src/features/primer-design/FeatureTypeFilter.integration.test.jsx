// @vitest-environment jsdom
// P2-i: the context map's type filter. The option list comes from the P2-h
// catalog (whole-selection counts), the filter itself reuses the existing
// `type` query parameter, and repeat stays a track rather than a type.
// Assembly level: a real QueryClient, the real hooks and the real panel; only
// the transport (`apiClient.get`) is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { useState } from "react"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { apiClient } from "@/shared/api/client"
import { useGenomeFeatures, useGenomeFeatureTypes, useGenomeRegionWindow } from "@/shared/api/hooks"
import { LanguageProvider } from "@/shared/lib/i18n"
import { mapContextFeatures } from "./PrimerDesignPage"
import GenomeContextPanel from "./GenomeContextPanel"

const clients = []
const PAGE_SIZE = 500
const scope = { genomeId: "gA", seqid: "chr1", start: 1, end: 10000 }
const window_ = { seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 }

const CATALOG = {
  genome_id: scope.genomeId,
  genome_name: "ref.fa",
  track: "reference",
  seqid: scope.seqid,
  annotation_revision: "gff:abc123",
  types: [
    { type: "gene", count: 120 },
    { type: "CDS", count: 340 },
    { type: "exon", count: 340 },
    { type: "custom_wobble", count: 7 },
  ],
  total: 807,
  available: true,
  rebuild_required: false,
  note: "",
}

const gene = (id, index) => ({ feature_id: id, seqid: scope.seqid, type: "gene", start: 200 + index * 10, end: 260 + index * 10 })
const cds = (id, index) => ({ feature_id: id, seqid: scope.seqid, type: "CDS", start: 200 + index * 10, end: 260 + index * 10 })

function featurePage({ page, total, make }) {
  const start = (page - 1) * PAGE_SIZE
  const count = Math.max(0, Math.min(PAGE_SIZE, total - start))
  return {
    items: Array.from({ length: count }, (_, index) => make(`${page}-${index}`, start + index)),
    total,
    offset: start,
    limit: PAGE_SIZE,
    page,
    page_size: PAGE_SIZE,
    total_pages: Math.ceil(total / PAGE_SIZE),
    has_more: page * PAGE_SIZE < total,
    annotation_context: { ancestors_included: 0, unresolved_parent_ids: [], complete: true },
  }
}

const requested = []

function View() {
  const [page, setPage] = useState(1)
  const [featureType, setFeatureType] = useState(null)
  const region = useGenomeRegionWindow(scope.genomeId, { seqid: scope.seqid, position: 5000 })
  const catalog = useGenomeFeatureTypes(scope.genomeId, { seqid: scope.seqid, track: "reference", enabled: true })
  const features = useGenomeFeatures(scope.genomeId, {
    page, pageSize: PAGE_SIZE, featureType, track: "reference", includeAncestors: true,
    seqid: scope.seqid, start: scope.start, end: scope.end,
    // The catalog's revision is the feature query's identity: a re-published
    // annotation changes the types on offer, so the page list must be refetched
    // under the new identity instead of continuing to serve the old snapshot.
    revision: catalog.data?.annotation_revision,
  })
  const itemCount = Array.isArray(features.data?.items) ? features.data.items.length : 0
  return <GenomeContextPanel
    context={region.data}
    features={mapContextFeatures(features.data?.items, region.data?.start, region.data?.length)}
    featuresLoading={features.isFetching}
    featuresTruncated={Boolean(features.data?.has_more) || Number(features.data?.page) > 1}
    featuresPage={Math.max(1, Number(features.data?.page) || 1)}
    featuresRequestedPage={page}
    featuresTotalPages={Math.max(0, Number(features.data?.total_pages) || 0)}
    featuresTotal={Math.max(0, Number(features.data?.total) || 0)}
    featuresLoadedCount={itemCount}
    onFeaturesPageChange={setPage}
    featureTypes={catalog.data}
    featureTypesLoading={catalog.isFetching}
    selectedFeatureType={featureType}
    onSelectFeatureType={(nextType) => { setFeatureType(nextType); setPage(1) }}
  />
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  clients.push(client)
  return render(<QueryClientProvider client={client}><LanguageProvider initialLang="zh"><View /></LanguageProvider></QueryClientProvider>)
}

function serve({ catalog = CATALOG, totalByType = null, defaultTotal = 1200 } = {}) {
  vi.spyOn(apiClient, "get").mockImplementation((url) => {
    const parsed = new URL(url, "http://x")
    if (parsed.pathname.endsWith("/region")) return Promise.resolve(window_)
    if (parsed.pathname.endsWith("/feature-types")) return Promise.resolve(catalog)
    const page = Number(parsed.searchParams.get("page"))
    const type = parsed.searchParams.get("type")
    requested.push({ page, type })
    const total = totalByType ? (totalByType[type ?? ""] ?? 0) : defaultTotal
    return Promise.resolve(featurePage({ page, total, make: type === "CDS" ? cds : gene }))
  })
}

async function chooseType(label) {
  await act(async () => { fireEvent.click(screen.getByRole("combobox", { name: "注释类型" })) })
  await act(async () => { fireEvent.click(screen.getByRole("option", { name: label })) })
}

afterEach(() => {
  cleanup()
  clients.forEach((client) => client.clear())
  clients.length = 0
  requested.length = 0
  vi.restoreAllMocks()
})

it("offers the catalog types with their whole-selection counts", async () => {
  serve({ totalByType: { "": 1200, gene: 120, CDS: 340 } })
  mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  await act(async () => { fireEvent.click(screen.getByRole("combobox", { name: "注释类型" })) })
  const options = screen.getAllByRole("option").map((node) => node.textContent)
  // "全部" first, then the real types with the catalog's counts. The count is
  // deliberately not repeated here — the page summary beside this control
  // already states the window total, and the two together overflowed the
  // trigger and rendered "全部类型…".
  expect(options[0]).toBe("全部")
  expect(options).toContain("gene (120)")
  expect(options).toContain("CDS (340)")
  expect(options).toContain("custom_wobble (7)")
  // repeat is a track, not a type: it must not appear in a type list.
  expect(options.join("|")).not.toMatch(/repeat/i)
})

it("re-requests with the existing type parameter and returns to page 1", async () => {
  serve({ totalByType: { "": 1200, gene: 120 } })
  mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "下一页注释" })) })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 2 / 3 页"))

  await chooseType("gene (120)")
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 1 页"))
  expect(requested[requested.length - 1]).toEqual({ page: 1, type: "gene" })
  // The summary reports the filtered total, and says the view is filtered.
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("窗口共 120 条")
  expect(screen.getByTestId("feature-type-filter-chip")).toBeTruthy()

  // Going back to "全部" restores the unfiltered page 1. React Query may serve
  // it from its cache (staleTime 5 min) instead of re-requesting, so this half
  // asserts the rendered outcome rather than that a request happened; the
  // transition above is the one that proves the `type` parameter reaches the
  // service.
  await chooseType(/^全部$/)
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 3 页"))
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("窗口共 1,200 条")
  expect(screen.queryByTestId("feature-type-filter-chip")).toBeNull()
})

it("refetches the feature page under a new identity after the annotation is re-published", async () => {
  serve({ totalByType: { "": 1200 } })
  mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("窗口共 1,200 条")

  // A republication changes the catalog's revision, which is what makes the old
  // feature snapshot stale. Only the catalog is invalidated here: the feature
  // query has to notice on its own, through the revision in its identity, and
  // then show the new snapshot's rows instead of the cached ones.
  vi.mocked(apiClient.get).mockImplementation((url) => {
    const parsed = new URL(url, "http://x")
    if (parsed.pathname.endsWith("/region")) return Promise.resolve(window_)
    if (parsed.pathname.endsWith("/feature-types")) return Promise.resolve({ ...CATALOG, annotation_revision: "gff:def456" })
    return Promise.resolve(featurePage({ page: Number(parsed.searchParams.get("page")), total: 999, make: gene }))
  })
  await act(async () => {
    for (const client of clients) {
      await client.invalidateQueries({ queryKey: ["genomes", scope.genomeId, "feature-types"] })
    }
  })

  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("窗口共 999 条"), { timeout: 3000 })
})

it("never invents a type list when the catalog is not available", async () => {
  serve({
    catalog: { ...CATALOG, types: [], total: 0, available: false, rebuild_required: true, note: "store predates the catalog" },
    totalByType: { "": 1200 },
  })
  mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  const notice = screen.getByTestId("feature-type-unavailable")
  // The chip says the fact; the sentence stays reachable on hover, on keyboard
  // focus and to a screen reader. A bare `title` on a non-focusable span would
  // have made the reason unreachable to exactly the people who must act on it.
  expect(notice.getAttribute("aria-label")).toContain("类型目录不可用")
  // The service's own reason is passed through, not replaced by a guess.
  expect(notice.getAttribute("aria-label")).toContain("store predates the catalog")
  // Keyboard and touch need a real control, not a hover title on a span.
  expect(notice.tagName).toBe("BUTTON")
  expect(notice.getAttribute("aria-expanded")).toBe("false")
})

it("reveals the service's reason on demand for anyone who cannot hover", async () => {
  serve({
    catalog: { ...CATALOG, types: [], total: 0, available: false, rebuild_required: true, note: "store predates the catalog" },
    totalByType: { "": 1200 },
  })
  mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  const notice = screen.getByTestId("feature-type-unavailable")

  await act(async () => { fireEvent.click(notice) })

  expect(notice.getAttribute("aria-expanded")).toBe("true")
  expect(notice.parentElement.textContent).toContain("store predates the catalog")
})

it("offers no type control at all when the catalog is not available", async () => {
  serve({
    catalog: { ...CATALOG, types: [], total: 0, available: false, rebuild_required: true, note: "store predates the catalog" },
    totalByType: { "": 1200 },
  })
  mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())

  // A dropdown holding one immutable "全部" option is a control that cannot do
  // anything, and it reads as a working filter.
  expect(screen.queryByRole("combobox", { name: "注释类型" })).toBeNull()
  expect(screen.getByTestId("feature-type-unavailable")).toBeTruthy()
})
