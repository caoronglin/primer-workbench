import * as React from "react"

import { cn } from "@/lib/utils"

/**
 * Tabs primitive — underlined, lab-instrument style (no pill boxes, no shadows).
 * Active trigger uses a bottom accent border.
 */
const TabsContext = React.createContext(null)

function Tabs({ value, onValueChange, children, className }) {
  return (
    <TabsContext.Provider value={{ value, onValueChange }}>
      <div className={cn("grid gap-4", className)} data-active-tab={value}>
        {children}
      </div>
    </TabsContext.Provider>
  )
}

function TabsList({ children, className, activeValue: forwardedValue, onValueChange: forwardedChange }) {
  const context = React.useContext(TabsContext)
  const activeValue = forwardedValue ?? context?.value
  const onValueChange = forwardedChange ?? context?.onValueChange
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

function TabsTrigger({ value, activeValue: forwardedValue, onValueChange: forwardedChange, className, ...props }) {
  const context = React.useContext(TabsContext)
  const activeValue = forwardedValue ?? context?.value
  const onValueChange = forwardedChange ?? context?.onValueChange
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

function TabsContent({ value, activeValue: forwardedValue, className, ...props }) {
  const context = React.useContext(TabsContext)
  const activeValue = forwardedValue ?? context?.value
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
