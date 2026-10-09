import { describe, expect, it } from "vitest"
import { ACCENT_PRESETS, contrastRatio, deriveAccentTokens, normalizeAccentColor } from "./accentPalette"

describe("custom accent palette", () => {
  it("accepts only HEX colors and expands short notation", () => {
    expect(normalizeAccentColor("#abc")).toBe("#AABBCC")
    expect(normalizeAccentColor(" #ff00ab ")).toBe("#FF00AB")
    for (const value of ["red", "var(--danger)", "rgb(0,0,0)", "#12", "#00000000", null]) {
      expect(normalizeAccentColor(value)).toBeNull()
    }
  })

  it("keeps primary colors, button text and soft accent labels readable", () => {
    for (const mode of ["light", "dark"]) {
      const bg = mode === "dark" ? "#172033" : "#FFFFFF"
      for (const hex of ["#FFFFFF", "#000000", "#777777", "#FFFF00", "#00FFFF", "#420085", ...ACCENT_PRESETS.map((p) => p.hex)]) {
        const tokens = deriveAccentTokens(hex, mode)
        expect(contrastRatio(tokens["--accent"], bg)).toBeGreaterThanOrEqual(4.5)
        expect(contrastRatio(tokens["--accent"], tokens["--primary-foreground"])).toBeGreaterThanOrEqual(4.5)
        expect(contrastRatio(tokens["--accent-foreground"], tokens["--accent-soft"])).toBeGreaterThanOrEqual(4.5)
      }
    }
  })
})
