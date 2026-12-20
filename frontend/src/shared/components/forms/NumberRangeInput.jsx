import { useCallback } from "react"
import { cn } from "@/lib/utils"
import { Input } from "@/components/ui/input"
import { useI18n } from "@/shared/lib/i18n"

/**
 * Write one slot back into the dash-joined value.
 *
 * A leading sign is stripped rather than stored. The format cannot represent a
 * negative number: "-" is the slot separator, and a value that starts with a
 * dash is indistinguishable from an empty leading slot (which is exactly what
 * clearing min emits). Keeping the sign would make every later slot shift left
 * on the next read -- "-5-20-27" parses back as ["", "5", "20", "27"], so 5
 * would become opt and 20 would become max. These are size / Tm / GC bounds,
 * none of which may be negative, so dropping the sign keeps each box holding
 * its own value and leaves the submitted parameters equal to what is on screen.
 */
function normaliseSlot(v) {
  return String(v ?? "").trim().replace(/^[+-]+/, "")
}

/**
 * Min / Opt / Max triple numeric input (e.g. 18-20-24 for primer size).
 * Value is a dash-joined string "min-opt-max" (or "min-max" for pairs).
 * Pass `pair` to render two inputs only.
 *
 * Slot semantics (do not compact): the value is **slot-positional**. Clearing
 * one slot leaves that slot in place as an empty segment — clearing min of
 * "18-20-27" emits "-20-27", clearing opt emits "18--27", clearing max emits
 * "18-20-". Filtering the empty segments out before joining would slide the
 * surviving values one slot to the left, so a later parse would read opt as min
 * and max as opt and silently rewrite the Primer3 parameters the user still
 * sees on screen (W2 review finding #11). Consumers must therefore split by
 * position and treat an empty segment as "not set" for that slot; see
 * `parseRange` in feature/primer-design/PrimerDesignPage.jsx.
 *
 * Non-negative values only: a sign typed into any box is dropped, because the
 * dash-joined format has no way to spell a negative number without colliding
 * with the leading-empty-slot case (see `normaliseSlot`). The parameters this
 * widget carries — primer size, Tm, GC — are never negative, so nothing real
 * is lost, and it is what keeps the positional contract above true.
 *
 * Accessibility: each input announces its role (Min/Opt/Max) through
 * `aria-label`; pass `labelId` (the id of the visible field label) to expose
 * the whole widget as a labelled group.
 */
export default function NumberRangeInput({
  value,
  onChange,
  pair = false,
  min: minBound,
  max: maxBound,
  step,
  className,
  id,
  labelId,
  disabled,
}) {
  const { t } = useI18n()
  // Slot-positional parse; this widget is the only writer of `value`, so a
  // single "-" separates slots. An empty segment stays in its own slot. Legacy
  // comma/space-separated values are still accepted.
  const segments = String(value ?? "") === ""
    ? []
    : String(value).includes("-") ? String(value).split("-") : String(value).split(/[，,\s]+/)
  const slots = Array.from({ length: pair ? 2 : 3 }, (_, index) => (segments[index] ?? "").trim())
  const minVal = slots[0]
  const optVal = slots[1]
  const maxVal = pair ? slots[1] : slots[2]
  const groupProps = labelId ? { role: "group", "aria-labelledby": labelId } : {}
  // For pairs the layout is [min] — [max]
  // For triples it is [min] — [opt] — [max]

  const emit = useCallback(
    (min, opt, max) => {
      const vals = pair ? [min, max] : [min, opt, max]
      // Keep every slot: joining after filtering would shift the remaining
      // values into the wrong slots and rewrite the submitted parameters.
      onChange?.(vals.map(normaliseSlot).join("-"))
    },
    [onChange, pair],
  )

  const commonInputClass = "h-9 text-center"

  if (pair) {
    return (
      <div className={cn("flex items-center gap-1.5", className)} id={id} {...groupProps}>
        <Input
          type="number"
          className={commonInputClass}
          placeholder={t("form.min")}
          aria-label={t("form.min")}
          value={minVal}
          min={minBound}
          max={maxBound}
          step={step}
          disabled={disabled}
          onChange={(e) => emit(e.target.value, "", maxVal)}
        />
        <span className="text-muted-foreground" aria-hidden="true">—</span>
        <Input
          type="number"
          className={commonInputClass}
          placeholder={t("form.max")}
          aria-label={t("form.max")}
          value={maxVal}
          min={minBound}
          max={maxBound}
          step={step}
          disabled={disabled}
          onChange={(e) => emit(minVal, "", e.target.value)}
        />
      </div>
    )
  }

  return (
    <div className={cn("flex items-center gap-1.5", className)} id={id} {...groupProps}>
      <Input
        type="number"
        className={commonInputClass}
        placeholder={t("form.min")}
        aria-label={t("form.min")}
        value={minVal}
        min={minBound}
        max={maxBound}
        step={step}
        disabled={disabled}
        onChange={(e) => emit(e.target.value, optVal, maxVal)}
      />
      <span className="text-muted-foreground" aria-hidden="true">—</span>
      <Input
        type="number"
        className={commonInputClass}
        placeholder={t("form.opt")}
        aria-label={t("form.opt")}
        value={optVal}
        min={minBound}
        max={maxBound}
        step={step}
        disabled={disabled}
        onChange={(e) => emit(minVal, e.target.value, maxVal)}
      />
      <span className="text-muted-foreground" aria-hidden="true">—</span>
      <Input
        type="number"
        className={commonInputClass}
        placeholder={t("form.max")}
        aria-label={t("form.max")}
        value={maxVal}
        min={minBound}
        max={maxBound}
        step={step}
        disabled={disabled}
        onChange={(e) => emit(minVal, optVal, e.target.value)}
      />
    </div>
  )
}
