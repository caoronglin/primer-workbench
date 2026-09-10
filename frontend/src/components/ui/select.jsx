import * as React from "react"

import { cn } from "@/lib/utils"

// Shared dropdown visual contract. Both the native Select and the
// SearchableSelect use these classes so every dropdown in the app has the
// same border, radius, height, hover/focus ring, disabled state and chevron.
export const SELECT_DENSITIES = {
  default: "h-10 py-2 pl-3 text-sm",
  sm: "h-9 py-1.5 pl-2.5 text-xs",
  compact: "h-8 py-1.5 pl-2.5 text-xs",
}

const SELECT_BASE = [
  "select-control w-full rounded-lg border border-border bg-surface shadow-xs outline-none",
  "transition-[background-color,border-color,box-shadow] duration-150 ease-out",
  "cursor-pointer hover:border-primary/45 hover:bg-primary/[0.035]",
  "focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background",
  "aria-[invalid=true]:border-destructive aria-[invalid=true]:focus-visible:ring-destructive/25",
  "disabled:cursor-not-allowed disabled:border-border disabled:bg-muted/55 disabled:text-muted-foreground disabled:opacity-100",
].join(" ")

/** Shared trigger classes for native and custom dropdowns. */
export function selectTriggerClass({ density = "default", className } = {}) {
  return cn(SELECT_BASE, SELECT_DENSITIES[density] || SELECT_DENSITIES.default, "pr-9", className)
}

// Shared popover/list contract for dropdown menus (searchable select, action
// menus). Keeps panel radius, border, surface and item hover identical.
export const DROPDOWN_PANEL_CLASS = "z-50 rounded-lg border border-border bg-surface p-1.5 shadow-md"

export function dropdownItemClass({ density = "default", selected = false, className } = {}) {
  return cn(
    "flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left transition-colors",
    "focus-visible:outline-none focus-visible:bg-muted",
    density === "default" ? "text-sm" : "text-xs",
    selected ? "bg-primary/10 font-medium text-primary" : "text-foreground hover:bg-muted",
    "disabled:cursor-not-allowed disabled:opacity-50",
    className,
  )
}

const Select = React.forwardRef(({ className, children, density = "default", ...props }, ref) => (
  <select ref={ref} className={selectTriggerClass({ density, className })} {...props}>
    {children}
  </select>
))
Select.displayName = "Select"

export { Select }
