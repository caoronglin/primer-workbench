// @vitest-environment jsdom
// P2-e: the selected gene model survives window annotation paging.
// Assembly level on purpose: a real QueryClient, the real feature/window hooks
// and the real GenomeContextPanel; only the transport (`apiClient.get`) is
// replaced. Responses use the service contract, including the ancestor closure
// that can put a page-1 gene on a later page.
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
const pair = {
  pair_id: 0,
  rank: 1,
  left_start: 100,
  left_length: 20,
  right_start: 280,
  right_length: 20,
  product_size: 200,
  left_seq: "ACGT".repeat(10),
  right_seq: "ACGT".repeat(10),
  validation_score: 93.4,
}

const gene = (id, name, start = 101, end = 150) => ({ feature_id: id, seqid: scope.seqid, type: "gene", start, end, attributes: { ID: id, Name: name } })
const mrna = (id, parent, start = 101, end = 150) => ({ feature_id: id, seqid: scope.seqid, type: "mRNA", start, end, attributes: { ID: id, Parent: parent } })
const exon = (id, parent, start = 101, end = 150) => ({ feature_id: id, seqid: scope.seqid, type: "exon", start, end, attributes: { ID: id, Parent: parent } })

function pageResponse({ page, total, primary, ancestors = [] }) {
  return {
    items: [...primary, ...ancestors],
    total,
    offset: (page - 1) * PAGE_SIZE,
    limit: PAGE_SIZE,
    page,
    page_size: PAGE_SIZE,
    total_pages: Math.ceil(total / PAGE_SIZE),
    has_more: page * PAGE_SIZE < total,
    annotation_context: { ancestors_included: ancestors.length, unresolved_parent_ids: [], complete: true },
  }
}

// Three pages of one window. Page 2 has no ALPHA model at all; page 3 carries
// it again, but only through the ancestor closure of an exon.
const DENSE_PAGES = {
  1: () => pageResponse({ page: 1, total: 1200, primary: [gene("g-alpha", "ALPHA"), mrna("tx-alpha", "g-alpha"), exon("e1", "tx-alpha")] }),
  2: () => pageResponse({ page: 2, total: 1200, primary: [gene("g-beta", "BETA"), mrna("tx-beta", "g-beta"), exon("e2", "tx-beta")] }),
  3: () => pageResponse({ page: 3, total: 1200, primary: [exon("e3", "tx-alpha")], ancestors: [mrna("tx-alpha", "g-alpha"), gene("g-alpha", "ALPHA")] }),
}
const SINGLE_PAGE = {
  1: () => pageResponse({ page: 1, total: 3, primary: [gene("g-alpha", "ALPHA"), mrna("tx-alpha", "g-alpha"), exon("e1", "tx-alpha")] }),
}

/** Mirrors how PrimerDesignPage owns the identity: one state, page + selection
 *  passed down, the panel only ever asks for a change. */
function View({ initialSelection = null }) {
  const [page, setPage] = useState(1)
  const [selectedAnnotationId, setSelectedAnnotationId] = useState(initialSelection)
  const region = useGenomeRegionWindow(scope.genomeId, { seqid: scope.seqid, position: 5000 })
  const features = useGenomeFeatures(scope.genomeId, {
    page, pageSize: PAGE_SIZE, track: "reference", includeAncestors: true,
    seqid: scope.seqid, start: scope.start, end: scope.end,
  })
  const ancestorsIncluded = Math.max(0, Number(features.data?.annotation_context?.ancestors_included) || 0)
  const itemCount = Array.isArray(features.data?.items) ? features.data.items.length : 0
  return <GenomeContextPanel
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
    onFeaturesPageChange={setPage}
    featuresRequestedPage={page}
    selectedAnnotationId={selectedAnnotationId}
    onSelectAnnotationId={setSelectedAnnotationId}
    pairs={[pair]}
    selectedPairId={0}
    coordinateMode
    coordinateOffset={0}
  />
}

function serve(pages) {
  vi.spyOn(apiClient, "get").mockImplementation((url) => {
    const parsed = new URL(url, "http://x")
    if (parsed.pathname.endsWith("/region")) return Promise.resolve(window_)
    const body = pages[Number(parsed.searchParams.get("page"))]
    return Promise.resolve(typeof body === "function" ? body() : body)
  })
}

function mount(props = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  clients.push(client)
  return render(<QueryClientProvider client={client}><LanguageProvider initialLang="zh"><View {...props} /></LanguageProvider></QueryClientProvider>)
}

async function openPage(view, number) {
  for (let step = 0; step < 4; step += 1) {
    const summary = screen.getByTestId("feature-page-summary").textContent
    if (summary.includes(`第 ${number} /`)) return
    const direction = summary.includes(`第 ${number} /`) ? "next" : (Number(summary.match(/第 (\d+) /)?.[1]) < number ? "next" : "prev")
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: direction === "next" ? "下一页注释" : "上一页注释" }))
    })
    await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).not.toBe(summary))
  }
  expect(screen.getByTestId("feature-page-summary").textContent).toContain(`第 ${number} /`)
}

