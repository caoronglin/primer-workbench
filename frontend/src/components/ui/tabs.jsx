import * as React from "react"

import { cn } from "@/lib/utils"

/**
 * Tabs primitive — underlined, lab-instrument style (no pill boxes, no shadows).
 * Active trigger uses a bottom accent border.
 */
function Tabs({ value, onValueChange, children, className }) {
  return (
    <div className={cn("grid gap-4", className)} data-active-tab={value}>
      {React.Children.map(children, (child) => {
        if (!React.isValidElement(child)) return child
        return React.cloneElement(child, { activeValue: value, onValueChange })
      })}
    </div>
  )
}

function TabsList({ children, className, activeValue, onValueChange }) {
  return (
    <div
      className={cn("flex gap-0 overflow-x-auto border-b border-border bg-transparent px-1", className)}
      data-tabs-list
      role="tablist"
    >
      {React.Children.map(children, (child) => {
        if (!React.isValidElement(child)) return child
        return React.cloneElement(child, { activeValue, onValueChange })
      })}
    </div>
  )
}

function TabsTrigger({ value, activeValue, onValueChange, className, ...props }) {
  const active = activeValue === value
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      data-state={active ? "active" : "inactive"}
      data-tabs-trigger
      className={cn(
        "inline-flex h-9 items-center justify-center whitespace-nowrap border-b-2 border-transparent " +
          "px-3.5 text-[13px] font-medium text-muted-foreground transition-colors " +
          "hover:text-foreground -mb-px bg-transparent rounded-none shadow-none",
        active && "border-accent text-foreground font-semibold",
        className,
      )}
      onClick={() => onValueChange?.(value)}
      {...props}
    />
  )
}

function TabsContent({ value, activeValue, className, ...props }) {
  if (value !== activeValue) return null
  return (
    <div
      role="tabpanel"
      className={cn("outline-none pt-4", className)}
      {...props}
    />
  )
}

export { Tabs, TabsList, TabsTrigger, TabsContent }
