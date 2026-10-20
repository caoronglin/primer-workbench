// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { apiClient } from "@/shared/api/client"
import { useGenomeFeatures, useGenomeRegionWindow } from "@/shared/api/hooks"
import { LanguageProvider } from "@/shared/lib/i18n"
import { mapContextFeatures } from "./PrimerDesignPage"
import GenomeContextPanel from "./GenomeContextPanel"

const clients = []
const scope = { genomeId: "gA", seqid: "chr1", start: 1, end: 10000 }
const window_ = { seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 }
const PAGE_SIZE = 500

function deferred() {
  let resolve
  const promise = new Promise((done) => { resolve = done })
  return { promise, resolve }
}

/** A page response shaped exactly like the service: `items` may exceed page_size
 *  because the ancestor closure is appended after slicing. */
function pageResponse({ page, total, primaryIds, ancestorIds = [], unresolved = [] }) {
  return {
    items: [...primaryIds.map((feature_id) => ({ feature_id, seqid: scope.seqid, type: "exon", start: 101, end: 150 })),
      ...ancestorIds.map((feature_id) => ({ feature_id, seqid: scope.seqid, type: "gene", start: 101, end: 150 }))],
    total,
    offset: (page - 1) * PAGE_SIZE,
    limit: PAGE_SIZE,
    page,
    page_size: PAGE_SIZE,
    total_pages: Math.ceil(total / PAGE_SIZE),
    has_more: page * PAGE_SIZE < total,
    annotation_context: { ancestors_included: ancestorIds.length, unresolved_parent_ids: unresolved, complete: unresolved.length === 0 },
  }
}

function View({ page, onPageChange }) {
  const region = useGenomeRegionWindow(scope.genomeId, { seqid: scope.seqid, position: 5000 })
  const features = useGenomeFeatures(scope.genomeId, {
    page, pageSize: PAGE_SIZE, track: "reference", includeAncestors: true,
    seqid: scope.seqid, start: scope.start, end: scope.end,
  })
  const ancestorsIncluded = Math.max(0, Number(features.data?.annotation_context?.ancestors_included) || 0)
  const itemCount = Array.isArray(features.data?.items) ? features.data.items.length : 0
  return <>
    <GenomeContextPanel
      context={region.data}
      features={mapContextFeatures(features.data?.items, region.data?.start, region.data?.length)}
      featuresLoading={features.isFetching}
      featuresTruncated={Boolean(features.data?.has_more) || Number(features.data?.page) > 1}
      featuresPage={Math.max(1, Number(features.data?.page) || 1)}
      featuresTotalPages={Math.max(0, Number(features.data?.total_pages) || 0)}
      featuresTotal={Math.max(0, Number(features.data?.total) || 0)}
      featuresLoadedCount={Math.max(0, itemCount - ancestorsIncluded)}
      featuresAncestorCount={ancestorsIncluded}
      featuresUnresolvedParentIds={features.data?.annotation_context?.unresolved_parent_ids || []}
      onFeaturesPageChange={onPageChange}
      featuresRequestedPage={page}
    />
  </>
}

function mount(page = 1) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  clients.push(client)
  let current = page
  let handler = () => {}
  const tree = () => <QueryClientProvider client={client}><LanguageProvider initialLang="zh"><View page={current} onPageChange={(next) => handler(next)} /></LanguageProvider></QueryClientProvider>
  const view = render(tree())
  return {
    ...view,
    // A stable control-driven harness: the component only ever knows how to ask
    // for the next page through onFeaturesPageChange, so the test keeps one
    // stable callback instead of re-wiring the prop on every page change.
    setPage: (p) => { current = p; view.rerender(tree()) },
    track: (next) => { handler = next },
  }
}

function pagesByNumber(responses) {
  const seen = []
  vi.spyOn(apiClient, "get").mockImplementation((url) => {
    if (new URL(url, "http://x").pathname.endsWith("/region")) return Promise.resolve(window_)
    const page = Number(new URL(url, "http://x").searchParams.get("page"))
    seen.push(page)
    const body = responses[page]
    return typeof body === "function" ? body() : Promise.resolve(body)
  })
  return seen
}

afterEach(() => {
  cleanup()
  clients.forEach((c) => c.clear())
  clients.length = 0
  vi.restoreAllMocks()
})

it("pages a dense window with server-derived counts and reaches the last page", async () => {
  const pending = deferred()
  const seen = pagesByNumber({
    1: pageResponse({ page: 1, total: 1300, primaryIds: Array.from({ length: PAGE_SIZE }, (_, i) => `p1-${i}`), ancestorIds: ["gene-1"] }),
    2: pageResponse({ page: 2, total: 1300, primaryIds: ["p2-0"], ancestorIds: ["gene-1", "gene-2"] }),
    3: pending.promise,
  })
  const view = mount(1)
  view.track((next) => view.setPage(next))
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  // 500 primary + 1 ancestor record: the honest count is not items.length.
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 3 页")
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("本页 500 条注释（另含 1 条祖先记录）")
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("窗口共 1,300 条")
  expect(screen.getByTestId("context-export-partial")).toBeTruthy()
  expect(view.container.querySelectorAll('[data-feature-shape="exon-box"]')).toHaveLength(500)

  await act(async () => {
    // Drive the real control: the panel's Next button is the only entry point.
    fireEvent.click(screen.getByRole("button", { name: "下一页注释" }))
  })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 2 / 3 页"))
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("本页 1 条注释（另含 2 条祖先记录）")
  expect(view.container.querySelector('[aria-label="p1-499 structure"]')).toBeNull()
  expect(view.container.querySelector('[aria-label="p2-0 structure"]')).toBeTruthy()

  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "下一页注释" })) })
  await act(async () => pending.resolve(pageResponse({ page: 3, total: 1300, primaryIds: ["p3-0"] })))
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 3 / 3 页"))
  await waitFor(() => expect(view.container.querySelector('[aria-label="p3-0 structure"]')).toBeTruthy())
  expect(screen.getByRole("button", { name: "下一页注释" }).disabled).toBe(true)
  expect(screen.getByRole("button", { name: "上一页注释" }).disabled).toBe(false)
  expect(seen).toEqual([1, 2, 3])
})

