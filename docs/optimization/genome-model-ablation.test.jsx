// @vitest-environment jsdom
import { createHash } from "node:crypto"
import { readFileSync, writeFileSync } from "node:fs"
import os from "node:os"
import { performance } from "node:perf_hooks"
import { expect, it } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import CurrentPanel from "@/features/primer-design/GenomeContextPanel"
import BaselinePanel from "/tmp/primer-model-ablation/GenomeContextPanel.jsx"

const sha = (value) => createHash("sha256").update(value).digest("hex")
const quantile = (values, p) => [...values].sort((a, b) => a - b)[Math.ceil(values.length * p) - 1]
const context = { sequence: "ACGT".repeat(2500), seqid: "chr1", start: 0, end: 10000, position: 5000, target_start: 4999 }

function dataset(count) {
  return Array.from({ length: count }, (_, index) => {
    const i = index + 1
    const start = 100 + i * 40
    return [
      { feature_id: `g${i}`, type: "gene", start, end: start + 30 },
      { feature_id: `T${i}`, type: "mRNA", attributes: { Parent: `g${i}` }, start, end: start + 30 },
      { feature_id: `E${i}`, type: "exon", attributes: { Parent: `T${i}` }, start, end: start + 20 },
    ]
  }).flat()
}

it("compares real old/new rendering with identical loaded model evidence", () => {
  const original = readFileSync("/tmp/primer-model-ablation/GenomeContextPanel.jsx", "utf8")
  const current = readFileSync("src/features/primer-design/GenomeContextPanel.jsx", "utf8")
  expect(original.replace("    })).slice(0, 12)", "    }))")).toBe(current)
  const report = {
    baseline_commit: "4d18630",
    baseline_component_sha256: sha(original),
    current_component_sha256: sha(current),
    machine: { hostname: os.hostname(), platform: os.platform(), arch: os.arch(), cpu: os.cpus()[0].model, logical_cpus: os.cpus().length },
    versions: { node: process.version, react: JSON.parse(readFileSync("node_modules/react/package.json", "utf8")).version, vitest: JSON.parse(readFileSync("node_modules/vitest/package.json", "utf8")).version, jsdom: JSON.parse(readFileSync("node_modules/jsdom/package.json", "utf8")).version },
    measurement: "jsdom React mount+commit only; no real-browser paint/network/memory; n=7, one warm-up per variant; alternating variant order; nearest-rank P50/P95",
    cohorts: [],
  }
  for (const count of [13, 166]) {
    const features = dataset(count)
    const samples = { clipped: [], complete: [] }
    const observed = {}
    function mount(variant) {
      const Panel = variant === "clipped" ? BaselinePanel : CurrentPanel
      const start = performance.now()
      const view = render(<LanguageProvider initialLang="en"><Panel context={context} coordinateMode coordinateOffset={0} features={features} /></LanguageProvider>)
      const ms = performance.now() - start
      const anchors = view.container.querySelectorAll('[aria-label$=" structure"]').length
      const exons = view.container.querySelectorAll('[data-feature-shape="exon-box"]').length
      expect(anchors).toBe(count)
      expect(exons).toBe(variant === "clipped" ? 12 : count)
      observed[variant] = { anchors, exons, missing_models: count - exons, svg_descendants: view.container.querySelector("svg[data-testid]").querySelectorAll("*").length }
      cleanup()
      return ms
    }
    mount("clipped")
    mount("complete")
    for (let i = 0; i < 7; i += 1) {
      for (const variant of i % 2 ? ["complete", "clipped"] : ["clipped", "complete"]) samples[variant].push(mount(variant))
    }
    report.cohorts.push({
      models: count, features: features.length, dataset_sha256: sha(JSON.stringify({ context, features })),
      variants: Object.fromEntries(Object.entries(samples).map(([name, ms]) => [name, { ...observed[name], n: ms.length, samples_ms: ms, p50_ms: quantile(ms, 0.5), p95_ms: quantile(ms, 0.95) }])),
    })
  }
  writeFileSync("../docs/optimization/genome-model-ablation.json", JSON.stringify(report, null, 2) + "\n")
  console.log(JSON.stringify(report))
}, 120000)
