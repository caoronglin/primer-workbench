/** Preserve source order and first-match semantics when associating models. */
export function buildStructureAnchors(genes, transcripts, models, { transcriptId, transcriptGene }) {
  const anchors = []
  const claimed = new Set()
  const geneIds = new Set(genes.map((gene) => String(transcriptId(gene))))
  const modelByGene = new Map()
  const transcriptByGene = new Map()
  // Map's usual last-write-wins would change Array.find's first-match rule.
  for (const model of models) {
    if (!model.transcript) continue
    const id = String(transcriptGene(model.transcript))
    if (!modelByGene.has(id)) modelByGene.set(id, model)
  }
  for (const transcript of transcripts) {
    const id = String(transcriptGene(transcript))
    if (!transcriptByGene.has(id)) transcriptByGene.set(id, transcript)
  }
  for (const gene of genes) {
    const id = String(transcriptId(gene))
    const model = modelByGene.get(id) || null
    if (model) claimed.add(model.key)
    const transcript = model?.transcript || transcriptByGene.get(id) || null
    anchors.push({ key: "structure-gene-" + gene.key, gene, model, transcript, selectionId: gene.selection_id })
  }
  for (const transcript of transcripts) {
    const id = String(transcriptGene(transcript))
    if (geneIds.has(id)) continue
    const model = modelByGene.get(id) || null
    if (model) claimed.add(model.key)
    anchors.push({ key: "structure-tx-" + transcript.key, gene: null, model, transcript, selectionId: transcript.selection_id })
  }
  for (const model of models) {
    if (!claimed.has(model.key)) {
      anchors.push({ key: "structure-model-" + model.key, gene: null, model, transcript: null, selectionId: "" })
    }
  }
  return anchors
}
