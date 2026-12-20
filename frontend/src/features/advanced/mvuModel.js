import { Cmd } from "@/mvu/runtime"
import { apiClient } from "@/shared/api/client"

export function initAdvancedModel(initialTab = "assembly") {
  return {
    tab: initialTab, // "assembly" | "multiplex" | "sanger" | "assays"
    loading: false,
    error: "",
    // 1. Assembly (Gibson / Golden Gate)
    assemblyMode: "gibson",
    assemblyEnzyme: "BsaI",
    assemblyCircular: true,
    fragmentsText:
      ">Vector\nATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCA\n>InsertA\nATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCT",
    assemblyResult: null,
    // 2. Multiplex PCR
    multiplexPrimersText:
      "GAPDH_F\tGAGTCAACGGATTTGGTCGT\nGAPDH_R\tGACAAGCTTCCCGTTCTCAG\nACTB_F\tCATGTACGTTGCTATCCAGGC\nACTB_R\tCTCCTTAATGTCACGCACGAT",
    maxDimerDG: -6.0,
    multiplexResult: null,
    // 3. Sanger (.ab1 / FASTA)
    sangerRef:
      "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCA",
    sangerReadText: "",
    sangerFile: null,
    sangerResult: null,
    // 4. Exon-Junction & SNP ARMS/KASP
    assayMode: "exon-junction",
    exonText:
      ">Exon1\nATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCA\n>Exon2\nATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCT",
    snpSeq:
      "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCAATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCTTGTCATCA",
    snpPos: 40,
    refAllele: "A",
    altAllele: "G",
    kaspMode: "kasp",
    destabilize: true,
    assayResult: null,
  }
}

function parseFastaBlocks(text) {
  const blocks = []
  let cur = null
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim()
    if (!line) continue
    if (line.startsWith(">")) {
      cur = { name: line.slice(1).trim() || `Part_${blocks.length + 1}`, sequence: "" }
      blocks.push(cur)
    } else {
      if (!cur) {
        cur = { name: `Part_${blocks.length + 1}`, sequence: "" }
        blocks.push(cur)
      }
      cur.sequence += line
    }
  }
  return blocks
}

// Pure MVU update(model, msg) => [nextModel, cmd]
export function updateAdvancedModel(model, msg) {
  switch (msg.type) {
    case "SET_FIELD":
      return [{ ...model, [msg.field]: msg.value, error: "" }, Cmd.none()]

    case "RUN_ASSEMBLY": {
      const fragments = parseFastaBlocks(model.fragmentsText)
      return [
        { ...model, loading: true, error: "" },
        Cmd.effect("HTTP_ASSEMBLY", {
          mode: model.assemblyMode,
          enzyme: model.assemblyEnzyme,
          circular: model.assemblyCircular,
          fragments,
        }),
      ]
    }
    case "ASSEMBLY_OK":
      return [{ ...model, loading: false, assemblyResult: msg.data }, Cmd.none()]

    case "RUN_MULTIPLEX": {
      const primers = model.multiplexPrimersText
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean)
        .map((l, idx) => {
          const parts = l.split(/[\t,\s]+/)
          return parts.length >= 2
            ? { name: parts[0], sequence: parts[1] }
            : { name: `P${idx + 1}`, sequence: parts[0] }
        })
      return [
        { ...model, loading: true, error: "" },
        Cmd.effect("HTTP_MULTIPLEX", { primers, max_dimer_dg: Number(model.maxDimerDG) || -6.0 }),
      ]
    }
    case "MULTIPLEX_OK":
      return [{ ...model, loading: false, multiplexResult: msg.data }, Cmd.none()]

    case "RUN_SANGER":
      return [
        { ...model, loading: true, error: "" },
        Cmd.effect("HTTP_SANGER", {
          file: model.sangerFile,
          read: model.sangerReadText,
          reference: model.sangerRef,
        }),
      ]
    case "SANGER_OK":
      return [{ ...model, loading: false, sangerResult: msg.data }, Cmd.none()]

    case "RUN_ASSAY": {
      if (model.assayMode === "exon-junction") {
        const exons = parseFastaBlocks(model.exonText).map((b) => b.sequence)
        return [
          { ...model, loading: true, error: "" },
          Cmd.effect("HTTP_EXON_JUNCTION", { gene_id: "target_mRNA", exon_sequences: exons }),
        ]
      }
      return [
        { ...model, loading: true, error: "" },
        Cmd.effect("HTTP_SNP_ARMS", {
          sequence: model.snpSeq,
          snp_position: Number(model.snpPos),
          ref_allele: model.refAllele,
          alt_allele: model.altAllele,
          mode: model.kaspMode,
          destabilize_mismatch: model.destabilize,
        }),
      ]
    }
    case "ASSAY_OK":
      return [{ ...model, loading: false, assayResult: msg.data }, Cmd.none()]

    case "EFFECT_FAILED":
      return [{ ...model, loading: false, error: msg.error }, Cmd.none()]

    default:
      return [model, Cmd.none()]
  }
}

// Isolated Effect Interpreter (all backend HTTP I/O lives exclusively here)
export async function runAdvancedEffect(cmd, dispatch) {
  switch (cmd.type) {
    case "HTTP_ASSEMBLY": {
      const path = cmd.payload.mode === "golden-gate" ? "/api/v1/assembly/golden-gate" : "/api/v1/assembly/gibson"
      const data = await apiClient.post(path, {
        fragments: cmd.payload.fragments,
        circular: cmd.payload.circular,
        enzyme: cmd.payload.enzyme,
      })
      dispatch({ type: "ASSEMBLY_OK", data })
      return
    }
    case "HTTP_MULTIPLEX": {
      const data = await apiClient.post("/api/v1/multiplex/matrix", cmd.payload)
      dispatch({ type: "MULTIPLEX_OK", data })
      return
    }
    case "HTTP_SANGER": {
      let data
      if (cmd.payload.file) {
        const fd = new FormData()
        fd.append("file", cmd.payload.file)
        fd.append("reference", cmd.payload.reference)
        data = await apiClient.postForm("/api/v1/sanger/align", fd)
      } else {
        data = await apiClient.post("/api/v1/sanger/align", {
          read: cmd.payload.read,
          reference: cmd.payload.reference,
        })
      }
      dispatch({ type: "SANGER_OK", data })
      return
    }
    case "HTTP_EXON_JUNCTION": {
      const data = await apiClient.post("/api/v1/assays/exon-junction", cmd.payload)
      dispatch({ type: "ASSAY_OK", data })
      return
    }
    case "HTTP_SNP_ARMS": {
      const data = await apiClient.post("/api/v1/assays/snp-arms", cmd.payload)
      dispatch({ type: "ASSAY_OK", data })
      return
    }
  }
}
