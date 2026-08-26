// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { fireEvent, render, screen, cleanup } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import GenomeContextPanel from "./GenomeContextPanel"

const context = {
  sequence: "ACGT".repeat(2500),
  seqid: "chr1",
  start: 0,
  end: 10000,
  position: 5000,
  target_start: 4999,
}

const pair = {
  pair_id: 0,
  rank: 1,
  left_start: 100,
  left_length: 20,
  right_start: 280,
  right_length: 20,
  product_size: 200,
  left_seq: "ACGTACGTACGTACGTACGT",
  right_seq: "TGCATGCATGCATGCATGCA",
  validation_score: 93.4,
}

describe("GenomeContextPanel", () => {
  afterEach(() => cleanup())

  it("combines primer overlays with context and reveals hover details", () => {
    render(
      <LanguageProvider initialLang="en">
        <GenomeContextPanel
          context={context}
          coordinateMode
          coordinateOffset={0}
          features={[{ feature_id: "gene-alpha", type: "gene", start: 500, end: 900 }]}
          pairs={[pair]}
          regions={{ target: [{ start: 100, length: 200 }] }}
        />
      </LanguageProvider>,
    )

    fireEvent.mouseEnter(screen.getByRole("button", { name: "Primer pair #1" }))
    expect(screen.getByText("Amplicon: 200 bp")).toBeTruthy()
    expect(screen.getByText("Validation score: 93.4")).toBeTruthy()

    fireEvent.mouseEnter(screen.getByRole("button", { name: "gene-alpha" }))
    expect(screen.getByText("Type: Gene")).toBeTruthy()
  })
})
