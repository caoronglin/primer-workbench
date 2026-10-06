// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, expect, it } from "vitest"
import { LanguageProvider, useT } from "@/shared/lib/i18n"

function SaveLabels() {
  const t = useT()
  return <div>{t("synthesis.templateName")} | {t("synthesis.saveTemplate")} | {t("synthesis.templateSaved", { name: "probe" })}</div>
}

afterEach(cleanup)

it.each(["zh", "en"])("defines real save-template translations for %s", (initialLang) => {
  render(<LanguageProvider initialLang={initialLang}><SaveLabels /></LanguageProvider>)
  expect(screen.getByText(/probe/).textContent).not.toContain("synthesis.")
})
