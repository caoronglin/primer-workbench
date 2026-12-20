// @vitest-environment jsdom
import { describe, expect, it } from "vitest"
import { featureKind } from "./GenomeContextPanel"

const cases = [
  [{ type: "gene" }, "gene"],
  [{ type: "mRNA" }, "transcript"],
  [{ type: "CDS" }, "cds"],
  [{ type: "exon" }, "exon"],
  [{ type: "five_prime_UTR" }, "five_prime_utr"],
  [{ type: "three_prime_UTR" }, "three_prime_utr"],
  [{ type: "polypeptide" }, "protein"],
  [{ type: "protein" }, "protein"],
  [{ type: "mature_peptide" }, "protein"],
  [{ type: "signal_peptide" }, "protein"],
  [{ type: "repeat_region" }, "repeat"],
  [{ type: "unknown_feature" }, "feature"],
]

describe("context annotation kind classification", () => {
  it.each(cases)("maps %j to %s", (feature, expected) => {
    expect(featureKind(feature)).toBe(expected)
  })
})
