import { expect, it, vi } from "vitest"
import { buildStructureAnchors } from "./structureAnchors"

const identifiers = { transcriptId: (item) => item.id, transcriptGene: (item) => item.parent }

it("keeps first matches, transcript-only anchors, orphan models and input order", () => {
  const genes = [{ id: 1, key: "g1", selection_id: "s1" }, { id: "empty", key: "g2" }]
  const first = { parent: "1", key: "t1" }
  const other = { parent: "missing", key: "t2", selection_id: "s2" }
  const models = [
    { key: "m1", transcript: first },
    { key: "m2", transcript: { parent: 1 } },
    { key: "m3", transcript: other },
    { key: "orphan", transcript: null },
  ]
  const anchors = buildStructureAnchors(genes, [first, other], models, identifiers)
  expect(anchors.map((item) => item.key)).toEqual([
    "structure-gene-g1", "structure-gene-g2", "structure-tx-t2", "structure-model-m2", "structure-model-orphan",
  ])
  expect(anchors[0].model).toBe(models[0])
  expect(anchors[0].transcript).toBe(first)
  expect(anchors[1].model).toBeNull()
  expect(anchors[2].selectionId).toBe("s2")
})

it("falls back to the first transcript without model parts and handles special IDs", () => {
  const gene = Object.freeze({ id: "__proto__", key: "g", selection_id: "selected" })
  const first = Object.freeze({ parent: "__proto__", key: "first" })
  const second = Object.freeze({ parent: "__proto__", key: "second" })
  const anchors = buildStructureAnchors(Object.freeze([gene]), Object.freeze([first, second]), Object.freeze([]), identifiers)
  expect(anchors).toEqual([
    { key: "structure-gene-g", gene, model: null, transcript: first, selectionId: "selected" },
  ])
  expect(buildStructureAnchors([], [], [], identifiers)).toEqual([])
})

it("reads identifiers only linearly even when every gene needs a lookup", () => {
  const n = 2000
  const genes = Array.from({ length: n }, (_, id) => ({ id, key: `g${id}` }))
  const transcripts = genes.map(({ id }) => ({ parent: id, key: `t${id}` }))
  const models = transcripts.map((transcript, id) => ({ transcript, key: `m${id}` }))
  const transcriptId = vi.fn(identifiers.transcriptId)
  const transcriptGene = vi.fn(identifiers.transcriptGene)
  expect(buildStructureAnchors(genes, transcripts, models, { transcriptId, transcriptGene })).toHaveLength(n)
  expect(transcriptId.mock.calls.length + transcriptGene.mock.calls.length).toBeLessThanOrEqual(6 * n)
})
