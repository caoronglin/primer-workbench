// @vitest-environment jsdom
// P2-f: the TE / repeat track pages on the same service contract as the
// reference annotations. Assembly level on purpose: a real QueryClient, the
// real feature hooks and the real GenomeContextPanel; only the transport
// (`apiClient.get`) is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { useState } from "react"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { apiClient } from "@/shared/api/client"
import { useGenomeFeatures, useGenomeRegionWindow } from "@/shared/api/hooks"
import { LanguageProvider } from "@/shared/lib/i18n"
import { mapContextFeatures } from "./PrimerDesignPage"
import GenomeContextPanel from "./GenomeContextPanel"

const clients = []
const PAGE_SIZE = 500
const scope = { genomeId: "gA", seqid: "chr1", start: 1, end: 10000 }
const window_ = { seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 }

const te = (id, start) => ({ feature_id: id, seqid: scope.seqid, type: "repeat_region", start, end: start + 40 })

/** Repeat responses carry no annotation_context: the TE track has no ancestor
 *  closure, so items.length is exactly this page's record count. */
function repeatPage({ page, total, items }) {
  return {
    items,
    total,
    offset: (page - 1) * PAGE_SIZE,
    limit: PAGE_SIZE,
    page,
    page_size: PAGE_SIZE,
    total_pages: Math.ceil(total / PAGE_SIZE),
    has_more: page * PAGE_SIZE < total,
  }
}

function genePage({ page, total, ids }) {
  return {
    items: ids.map((feature_id) => ({ feature_id, seqid: scope.seqid, type: "gene", start: 101, end: 150 })),
    total,
    offset: (page - 1) * PAGE_SIZE,
    limit: PAGE_SIZE,
    page,
    page_size: PAGE_SIZE,
    total_pages: Math.ceil(total / PAGE_SIZE),
    has_more: page * PAGE_SIZE < total,
    annotation_context: { ancestors_included: 0, unresolved_parent_ids: [], complete: true },
  }
}

const DENSE_REPEAT = {
  1: () => repeatPage({ page: 1, total: 1300, items: Array.from({ length: PAGE_SIZE }, (_, i) => te(`te1-${i}`, 200 + i * 10)) }),
  2: () => repeatPage({ page: 2, total: 1300, items: Array.from({ length: PAGE_SIZE }, (_, i) => te(`te2-${i}`, 5300 + i * 10)) }),
  3: () => repeatPage({ page: 3, total: 1300, items: [te("te3-0", 9000)] }),
}
const SINGLE_REPEAT = { 1: () => repeatPage({ page: 1, total: 4, items: [te("te-a", 200), te("te-b", 400)] }) }

function serve({ repeat = {}, gene = {} }) {
  const seen = []
  vi.spyOn(apiClient, "get").mockImplementation((url) => {
    const parsed = new URL(url, "http://x")
    if (parsed.pathname.endsWith("/region")) return Promise.resolve(window_)
    const page = Number(parsed.searchParams.get("page"))
    const isRepeat = parsed.searchParams.get("track") === "repeat"
    const table = isRepeat ? repeat : gene
    if (!table[page]) return Promise.reject(new Error("page out of range"))
    const body = table[page]()
    seen.push({ track: isRepeat ? "repeat" : "reference", page })
    return Promise.resolve(body)
  })
  return seen
}

function View() {
  const [featurePage, setFeaturePage] = useState(1)
  const [repeatPageNumber, setRepeatPageNumber] = useState(1)
  const region = useGenomeRegionWindow(scope.genomeId, { seqid: scope.seqid, position: 5000 })
  const features = useGenomeFeatures(scope.genomeId, {
    page: featurePage, pageSize: PAGE_SIZE, track: "reference", includeAncestors: true,
    seqid: scope.seqid, start: scope.start, end: scope.end,
  })
  const repeat = useGenomeFeatures(scope.genomeId, {
    page: repeatPageNumber, pageSize: PAGE_SIZE, track: "repeat",
    seqid: scope.seqid, start: scope.start, end: scope.end,
  })
  return <GenomeContextPanel
    context={region.data}
    features={mapContextFeatures(features.data?.items, region.data?.start, region.data?.length)}
    featuresLoading={features.isFetching}
    featuresTruncated={Boolean(features.data?.has_more) || Number(features.data?.page) > 1}
    featuresPage={Math.max(1, Number(features.data?.page) || 1)}
    featuresTotalPages={Math.max(0, Number(features.data?.total_pages) || 0)}
    featuresTotal={Math.max(0, Number(features.data?.total) || 0)}
    featuresLoadedCount={Array.isArray(features.data?.items) ? features.data.items.length : 0}
    onFeaturesPageChange={setFeaturePage}
    featuresRequestedPage={featurePage}
    repeatFeatures={mapContextFeatures(repeat.data?.items, region.data?.start, region.data?.length)}
    repeatLoading={repeat.isFetching}
    repeatFeaturesTruncated={Boolean(repeat.data?.has_more) || Number(repeat.data?.page) > 1}
    repeatFeaturesPage={Math.max(1, Number(repeat.data?.page) || 1)}
    repeatFeaturesTotalPages={Math.max(0, Number(repeat.data?.total_pages) || 0)}
    repeatFeaturesTotal={Math.max(0, Number(repeat.data?.total) || 0)}
    repeatFeaturesLoadedCount={Array.isArray(repeat.data?.items) ? repeat.data.items.length : 0}
    onRepeatFeaturesPageChange={setRepeatPageNumber}
    repeatFeaturesRequestedPage={repeatPageNumber}
    showRepeatTrack
  />
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  clients.push(client)
  return render(<QueryClientProvider client={client}><LanguageProvider initialLang="zh"><View /></LanguageProvider></QueryClientProvider>)
}