function selectedModels(container) {
  return [...container.querySelectorAll('[data-annotation-selected="true"]')].map((node) => node.getAttribute("aria-label"))
}

afterEach(() => {
  cleanup()
  clients.forEach((client) => client.clear())
  clients.length = 0
  vi.restoreAllMocks()
})

it("keeps the selected model on a page that still carries it, including through the ancestor closure", async () => {
  serve(DENSE_PAGES)
  const view = mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())

  await act(async () => { fireEvent.click(view.container.querySelector('[aria-label="g-alpha"]')) })
  expect(selectedModels(view.container)).toEqual(["g-alpha structure"])
  expect(view.container.querySelector('[aria-label="g-alpha"]')?.getAttribute("aria-current")).toBe("true")
  expect(view.container.textContent).toContain("g-alpha · 50 bp")
  expect(screen.queryByTestId("annotation-selection-offpage")).toBeNull()

  // Page 3 has no ALPHA record of its own: it arrives only as an ancestor, and
  // the selection must still resolve to the same model instead of re-deriving.
  await openPage(view, 3)
  expect(selectedModels(view.container)).toEqual(["g-alpha structure"])
  expect(view.container.querySelector('[aria-label="g-alpha"]')?.getAttribute("aria-current")).toBe("true")
  expect(screen.queryByTestId("annotation-selection-offpage")).toBeNull()
  expect(view.container.textContent).toContain("g-alpha · 50 bp")
})

it("names the selection instead of silently re-pointing it when the next page lacks it", async () => {
  serve(DENSE_PAGES)
  const view = mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())

  await act(async () => { fireEvent.click(view.container.querySelector('[aria-label="g-alpha"]')) })
  await openPage(view, 2)

  const notice = screen.getByTestId("annotation-selection-offpage")
  expect(notice.textContent).toContain("所选注释不在当前页（第 2 / 3 页）：g-alpha")
  // No other model takes the highlight, and no target-annotation Stat invents
  // one: the window data for g-alpha is not on this page.
  expect(selectedModels(view.container)).toEqual([])
  expect(view.container.textContent).not.toContain("g-beta · 50 bp")
  // The primer candidate row keeps its own selection — it is not page-scoped.
  expect(view.container.querySelector('[data-primer-row][data-selected="true"]')?.getAttribute("data-primer-row")).toBe("0")
})

it("restores the highlight when paging back to the page the selection came from", async () => {
  serve(DENSE_PAGES)
  const view = mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())

  await act(async () => { fireEvent.click(view.container.querySelector('[aria-label="g-alpha"]')) })
  await openPage(view, 2)
  expect(screen.getByTestId("annotation-selection-offpage")).toBeTruthy()
  await openPage(view, 1)

  expect(selectedModels(view.container)).toEqual(["g-alpha structure"])
  expect(view.container.querySelector('[aria-label="g-alpha"]')?.getAttribute("aria-current")).toBe("true")
  expect(screen.queryByTestId("annotation-selection-offpage")).toBeNull()
  expect(view.container.textContent).toContain("g-alpha · 50 bp")
})

it("moves the selection when another model is picked and releases it on demand", async () => {
  serve(DENSE_PAGES)
  const view = mount()
  await waitFor(() => expect(screen.getByTestId("feature-page-summary")).toBeTruthy())

  await act(async () => { fireEvent.click(view.container.querySelector('[aria-label="g-alpha"]')) })
  await openPage(view, 2)
  expect(screen.getByTestId("annotation-selection-offpage")).toBeTruthy()

  await act(async () => { fireEvent.click(view.container.querySelector('[aria-label="g-beta"]')) })
  expect(selectedModels(view.container)).toEqual(["g-beta structure"])
  expect(screen.queryByTestId("annotation-selection-offpage")).toBeNull()

  await act(async () => { fireEvent.click(screen.getByTestId("annotation-selection-clear")) })
  expect(selectedModels(view.container)).toEqual([])
  expect(screen.queryByTestId("annotation-selection-status")).toBeNull()
  // With no selection left the panel falls back to its per-page default target
  // annotation — that default is not a selection and carries no highlight.
  expect(view.container.querySelector('[data-annotation-selected-band="true"]')).toBeNull()
})

it("keeps a single-page window free of the off-page note", async () => {
  serve(SINGLE_PAGE)
  const view = mount({ initialSelection: "g-alpha" })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 1 页"))

  expect(selectedModels(view.container)).toEqual(["g-alpha structure"])
  expect(screen.queryByTestId("annotation-selection-offpage")).toBeNull()
  // Nothing to page away, so no paging-only control is offered either.
  expect(screen.queryByTestId("annotation-selection-clear")).toBeNull()

  // Even a selection this page does not carry stays silent on a 1-page window.
  cleanup()
  serve({ 1: SINGLE_PAGE[1] })
  const stale = mount({ initialSelection: "g-not-in-window" })
  await waitFor(() => expect(screen.getByTestId("feature-page-summary").textContent).toContain("第 1 / 1 页"))
  expect(screen.queryByTestId("annotation-selection-offpage")).toBeNull()
  expect(stale.container.textContent).not.toContain("g-not-in-window · ")
})