it("keeps the keyboard focus on the toolbar when a paging button turns disabled", async () => {
  // A disabled button cannot hold the focus, so the browser drops it to
  // <body> and a keyboard user has to tab back in from the top of the
  // document. The sibling button takes the focus over instead.
  pagesByNumber({
    1: pageResponse({ page: 1, total: 501, primaryIds: ["p1-0"] }),
    2: pageResponse({ page: 2, total: 501, primaryIds: ["p2-0"] }),
  })
  const view = mount(1)
  view.track((next) => view.setPage(next))
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 2 页"))

  const next = screen.getByRole("button", { name: "下一页注释" })
  next.focus()
  expect(document.activeElement).toBe(next)

  await act(async () => { fireEvent.click(next) })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 2 / 2 页"))

  // The button that was pressed is now disabled, so it cannot keep the focus.
  expect(screen.getByRole("button", { name: "下一页注释" }).disabled).toBe(true)
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "上一页注释" }))
  expect(document.activeElement).not.toBe(document.body)
})

it("keeps a single-page window free of pagination controls and the partial note", async () => {
  pagesByNumber({ 1: pageResponse({ page: 1, total: 3, primaryIds: ["a", "b"], ancestorIds: ["gene-a"] }) })
  mount(1)
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())
  expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 1 页")
  expect(screen.queryByRole("button", { name: "下一页注释" })).toBeNull()
  expect(screen.queryByTestId("context-export-partial")).toBeNull()
})

it("names unresolved parent records instead of drawing an invented parent", async () => {
  pagesByNumber({ 1: pageResponse({ page: 1, total: 501, primaryIds: ["orphan-exon"], unresolved: ["missing-transcript"] }) })
  mount(1)
  await waitFor(() => expect(screen.getByTestId("feature-page-unresolved")).toBeTruthy())
  expect(screen.getByTestId("feature-page-unresolved").textContent).toContain("missing-transcript")
})

it("keeps paging through a fast second click while the next page is still in flight", async () => {
  // A page response replaces the record set, so the panel cannot learn the new
  // page number until it lands. If the controls advance from the response's
  // page, a second click during the request re-requests the same page and the
  // last page becomes unreachable from a slow response.
  const pendingTwo = deferred()
  pagesByNumber({
    1: pageResponse({ page: 1, total: 1300, primaryIds: ["keep-0"] }),
    2: pendingTwo.promise,
    3: pageResponse({ page: 3, total: 1300, primaryIds: ["last-0"] }),
  })
  const view = mount(1)
  view.track((next) => view.setPage(next))
  await waitFor(() => expect(view.container.querySelector('[aria-label="keep-0 structure"]')).toBeTruthy())
  const next = () => screen.getByRole("button", { name: "下一页注释" })
  await act(async () => { fireEvent.click(next()) })
  // Still on the request for page 2: no response has landed yet.
  await act(async () => { fireEvent.click(next()) })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 3 / 3 页"))
  expect(view.container.querySelector('[aria-label="last-0 structure"]')).toBeTruthy()
  expect(next().disabled).toBe(true)
  // The abandoned page-2 response must not paint over the page the user asked for.
  await act(async () => pendingTwo.resolve(pageResponse({ page: 2, total: 1300, primaryIds: ["stale-0"] })))
  expect(view.container.querySelector('[aria-label="last-0 structure"]')).toBeTruthy()
  expect(view.container.querySelector('[aria-label="stale-0 structure"]')).toBeNull()
})

it("does not leave a previous page visible while the next page is loading", async () => {
  const pending = deferred()
  pagesByNumber({
    1: pageResponse({ page: 1, total: 501, primaryIds: ["keep-0"] }),
    2: pending.promise,
  })
  const view = mount(1)
  view.track((next) => view.setPage(next))
  await waitFor(() => expect(view.container.querySelector('[aria-label="keep-0 structure"]')).toBeTruthy())
  await act(async () => view.setPage(2, () => {}))
  await waitFor(() => expect(pending.promise).toBeDefined())
  expect(view.container.querySelector('[aria-label="keep-0 structure"]')).toBeNull()
  await act(async () => pending.resolve(pageResponse({ page: 2, total: 501, primaryIds: ["next-0"] })))
  await waitFor(() => expect(view.container.querySelector('[aria-label="next-0 structure"]')).toBeTruthy())
})
