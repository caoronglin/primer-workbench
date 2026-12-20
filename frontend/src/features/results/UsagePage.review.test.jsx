// @vitest-environment jsdom
// G3 review test: the in-app usage guide advertised only `.fasta/.fa/.fna` plus
// `.gz`, while every related picker already accepts BGZF (`.bgz`/`.bgzf`). The
// guide must name BGZF in both languages so the copy matches the capability.
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import UsagePage from "./UsagePage"

function renderGuide(lang) {
  return render(
    <LanguageProvider initialLang={lang}>
      <UsagePage />
    </LanguageProvider>,
  )
}

describe("Usage guide compression formats", () => {
  afterEach(cleanup)

  it("names BGZF in the Chinese guide", () => {
    const { container } = renderGuide("zh")
    const text = container.textContent
    expect(text).toContain("BGZF")
    expect(text).toContain(".bgz")
    expect(text).toContain(".bgzf")
  })

  it("names BGZF in the English guide", () => {
    const { container } = renderGuide("en")
    const text = container.textContent
    expect(text).toContain("BGZF")
    expect(text).toContain(".bgz")
    expect(text).toContain(".bgzf")
  })
})
