// @vitest-environment jsdom
import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { LanguageProvider, useT } from "@/shared/lib/i18n"

function Probe({ vars }) {
  const t = useT()
  return <span data-testid="msg">{t("genome.libraryDelete", vars)}</span>
}

function rendered(vars) {
  const { unmount } = render(<LanguageProvider><Probe vars={vars} /></LanguageProvider>)
  const text = screen.getByTestId("msg").textContent
  unmount()
  return text
}

// Substituted values come from user input (file names, template names). A
// string replacement passed to String.replace interprets `$&`, ``$` `` and
// `$'`, so a template called `$&` re-inserted the matched `{name}` text and
// ``$` `` leaked the text before the placeholder.
describe("i18n substitution", () => {
  it("keeps replacement patterns in values verbatim", () => {
    expect(rendered({ name: "$&" })).toBe("Delete template $&")
  })

  it("does not leak the surrounding template for $` / $' values", () => {
    const text = rendered({ name: "$`$'" })
    expect(text).toBe("Delete template $`$'")
    expect(text).not.toContain("{name}")
  })
})
