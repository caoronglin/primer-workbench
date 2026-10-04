// @vitest-environment jsdom
// P2-g: records per page for the window annotation paging, applied to the
// reference annotations and the TE overlay from one owner.
// Assembly level: a real QueryClient, the real feature hooks and the real
// GenomeContextPanel; only the transport (`apiClient.get`) is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { useState } from "react"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { apiClient } from "@/shared/api/client"
import { useGenomeFeatures, useGenomeRegionWindow } from "@/shared/api/hooks"
import { LanguageProvider } from "@/shared/lib/i18n"
import { mapContextFeatures } from "./PrimerDesignPage"
import GenomeContextPanel, { GENOME_CONTEXT_PAGE_SIZES } from "./GenomeContextPanel"

const clients = []
const TOTAL = 670
const scope = { genomeId: "gA", seqid: "chr1", start: 1, end: 10000 }
const window_ = { seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 }

const gene = (id, index) => ({ feature_id: id, seqid: scope.seqid, type: "gene", start: 200 + index * 10, end: 240 + index * 10 })
const exon = (id, index) => ({ feature_id: id, seqid: scope.seqid, type: "exon", start: 200 + index * 10, end: 240 + index * 10 })
const te = (id, index) => ({ feature_id: id, seqid: scope.seqid, type: "repeat_region", start: 100 + index * 8, end: 140 + index * 8 })

function page({ page, pageSize, total, make }) {
  const start = (page - 1) * pageSize
  const count = Math.max(0, Math.min(pageSize, total - start))
  return {
    items: Array.from({ length: count }, (_, index) => make(`${page}-${index}`, start + index)),
    total,
    offset: start,
    limit: pageSize,
    page,
    page_size: pageSize,
    total_pages: Math.ceil(total / pageSize),
    has_more: page * pageSize < total,
    annotation_context: { ancestors_included: 0, unresolved_parent_ids: [], complete: true },
  }
}

/** Records exactly what the service received, so "did the request really change"
 *  is an observation and not an inference from the rendered summary. */
const requested = []

function View() {
  const [featurePage, setFeaturePage] = useState(1)
  const [repeatPage, setRepeatPage] = useState(1)
  const [pageSize, setPageSize] = useState(500)
  const region = useGenomeRegionWindow(scope.genomeId, { seqid: scope.seqid, position: 5000 })
  const features = useGenomeFeatures(scope.genomeId, {
    page: featurePage, pageSize, track: "reference", includeAncestors: true,
    seqid: scope.seqid, start: scope.start, end: scope.end,
  })
  const repeat = useGenomeFeatures(scope.genomeId, {
    page: repeatPage, pageSize, track: "repeat",
    seqid: scope.seqid, start: scope.start, end: scope.end,
  })
  const itemCount = Array.isArray(features.data?.items) ? features.data.items.length : 0
  const repeatCount = Array.isArray(repeat.data?.items) ? repeat.data.items.length : 0
  return <GenomeContextPanel
    context={region.data}
    features={mapContextFeatures(features.data?.items, region.data?.start, region.data?.length)}
    featuresLoading={features.isFetching}
    featuresTruncated={Boolean(features.data?.has_more) || Number(features.data?.page) > 1}
    featuresPage={Math.max(1, Number(features.data?.page) || 1)}
    featuresRequestedPage={featurePage}
    featuresTotalPages={Math.max(0, Number(features.data?.total_pages) || 0)}
    featuresTotal={Math.max(0, Number(features.data?.total) || 0)}
    featuresLoadedCount={itemCount}
    featuresPageSize={pageSize}
    onFeaturesPageSizeChange={(nextSize) => { setPageSize(nextSize); setFeaturePage(1); setRepeatPage(1) }}
    onFeaturesPageChange={setFeaturePage}
    repeatFeatures={mapContextFeatures(repeat.data?.items, region.data?.start, region.data?.length)}
    repeatLoading={repeat.isFetching}
    repeatFeaturesTruncated={Boolean(repeat.data?.has_more) || Number(repeat.data?.page) > 1}
    repeatFeaturesPage={Math.max(1, Number(repeat.data?.page) || 1)}
    repeatFeaturesRequestedPage={repeatPage}
    repeatFeaturesTotalPages={Math.max(0, Number(repeat.data?.total_pages) || 0)}
    repeatFeaturesTotal={Math.max(0, Number(repeat.data?.total) || 0)}
    repeatFeaturesLoadedCount={repeatCount}
    onRepeatFeaturesPageChange={setRepeatPage}
  />
}

