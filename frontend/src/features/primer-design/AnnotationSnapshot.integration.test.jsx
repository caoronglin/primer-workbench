// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { apiClient } from "@/shared/api/client"
import { useGenomeFeatures, useGenomeRegionWindow } from "@/shared/api/hooks"
import { LanguageProvider } from "@/shared/lib/i18n"
import { mapContextFeatures } from "./PrimerDesignPage"
import GenomeContextPanel from "./GenomeContextPanel"

const clients = []
const first = { genomeId: "gA", seqid: "chr1", position: 5000, start: 1, end: 10000, track: "reference" }
const annotation = (id, seqid) => ({ items: [{ feature_id: id, seqid, type: "gene", start: 101, end: 150 }], total: 1, has_more: false })

function deferred() {
  let resolve
  let reject
  const promise = new Promise((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

function View({ scope }) {
  const region = useGenomeRegionWindow(scope.genomeId, { seqid: scope.seqid, position: scope.position })
  const features = useGenomeFeatures(scope.genomeId, { page: 1, pageSize: 500, seqid: scope.seqid, start: scope.start, end: scope.end, track: scope.track, includeAncestors: true })
  return <>
    <output data-testid="window">{region.data?.seqid || "pending"}</output>
    <output data-testid="placeholder">{String(features.isPlaceholderData)}</output>
    <GenomeContextPanel context={region.data} features={mapContextFeatures(features.data?.items, region.data?.start, region.data?.length)} featuresLoading={features.isFetching} featuresError={features.error} coordinateMode />
  </>
}

function mount(scope) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })
  clients.push(client)
  const tree = (s) => <QueryClientProvider client={client}><LanguageProvider initialLang="en"><View scope={s} /></LanguageProvider></QueryClientProvider>
  return { ...render(tree(scope)), tree }
}

function transport(next) {
  let count = 0
  const requests = []
  vi.spyOn(apiClient, "get").mockImplementation((url, options) => {
    const parsed = new URL(url, "http://localhost")
    if (parsed.pathname.endsWith("/region")) {
      const seqid = parsed.searchParams.get("seqid")
      const start = Number(parsed.searchParams.get("position")) - 5000
      return Promise.resolve({ seqid, start, end: start + 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 })
    }
    requests.push({ url, signal: options.signal })
    count += 1
    return count === 1 ? Promise.resolve(annotation("old-annotation", first.seqid)) : next.promise
  })
  return requests
}

afterEach(() => {
  cleanup()
  clients.forEach((c) => c.clear())
  clients.length = 0
  vi.restoreAllMocks()
})

it.each([
  ["chromosome", { ...first, seqid: "chr2" }],
  ["genome", { ...first, genomeId: "gB" }],
  ["window", { ...first, position: 5010, start: 11, end: 10010 }],
])("never maps old annotation into a new %s while its query is pending", async (_name, scope) => {
  const next = deferred()
  const requests = transport(next)
  const view = mount(first)
  await waitFor(() => expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeTruthy())
  view.rerender(view.tree(scope))
  await waitFor(() => expect(requests).toHaveLength(2))
  await waitFor(() => expect(screen.getByTestId("window").textContent).toBe(scope.seqid))
  expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeNull()
  expect(screen.getByTestId("placeholder").textContent).toBe("false")
  await act(async () => next.resolve(annotation("new-annotation", scope.seqid)))
  await waitFor(() => expect(view.container.querySelector('[aria-label="new-annotation structure"]')).toBeTruthy())
  expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeNull()
})

it("shows a failed new annotation query without resurrecting another chromosome's evidence", async () => {
  const next = deferred()
  const requests = transport(next)
  const view = mount(first)
  await waitFor(() => expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeTruthy())
  view.rerender(view.tree({ ...first, seqid: "chr2" }))
  await waitFor(() => expect(requests).toHaveLength(2))
  await act(async () => next.reject(new Error("annotation read failed")))
  await waitFor(() => expect(view.container.querySelector('[role="status"][class*="bg-destructive/10"]')).toBeTruthy())
  expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeNull()
  expect(screen.getByTestId("window").textContent).toBe("chr2")
})

it("still reuses the native cache for the exact original scope", async () => {
  const next = deferred()
  const requests = transport(next)
  const view = mount(first)
  await waitFor(() => expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeTruthy())
  view.rerender(view.tree({ ...first, genomeId: "gB" }))
  await waitFor(() => expect(requests).toHaveLength(2))
  await act(async () => next.resolve(annotation("new-annotation", "chr1")))
  await waitFor(() => expect(view.container.querySelector('[aria-label="new-annotation structure"]')).toBeTruthy())
  view.rerender(view.tree(first))
  expect(view.container.querySelector('[aria-label="old-annotation structure"]')).toBeTruthy()
  expect(view.container.querySelector('[aria-label="new-annotation structure"]')).toBeNull()
  expect(requests).toHaveLength(2)
})

it("aborts an obsolete request and never renders its late completion on the active genome", async () => {
  const old = deferred()
  const current = deferred()
  const requests = []
  vi.spyOn(apiClient, "get").mockImplementation((url, options) => {
    if (url.includes("/region?")) return Promise.resolve({ seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 })
    requests.push({ url, signal: options.signal })
    return requests.length === 1 ? old.promise : current.promise
  })
  const live = mount(first)
  await waitFor(() => expect(requests).toHaveLength(1))
  live.rerender(live.tree({ ...first, genomeId: "gB" }))
  await waitFor(() => expect(requests).toHaveLength(2))
  expect(requests[0].signal.aborted).toBe(true)
  await act(async () => current.resolve(annotation("new-annotation", "chr1")))
  await waitFor(() => expect(live.container.querySelector('[aria-label="new-annotation structure"]')).toBeTruthy())
  await act(async () => old.resolve(annotation("late-old-annotation", "chr1")))
  expect(live.container.querySelector('[aria-label="late-old-annotation structure"]')).toBeNull()
  expect(live.container.querySelector('[aria-label="new-annotation structure"]')).toBeTruthy()
})

it("aborts a pending annotation query on unmount", async () => {
  const requests = []
  vi.spyOn(apiClient, "get").mockImplementation((url, options) => {
    if (url.includes("/region?")) return Promise.resolve({ seqid: "chr1", start: 0, end: 10000, length: 10000, sequence: "ACGT".repeat(2500), position: 5000, target_start: 4999 })
    requests.push(options.signal)
    return new Promise(() => {})
  })
  const view = mount(first)
  await waitFor(() => expect(requests).toHaveLength(1))
  view.unmount()
  expect(requests[0].aborted).toBe(true)
})
