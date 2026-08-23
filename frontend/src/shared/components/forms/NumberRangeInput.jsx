import { useCallback } from "react"
import { cn } from "@/lib/utils"
import { Input } from "@/components/ui/input"
import { useI18n } from "@/shared/lib/i18n"

/**
 * Min / Opt / Max triple numeric input (e.g. 18-20-24 for primer size).
 * Value is a dash-joined string "min-opt-max" (or "min-max" for pairs).
 * Pass `pair` to render two inputs only.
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
  disabled,
}) {
  const { t } = useI18n()
  const parts = (value || "").split(/[-,，\s]+/).filter(Boolean)
  const minVal = parts[0] ?? ""
  const optVal = parts[1] ?? ""
  const maxVal = parts[2] ?? (pair ? "" : parts[1] ?? "")
  // For pairs the layout is [min] — [max]
  // For triples it is [min] — [opt] — [max]

  const emit = useCallback(
    (min, opt, max) => {
      const vals = pair ? [min, max] : [min, opt, max]
      const str = vals.filter((v) => v !== "" && v != null).join("-")
      onChange?.(str)
    },
    [onChange, pair],
  )

  const commonInputClass = "h-9 text-center"

  if (pair) {
    return (
      <div className={cn("flex items-center gap-1.5", className)} id={id}>
        <Input
          type="number"
          className={commonInputClass}
          placeholder={t("form.min")}
          value={minVal}
          min={minBound}
          max={maxBound}
          step={step}
          disabled={disabled}
          onChange={(e) => emit(e.target.value, "", maxVal)}
        />
        <span className="text-muted-foreground">—</span>
        <Input
          type="number"
          className={commonInputClass}
          placeholder={t("form.max")}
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
    <div className={cn("flex items-center gap-1.5", className)} id={id}>
      <Input
        type="number"
        className={commonInputClass}
        placeholder={t("form.min")}
        value={minVal}
        min={minBound}
        max={maxBound}
        step={step}
        disabled={disabled}
        onChange={(e) => emit(e.target.value, optVal, maxVal)}
      />
      <span className="text-muted-foreground">—</span>
      <Input
        type="number"
        className={commonInputClass}
        placeholder={t("form.opt")}
        value={optVal}
        min={minBound}
        max={maxBound}
        step={step}
        disabled={disabled}
        onChange={(e) => emit(minVal, e.target.value, maxVal)}
      />
      <span className="text-muted-foreground">—</span>
      <Input
        type="number"
        className={commonInputClass}
        placeholder={t("form.max")}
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
