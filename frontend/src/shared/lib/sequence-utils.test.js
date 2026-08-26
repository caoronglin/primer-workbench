import { describe, expect, it } from "vitest"

import { gcContent, parseFastaRecords, reverseComplement, sanitizeSequence, translateDNA } from "./sequence-utils.js"

describe("sequence utilities", () => {
  it("calculates common DNA transformations", () => {
    expect(reverseComplement("ATGCN")).toBe("NGCAT")
    expect(gcContent("AAGCGC")).toBe(2 / 3)
    expect(translateDNA("ATGGCC")).toBe("MA")
  })

  it("keeps FASTA ids and names while separating records", () => {
    expect(parseFastaRecords(">gene-1 mRNA alpha\nACGT\n>gene-2\nTTAA")).toEqual([
      { id: "gene-1", name: "gene-1 mRNA alpha", sequence: "ACGT" },
      { id: "gene-2", name: "gene-2", sequence: "TTAA" },
    ])
  })

  it("sanitizes FASTA input while reporting removed characters", () => {
    expect(sanitizeSequence(">example\nACGT-X\n")).toEqual({
      normalized: "ACGT-X",
      cleaned: "ACGT",
      removed: ["-", "X"],
      removedCount: 2,
    })
  })
})
