// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ContextHelp from "./ContextHelp"

afterEach(() => { cleanup() })

function mount() {
  return render(
    <LanguageProvider initialLang="en">
      <ContextHelp helpId="test-help" title="Coordinates">Use [start,end).</ContextHelp>
    </LanguageProvider>,
  )
}

it("never auto-opens, and supports explicit open/close with focus return", () => {
  mount()
  expect(screen.queryByRole("dialog")).toBeNull()

  const trigger = screen.getByRole("button", { name: "Show help: Coordinates" })
  fireEvent.click(trigger)
  expect(screen.getByRole("dialog").textContent).toContain("Use [start,end).")

  fireEvent.click(screen.getByRole("button", { name: "Dismiss help" }))
  expect(screen.queryByRole("dialog")).toBeNull()
  expect(document.activeElement).toBe(trigger)

  fireEvent.click(trigger)
  expect(screen.getByRole("dialog")).toBeTruthy()
  fireEvent.keyDown(document, { key: "Escape" })
  expect(screen.queryByRole("dialog")).toBeNull()
  expect(document.activeElement).toBe(trigger)
})
