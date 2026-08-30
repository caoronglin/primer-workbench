import * as React from "react"

import { cn } from "@/lib/utils"

const SELECT_DENSITIES = {
  default: "h-10 px-3 text-sm",
  sm: "h-9 px-2.5 text-xs",
  compact: "h-8 px-2.5 text-xs",
}

const Select = React.forwardRef(({ className, children, density = "default", ...props }, ref) => (
  <select
    ref={ref}
    className={cn(
      "select-control w-full rounded-lg border border-border bg-surface py-2 pr-9 shadow-xs outline-none transition-[background-color,border-color,box-shadow] duration-150 ease-out",
      "cursor-pointer hover:border-primary/45 hover:bg-primary/[0.035]",
      "focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background",
      "aria-[invalid=true]:border-destructive aria-[invalid=true]:focus-visible:ring-destructive/25",
      "disabled:cursor-not-allowed disabled:border-border disabled:bg-muted/55 disabled:text-muted-foreground disabled:opacity-100",
      "appearance-none bg-no-repeat bg-[right_0.7rem_center] bg-[length:1rem]",
      SELECT_DENSITIES[density] || SELECT_DENSITIES.default,
      className,
    )}
    {...props}
  >
    {children}
  </select>
))
Select.displayName = "Select"

export { Select }