function teLabels(view) {
  return [...view.container.querySelectorAll("[data-repeat-label]")].map((node) => node.getAttribute("data-repeat-label"))
}

afterEach(() => {
  cleanup()
  clients.forEach((client) => client.clear())
  clients.length = 0
  vi.restoreAllMocks()
})

it("pages a dense TE window and reaches the last page without claiming a fixed 500", async () => {
  const seen = serve({
    repeat: DENSE_REPEAT,
    gene: { 1: () => genePage({ page: 1, total: 1, ids: ["g1"] }) },
  })
  const view = mount()
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary")).toBeTruthy())

  expect(screen.getByTestId("repeat-page-summary").textContent).toContain("TE / 重复序列：第 1 / 3 页")
  expect(screen.getByTestId("repeat-page-summary").textContent).toContain("本页 500 条")
  expect(screen.getByTestId("repeat-page-summary").textContent).toContain("窗口共 1,300 条")
  expect(view.container.textContent).toContain("分页显示")
  // The old text promised "only the leftmost 500 are shown" — that is exactly
  // the claim this slice retires.
  expect(view.container.textContent).not.toContain("最左侧")
  expect(teLabels(view)).toHaveLength(500)

  await act(async () => { fireEvent.click(screen.getByTestId("repeat-page-next")) })
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 2 / 3 页"))
  expect(teLabels(view)[0]).toBe("te2-0")
  expect(teLabels(view)).not.toContain("te1-0")

  await act(async () => { fireEvent.click(screen.getByTestId("repeat-page-next")) })
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 3 / 3 页"))
  expect(screen.getByTestId("repeat-page-next").disabled).toBe(true)
  expect(screen.getByTestId("repeat-page-prev").disabled).toBe(false)
  expect(teLabels(view)).toEqual(["te3-0"])

  // The reference annotation track paged independently and never re-requested.
  expect(seen.filter((row) => row.track === "reference").map((row) => row.page)).toEqual([1])
  expect(seen.filter((row) => row.track === "repeat").map((row) => row.page)).toEqual([1, 2, 3])
})

it("keeps focus in repeat paging at both disabled boundaries without moving annotation focus", async () => {
  serve({
    repeat: {
      1: () => repeatPage({ page: 1, total: 501, items: [te("first", 200)] }),
      2: () => repeatPage({ page: 2, total: 501, items: [te("last", 400)] }),
    },
    gene: { 1: () => genePage({ page: 1, total: 501, ids: ["g1"] }) },
  })
  mount()
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 1 / 2 页"))
  const next = screen.getByTestId("repeat-page-next")
  next.focus()
  await act(async () => { fireEvent.click(next) })
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 2 / 2 页"))
  const previous = screen.getByTestId("repeat-page-prev")
  expect(next.disabled).toBe(true)
  expect(document.activeElement).toBe(previous)
  expect(document.activeElement).not.toBe(screen.getByRole("button", { name: "下一页注释" }))
  await act(async () => { fireEvent.click(previous) })
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 1 / 2 页"))
  expect(previous.disabled).toBe(true)
  expect(document.activeElement).toBe(next)
})

it("keeps a single-page TE window free of repeat paging controls", async () => {
  serve({ repeat: SINGLE_REPEAT, gene: { 1: () => genePage({ page: 1, total: 1, ids: ["g1"] }) } })
  const view = mount()
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary")).toBeTruthy())
  expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 1 / 1 页")
  expect(screen.queryByTestId("repeat-page-next")).toBeNull()
  expect(view.container.textContent).not.toContain("分页显示")
})

it("keeps the partial-view warning on the last page and drops it only when the window fits one page", async () => {
  serve({ repeat: DENSE_REPEAT, gene: { 1: () => genePage({ page: 1, total: 1, ids: ["g1"] }) } })
  mount()
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary")).toBeTruthy())
  expect(screen.getByRole("status").textContent).toContain("分页显示")
  await act(async () => { fireEvent.click(screen.getByTestId("repeat-page-next")) })
  await act(async () => { fireEvent.click(screen.getByTestId("repeat-page-next")) })
  await waitFor(() => expect(screen.getByTestId("repeat-page-summary").textContent).toContain("第 3 / 3 页"))
  // The last page is still a partial view of the window: records from pages 1
  // and 2 are absent from the map and from the exported SVG, so the notice
  // stays. It disappears only when the whole window is one page (covered by the
  // single-page case above).
  expect(screen.getByRole("status").textContent).toContain("分页显示")
  expect(screen.getByTestId("repeat-page-next").disabled).toBe(true)
})
