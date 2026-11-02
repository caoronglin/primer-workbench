import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import os from "node:os"
import { buildStructureAnchors } from "../frontend/src/features/primer-design/structureAnchors.js"

const ids = { transcriptId: (item) => item.id, transcriptGene: (item) => item.parent }

// Frozen pre-index lookup for parity and timing only; never used by the UI.
function scanAnchors(genes, transcripts, models) {
  const anchors = []
  const claimed = new Set()
  for (const gene of genes) {
    const id = String(ids.transcriptId(gene))
    const model = models.find((item) => item.transcript && String(ids.transcriptGene(item.transcript)) === id) || null
    if (model) claimed.add(model.key)
    const transcript = model?.transcript || transcripts.find((item) => String(ids.transcriptGene(item)) === id) || null
    anchors.push({ key: "structure-gene-" + gene.key, gene, model, transcript, selectionId: gene.selection_id })
  }
  for (const transcript of transcripts) {
    const id = String(ids.transcriptGene(transcript))
    if (genes.some((gene) => String(ids.transcriptId(gene)) === id)) continue
    const model = models.find((item) => item.transcript && String(ids.transcriptGene(item.transcript)) === id) || null
    if (model) claimed.add(model.key)
    anchors.push({ key: "structure-tx-" + transcript.key, gene: null, model, transcript, selectionId: transcript.selection_id })
  }
  for (const model of models) {
    if (!claimed.has(model.key)) anchors.push({ key: "structure-model-" + model.key, gene: null, model, transcript: null, selectionId: "" })
  }
  return anchors
}

function dataset(n) {
  const genes = Array.from({ length: n }, (_, id) => ({ id, key: `g${id}`, selection_id: `s${id}` }))
  const transcripts = genes.map(({ id }) => ({ parent: id, key: `t${id}` }))
  const models = transcripts.map((transcript, id) => ({ transcript, key: `m${id}` }))
  return { genes, transcripts, models }
}

function measure(fn, data, samples = 25) {
  for (let i = 0; i < 5; i++) fn(data.genes, data.transcripts, data.models, ids)
  const timings = []
  for (let i = 0; i < samples; i++) {
    const start = performance.now()
    const result = fn(data.genes, data.transcripts, data.models, ids)
    timings.push(performance.now() - start)
    assert.equal(result.length, data.genes.length)
  }
  timings.sort((a, b) => a - b)
  const percentile = (p) => timings[Math.ceil(p * timings.length) - 1]
  return { samples, p50_ms: percentile(0.5), p95_ms: percentile(0.95) }
}

const rows = []
for (const size of [500, 2000, 10000]) {
  const data = dataset(size)
  assert.deepEqual(buildStructureAnchors(data.genes, data.transcripts, data.models, ids), scanAnchors(data.genes, data.transcripts, data.models))
  rows.push({ size, sha256: createHash("sha256").update(JSON.stringify(data)).digest("hex"), scan: measure(scanAnchors, data), indexed: measure(buildStructureAnchors, data), parity: true })
}
const large = dataset(100000)
rows.push({ size: 100000, sha256: createHash("sha256").update(JSON.stringify(large)).digest("hex"), indexed: measure(buildStructureAnchors, large), scan: "not measured" })
console.log(JSON.stringify({ node: process.version, platform: `${os.platform()} ${os.release()} ${os.arch()}`, cpu: os.cpus()[0]?.model, scope: "lookup only; excludes sorting, packRows, SVG and DOM", rows }, null, 2))
