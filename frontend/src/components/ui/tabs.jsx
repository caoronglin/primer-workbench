import * as React from "react"

import { cn } from "@/lib/utils"

/**
 * Tabs primitive — underlined, lab-instrument style (no pill boxes, no shadows).
 * Active trigger uses a bottom accent border.
 *
 * WAI-ARIA APG "Tabs" pattern:
 * - role="tablist" / role="tab" / role="tabpanel"
 * - each Tabs instance owns a React.useId() prefix, so two groups that reuse the
 *   same value never collide on trigger/panel ids
 * - each trigger has an id and aria-controls pointing at its panel; the panel
 *   gets the matching id and an aria-labelledby pointing back at the trigger
 * - inactive panels stay mounted but hidden, so aria-controls never dangles
 * - roving tabIndex: the active trigger is the tab stop (tabIndex=0), the
 *   inactive triggers are reachable by keyboard only (tabIndex=-1)
 * - ArrowRight/ArrowLeft move focus and select the next/previous trigger
 *   (wrap-around); Home/End jump to the first/last trigger (automatic
 *   activation, as recommended by the APG)
 */
const TabsContext = React.createContext(null)

function triggerId(baseId, value) {
  return `${baseId ?? "tabs"}-trigger-${String(value)}`
}

function panelId(baseId, value) {
  return `${baseId ?? "tabs"}-panel-${String(value)}`
}

function isTabsTrigger(child) {
  return React.isValidElement(child) && child.type === TabsTrigger
}

function Tabs({ value, onValueChange, children, className }) {
  const baseId = React.useId()
  const context = React.useMemo(
    () => ({ value, onValueChange, baseId }),
    [value, onValueChange, baseId],
  )
  return (
    <TabsContext.Provider value={context}>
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
        // Only real triggers get the roving-tab keyboard handler; other children
        // (labels, separators) are returned untouched.
        if (!isTabsTrigger(child)) return child
        const consumerOnKeyDown = child.props.onKeyDown
        return React.cloneElement(child, {
          activeValue,
          onValueChange,
          onKeyDown: (event) => {
            // Keep the consumer's handler: run it first, then add tab navigation.
            if (typeof consumerOnKeyDown === "function") consumerOnKeyDown(event)
            const trigger = event.currentTarget
            const triggers = Array.from(
              trigger.parentElement?.querySelectorAll("[data-tabs-trigger]") ?? [],
            )
            if (triggers.length === 0) return
            const position = triggers.indexOf(trigger)
            let next = null
            switch (event.key) {
              case "ArrowRight":
                next = triggers[(position + 1) % triggers.length]
                break
              case "ArrowLeft":
                next = triggers[(position - 1 + triggers.length) % triggers.length]
                break
              case "Home":
                next = triggers[0]
                break
              case "End":
                next = triggers[triggers.length - 1]
                break
              default:
                return
            }
            event.preventDefault()
            next.focus()
            const nextValue = next.getAttribute("data-tabs-value")
            if (nextValue != null) onValueChange?.(nextValue)
          },
        })
      })}
    </div>
  )
}

function TabsTrigger({ value, activeValue: forwardedValue, onValueChange: forwardedChange, className, id, tabIndex, ariaControls, ...props }) {
  const context = React.useContext(TabsContext)
  const activeValue = forwardedValue ?? context?.value
  const onValueChange = forwardedChange ?? context?.onValueChange
  const active = activeValue === value
  return (
    <button
      type="button"
      role="tab"
      id={id ?? triggerId(context?.baseId, value)}
      aria-selected={active}
      aria-controls={ariaControls ?? panelId(context?.baseId, value)}
      data-state={active ? "active" : "inactive"}
      data-tabs-trigger
      data-tabs-value={value}
      tabIndex={tabIndex ?? (active ? 0 : -1)}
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

function TabsContent({ value, activeValue: forwardedValue, className, id, ariaLabelledBy, ...props }) {
  const context = React.useContext(TabsContext)
  const activeValue = forwardedValue ?? context?.value
  const active = value === activeValue
  return (
    <div
      role="tabpanel"
      id={id ?? panelId(context?.baseId, value)}
      aria-labelledby={ariaLabelledBy ?? triggerId(context?.baseId, value)}
      hidden={!active}
      className={cn("outline-none pt-4", className)}
      {...props}
    />
  )
}

export { Tabs, TabsList, TabsTrigger, TabsContent }
