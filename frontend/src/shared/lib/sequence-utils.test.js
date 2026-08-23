import { describe, expect, it } from "vitest"

import { gcContent, reverseComplement, sanitizeSequence, translateDNA } from "./sequence-utils.js"

describe("sequence utilities", () => {
  it("calculates common DNA transformations", () => {
    expect(reverseComplement("ATGCN")).toBe("NGCAT")
    expect(gcContent("AAGCGC")).toBe(2 / 3)
    expect(translateDNA("ATGGCC")).toBe("MA")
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
