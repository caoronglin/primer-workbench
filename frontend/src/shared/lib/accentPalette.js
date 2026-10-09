/** User-selectable accent, constrained to readable UI colors. */
export const ACCENT_STORAGE_KEY = "primer3-accent-color-v1"
export const DEFAULT_ACCENT = "#0F766E"
export const ACCENT_PRESETS = [
  { id: "teal", hex: "#0F766E" },
  { id: "blue", hex: "#2563EB" },
  { id: "indigo", hex: "#4F46E5" },
  { id: "violet", hex: "#7C3AED" },
  { id: "rose", hex: "#BE185D" },
  { id: "amber", hex: "#B45309" },
]
const OVERRIDDEN_TOKENS = [
  "--accent", "--accent-soft", "--accent-strong",
  "--accent-foreground", "--primary-foreground", "--ring",
]

export function normalizeAccentColor(value) {
  if (typeof value !== "string") return null
  const color = value.trim()
  if (/^#[0-9a-f]{6}$/i.test(color)) return color.toUpperCase()
  if (/^#[0-9a-f]{3}$/i.test(color)) {
    return "#" + [...color.slice(1)].map((digit) => digit + digit).join("").toUpperCase()
  }
  return null
}
function rgb(hex) {
  return [1, 3, 5].map((offset) => parseInt(hex.slice(offset, offset + 2), 16))
}
function asHex(parts) {
  return "#" + parts.map((n) => Math.round(n).toString(16).padStart(2, "0")).join("").toUpperCase()
}
function mix(a, b, amount) {
  const start = rgb(a), end = rgb(b)
  return asHex(start.map((n, i) => n * (1 - amount) + end[i] * amount))
}
function brightness(color) {
  const channels = rgb(color).map((channel) => {
    const n = channel / 255
    return n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4
  })
  return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
}
export function contrastRatio(a, b) {
  const l1 = brightness(a), l2 = brightness(b)
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}
function readableAccent(color, background, mode) {
  const toward = mode === "dark" ? "#FFFFFF" : "#000000"
  for (let i = 0; i <= 100; i++) {
    const candidate = mix(color, toward, i / 100)
    if (contrastRatio(candidate, background) >= 4.5) return candidate
  }
  return toward
}
export function deriveAccentTokens(raw, theme = "light") {
  const color = normalizeAccentColor(raw)
  if (!color) return null
  const dark = theme === "dark"
  const background = dark ? "#172033" : "#FFFFFF"
  const accent = readableAccent(color, background, theme)
  const soft = mix(background, accent, dark ? 0.20 : 0.10)
  const strong = readableAccent(accent, soft, theme)
  const [red, green, blue] = rgb(accent)
  return {
    "--accent": accent,
    "--accent-soft": soft,
    "--accent-strong": strong,
    "--accent-foreground": strong,
    "--primary-foreground": contrastRatio(accent, "#FFFFFF") >= 4.5 ? "#FFFFFF" : "#111827",
    "--ring": "rgba(" + red + ", " + green + ", " + blue + ", 0.35)",
  }
}
export function applyAccentPalette(root, color, theme) {
  const tokens = deriveAccentTokens(color, theme)
  for (const property of OVERRIDDEN_TOKENS) {
    if (tokens) root.style.setProperty(property, tokens[property])
    else root.style.removeProperty(property)
  }
}
