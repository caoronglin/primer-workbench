import * as React from "react"

import { SearchableSelect } from "@/components/ui/searchable-select"
// Re-exported for call sites that build their own menus from the same contract.
export { DROPDOWN_PANEL_CLASS, dropdownItemClass, selectTriggerClass } from "@/components/ui/dropdown"

/**
 * Collect `<option>` entries from declarative children.
 *
 * The shared Select keeps the native `<select><option/></select>` call-site
 * shape (value + onChange + option children) but renders the app's own listbox,
 * so every dropdown in the workbench — including long, clipped option labels —
 * looks and behaves like the searchable picker on the primer-design page.
 */
function optionEntries(children, out = []) {
  React.Children.forEach(children, (child) => {
    if (child == null || typeof child === "boolean") return
    if (Array.isArray(child)) {
      optionEntries(child, out)
      return
    }
    if (typeof child === "string" || typeof child === "number") return
    const type = child.type
    if (type === "option") {
      const label = React.Children.toArray(child.props.children).map(String).join("")
      const value = child.props.value == null ? label : String(child.props.value)
      out.push({ value, label })
      return
    }
    // Fragments and wrapper elements (e.g. `.map` results) are walked through.
    if (child.props?.children != null) optionEntries(child.props.children, out)
  })
  return out
}

/**
 * Drop-in replacement for a native `<select>`.
 *
 * Keeps `value` / `onChange({ target: { value, name } })` / `<option>` children
 * plus `id`, `disabled` and the aria attributes, so existing call sites and
 * tests keep their shape while sharing exactly one dropdown implementation.
 */
const Select = React.forwardRef(function Select({
  children,
  value,
  onChange,
  name,
  disabled = false,
  id,
  className,
  triggerClassName,
  placeholder,
  searchable,
  onBlur,
  "aria-label": ariaLabel,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
  ...rest
}, ref) {
  const options = React.useMemo(() => optionEntries(children), [children])
  const current = value == null ? "" : String(value)
  const selected = options.find((option) => option.value === current)
  const resolvedPlaceholder = placeholder ?? selected?.label ?? options[0]?.label ?? ""

  return (
    <SearchableSelect
      ref={ref}
      id={id}
      value={current}
      onValueChange={(next) => onChange?.({ target: { value: next, name } })}
      onBlur={onBlur}
      options={options}
      disabled={Boolean(disabled)}
      className={className}
      triggerClassName={triggerClassName}
      placeholder={resolvedPlaceholder}
      searchable={searchable ?? options.length > 5}
      aria-label={ariaLabel}
      aria-describedby={ariaDescribedBy}
      aria-invalid={ariaInvalid}
      data-select-value={current}
      {...rest}
    />
  )
})
Select.displayName = "Select"

export { Select }
