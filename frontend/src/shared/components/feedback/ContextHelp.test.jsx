// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ContextHelp from "./ContextHelp"
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })
function mount() { return render(<LanguageProvider initialLang="en"><ContextHelp helpId="test-help" title="Coordinates">Use [start,end).</ContextHelp></LanguageProvider>) }
it("remembers dismissal and still permits manual reopening", () => {
  vi.stubGlobal("IntersectionObserver", class { constructor(callback) { this.callback = callback } observe() { this.callback([{ isIntersecting: true }]) } disconnect() {} })
  const first = mount(); expect(screen.getByRole("dialog").textContent).toContain("Use [start,end).")
  fireEvent.keyDown(document, { key: "Escape" }); expect(screen.queryByRole("dialog")).toBeNull(); expect(localStorage.getItem("primer3-help-v1:test-help")).toBe("dismissed")
  first.unmount(); mount(); expect(screen.queryByRole("dialog")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: "Show help: Coordinates" })); expect(screen.getByRole("dialog")).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: "Dismiss help" })); expect(screen.queryByRole("dialog")).toBeNull()
})