function mount(props = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  clients.push(client)
  return render(<QueryClientProvider client={client}><LanguageProvider initialLang="zh"><View {...props} /></LanguageProvider></QueryClientProvider>)
}

/** The shared Select renders the app's own listbox, so drive it the way a user
 *  does: open the trigger, pick the option. */
async function chooseSize(size) {
  await act(async () => { fireEvent.click(screen.getByRole("combobox", { name: "每页条数" })) })
  await act(async () => { fireEvent.click(screen.getByRole("option", { name: `${size} 条` })) })
}

function serve({ total = { repeat: TOTAL, reference: TOTAL } } = {}) {
  vi.spyOn(apiClient, "get").mockImplementation((url) => {
    const parsed = new URL(url, "http://x")
    if (parsed.pathname.endsWith("/region")) return Promise.resolve(window_)
    const queryPage = Number(parsed.searchParams.get("page"))
    const pageSize = Number(parsed.searchParams.get("page_size"))
    const isRepeat = parsed.searchParams.get("track") === "repeat"
    const records = isRepeat ? total.repeat : total.reference
    requested.push({ track: isRepeat ? "repeat" : "reference", page: queryPage, pageSize })
    return Promise.resolve(page({
      page: queryPage,
      pageSize,
      total: records,
      make: isRepeat ? te : (id, index) => gene(id, index % 40) && { ...gene(id, index % 40), ...exon(id, index % 40), type: "exon" },
    }))
  })
}

async function settle() {
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary")).toBeTruthy())
}

afterEach(() => {
  cleanup()
  clients.forEach((client) => client.clear())
  clients.length = 0
  requested.length = 0
  vi.restoreAllMocks()
})

it("re-requests both tracks at the chosen size and resets to the first page", async () => {
  serve()
  const view = mount()
  await settle()
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 2 页")
  expect(requested).toEqual([
    { track: "reference", page: 1, pageSize: 500 },
    { track: "repeat", page: 1, pageSize: 500 },
  ])

  await chooseSize(100)
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 7 页"))
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 1 / 7 页"))
  // The service really received the new page_size, on both tracks.
  expect(requested.filter((row) => row.pageSize === 100).map((row) => row.track).sort()).toEqual(["reference", "repeat"])
  // 100 records drawn, not a stale 500 and not a fabricated number.
  expect(view.container.querySelectorAll('[data-repeat-label]')).toHaveLength(100)
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("本页 100 条注释")
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("窗口共 670 条")
})

it("returns to page 1 when the size changes from a later page", async () => {
  serve()
  mount()
  await settle()
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "下一页注释" })) })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 2 / 2 页"))

  await chooseSize(250)
  // Page 2 of 250 and page 2 of 500 are different records; the control must not
  // keep the user on a page number that now means something else.
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 3 页"))
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 1 / 3 页"))
  const after = requested.filter((row) => row.pageSize === 250)
  expect(after.every((row) => row.page === 1)).toBe(true)
})

it("keeps the page-size control reachable when only the TE track has pages", async () => {
  // Found in a real browser on a contig that carries TE records and no
  // reference annotation: the reference paging row does not render at all, so
  // a control hosted only there is unreachable even though it governs the TE
  // paging too.
  serve({ total: { repeat: 715, reference: 0 } })
  mount()
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary")).toBeTruthy())
  expect(screen.queryByTestId("feature-page-summary")).toBeNull()
  expect(document.querySelectorAll('[data-testid="feature-page-size"]')).toHaveLength(1)

  await chooseSize(100)
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 1 / 8 页"))
  expect(requested.filter((row) => row.track === "repeat" && row.pageSize === 100).length).toBeGreaterThan(0)
})

it("offers only sizes the service accepts and shows the current one", async () => {
  serve()
  mount()
  await settle()
  await act(async () => { fireEvent.click(screen.getByRole("combobox", { name: "每页条数" })) })
  const options = screen.getAllByRole("option").map((node) => node.textContent)
  expect(options).toEqual(GENOME_CONTEXT_PAGE_SIZES.map((size) => `${size} 条`))
  // 500 is the validated service ceiling; nothing above it may be offered.
  expect(Math.max(...GENOME_CONTEXT_PAGE_SIZES)).toBeLessThanOrEqual(500)
})
