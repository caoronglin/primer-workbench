import * as React from "react"

import { cn } from "@/lib/utils"

// Single dropdown visual contract. Every dropdown in the app — the native
// Select, the SearchableSelect combobox and menu-style popovers — uses these
// classes, so height, padding, font, border, radius, hover/focus ring,
// disabled state and chevron are identical everywhere. There used to be
// per-call-site "compact"/"sm" variants; they drifted apart, so the trigger
// now has exactly one style.
const SELECT_BASE = [
  "select-control h-10 w-full rounded-lg border border-border bg-surface py-2 pl-3 pr-9 text-sm shadow-xs outline-none",
  "transition-[background-color,border-color,box-shadow] duration-150 ease-out",
  "cursor-pointer hover:border-primary/45 hover:bg-primary/[0.035]",
  "focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background",
  "aria-[invalid=true]:border-destructive aria-[invalid=true]:focus-visible:ring-destructive/25",
  "disabled:cursor-not-allowed disabled:border-border disabled:bg-muted/55 disabled:text-muted-foreground disabled:opacity-100",
].join(" ")

/** Shared trigger classes for native and custom dropdowns. */
export function selectTriggerClass({ className } = {}) {
  return cn(SELECT_BASE, className)
}

// Shared popover/list contract for dropdown menus (searchable select, action
// menus). Keeps panel radius, border, surface and item hover identical.
export const DROPDOWN_PANEL_CLASS = "z-50 rounded-lg border border-border bg-surface p-1.5 shadow-md"

export function dropdownItemClass({ selected = false, className } = {}) {
  return cn(
    "flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm transition-colors",
    "focus-visible:outline-none focus-visible:bg-muted",
    selected ? "bg-primary/10 font-medium text-primary" : "text-foreground hover:bg-muted",
    "disabled:cursor-not-allowed disabled:opacity-50",
    className,
  )
}

const Select = React.forwardRef(({ className, children, ...props }, ref) => (
  <select ref={ref} className={selectTriggerClass({ className })} {...props}>
    {children}
  </select>
))
Select.displayName = "Select"

export { Select }
