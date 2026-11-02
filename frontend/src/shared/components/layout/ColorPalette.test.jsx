// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import { ThemeProvider, useTheme } from "@/shared/hooks/useTheme"
import { ACCENT_STORAGE_KEY, DEFAULT_ACCENT, contrastRatio } from "@/shared/lib/accentPalette"
import { findA11yViolations } from "@/test-utils/a11y"
import ColorPalette from "./ColorPalette"

function CurrentAccent() {
  const { accentColor, theme, toggleTheme } = useTheme()
  return (
    <>
      <span data-testid="accent">{accentColor || "default"}</span>
      <span data-testid="mode">{theme}</span>
      <button type="button" onClick={toggleTheme}>Switch mode</button>
    </>
  )
}

function mount(language = "en") {
  return render(
    <ThemeProvider defaultTheme="light">
      <LanguageProvider initialLang={language}>
        <ColorPalette />
        <CurrentAccent />
      </LanguageProvider>
    </ThemeProvider>,
  )
}

afterEach(() => {
  cleanup()
  window.localStorage.clear()
  document.documentElement.classList.remove("dark")
  for (const token of ["--accent", "--accent-soft", "--accent-strong", "--accent-foreground", "--primary-foreground", "--ring"]) {
    document.documentElement.style.removeProperty(token)
  }
})

describe("header color palette", () => {
  it("applies a preset, persists it and restores original CSS tokens", async () => {
    mount()
    fireEvent.click(screen.getByRole("button", { name: "Color palette" }))
    fireEvent.click(screen.getByRole("button", { name: "Blue" }))
    expect(screen.getByTestId("accent").textContent).toBe("#2563EB")
    await waitFor(() => expect(window.localStorage.getItem(ACCENT_STORAGE_KEY)).toBe("#2563EB"))
    expect(document.documentElement.style.getPropertyValue("--accent")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Restore default accent" }))
    await waitFor(() => expect(screen.getByTestId("accent").textContent).toBe("default"))
    expect(window.localStorage.getItem(ACCENT_STORAGE_KEY)).toBeNull()
    expect(document.documentElement.style.getPropertyValue("--accent")).toBe("")
  })

  it("loads a stored color and preserves custom HEX across dark-mode changes", async () => {
    window.localStorage.setItem(ACCENT_STORAGE_KEY, "#ab2367")
    mount("zh")
    expect(screen.getByTestId("accent").textContent).toBe("#AB2367")
    fireEvent.click(screen.getByRole("button", { name: "调色盘" }))
    fireEvent.change(screen.getByRole("textbox", { name: "自定义 HEX 颜色" }), { target: { value: "#ffcc00" } })
    await waitFor(() => expect(screen.getByTestId("accent").textContent).toBe("#FFCC00"))
    fireEvent.click(screen.getByRole("button", { name: "Switch mode" }))
    await waitFor(() => expect(screen.getByTestId("mode").textContent).toBe("dark"))
    const color = document.documentElement.style.getPropertyValue("--accent")
    expect(contrastRatio(color, "#172033")).toBeGreaterThanOrEqual(4.5)
    expect(window.localStorage.getItem(ACCENT_STORAGE_KEY)).toBe("#FFCC00")
  })

  it("rejects incomplete HEX text and closes with Escape without hiding focus", async () => {
    const { container } = mount()
    fireEvent.click(screen.getByRole("button", { name: "Color palette" }))
    const input = screen.getByRole("textbox", { name: "Custom HEX color" })
    fireEvent.change(input, { target: { value: "#g" } })
    expect(input.getAttribute("aria-invalid")).toBe("true")
    expect(screen.getByTestId("accent").textContent).toBe("default")
    expect(await findA11yViolations(container)).toEqual([])
    fireEvent.keyDown(document, { key: "Escape" })
    expect(screen.queryByRole("dialog", { name: "Color palette" })).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Color palette" }))
    expect(DEFAULT_ACCENT).toBe("#0F766E")
  })
})
