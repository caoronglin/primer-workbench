import { useEffect, useId, useRef, useState } from "react"
import { Check, Palette, RotateCcw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useTheme } from "@/app/AppProviders"
import { useI18n } from "@/shared/lib/i18n"
import { ACCENT_PRESETS, DEFAULT_ACCENT, normalizeAccentColor } from "@/shared/lib/accentPalette"

/** One non-modal palette; semantic status colors stay untouched. */
export default function ColorPalette() {
  const { t } = useI18n()
  const { accentColor, setAccentColor, resetAccentColor } = useTheme()
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState(() => accentColor || DEFAULT_ACCENT)
  const rootRef = useRef(null)
  const fieldId = useId()
  const panelId = useId()

  useEffect(() => setDraft(accentColor || DEFAULT_ACCENT), [accentColor])

  useEffect(() => {
    if (!open) return
    function handlePointerDown(event) {
      if (!rootRef.current?.contains(event.target)) setOpen(false)
    }
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        setOpen(false)
        rootRef.current?.querySelector("button")?.focus()
      }
    }
    document.addEventListener("pointerdown", handlePointerDown)
    document.addEventListener("keydown", handleKeyDown)
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown)
      document.removeEventListener("keydown", handleKeyDown)
    }
  }, [open])

  const valid = normalizeAccentColor(draft)
  function updateDraft(value) {
    setDraft(value)
    const normalized = normalizeAccentColor(value)
    if (normalized) setAccentColor(normalized)
  }
  function reset() {
    resetAccentColor()
    setDraft(DEFAULT_ACCENT)
  }

  return (
    <div className="relative" ref={rootRef}>
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("theme.palette")}
        title={t("theme.palette")}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((value) => !value)}
      >
        <Palette className="h-4 w-4" />
      </Button>
      {open && (
        <section
          id={panelId}
          role="dialog"
          aria-label={t("theme.palette")}
          className="absolute right-0 top-full z-50 mt-2 w-[min(19rem,calc(100vw-1rem))] rounded-lg border border-border bg-card p-4 text-card-foreground shadow-lg"
        >
          <p className="mb-2 text-sm font-semibold">{t("theme.accentTitle")}</p>
          <div className="mb-3 grid grid-cols-6 gap-2" role="group" aria-label={t("theme.presets")}>
            {ACCENT_PRESETS.map((preset) => {
              const selected = accentColor === preset.hex
              return (
                <button
                  key={preset.id}
                  type="button"
                  aria-label={t("theme.preset." + preset.id)}
                  aria-pressed={selected}
                  title={t("theme.preset." + preset.id)}
                  onClick={() => setAccentColor(preset.hex)}
                  style={{ backgroundColor: preset.hex }}
                  className="flex h-9 w-9 items-center justify-center rounded-full border-2 border-white text-white shadow-sm outline-offset-2 focus-visible:outline focus-visible:outline-primary"
                >
                  {selected && <Check className="h-4 w-4" aria-hidden="true" />}
                </button>
              )
            })}
          </div>
          <label htmlFor={fieldId} className="mb-1 block text-xs font-medium">{t("theme.custom")}</label>
          <div className="flex items-center gap-2">
            <input
              type="color"
              value={valid || accentColor || DEFAULT_ACCENT}
              aria-label={t("theme.pickColor")}
              onChange={(event) => updateDraft(event.target.value)}
              className="h-9 w-12 cursor-pointer rounded border border-border bg-transparent p-1"
            />
            <input
              id={fieldId}
              type="text"
              value={draft}
              onChange={(event) => updateDraft(event.target.value)}
              aria-invalid={!valid}
              aria-describedby={!valid ? panelId + "-help" : undefined}
              spellCheck={false}
              maxLength={7}
              placeholder="#0F766E"
              className="h-9 min-w-0 flex-1 rounded border border-border bg-background px-2 font-mono text-sm"
            />
          </div>
          {!valid && <p id={panelId + "-help"} className="mt-1 text-xs text-destructive">{t("theme.invalidColor")}</p>}
          <p className="mt-2 text-xs text-muted-foreground">{t("theme.contrastHint")}</p>
          <Button variant="outline" size="sm" className="mt-3 w-full gap-2" onClick={reset}>
            <RotateCcw className="h-3.5 w-3.5" />{t("theme.reset")}
          </Button>
        </section>
      )}
    </div>
  )
}
