import * as React from "react"

import { cn } from "@/lib/utils"

const Select = React.forwardRef(({ className, children, ...props }, ref) => (
  <select
    ref={ref}
    className={cn(
      "select-control flex h-10 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm shadow-xs " +
        "focus-visible:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-ring " +
        "disabled:cursor-not-allowed disabled:opacity-50 " +
        "appearance-none bg-no-repeat bg-[right_0.6rem_center] bg-[length:1.1rem] pr-9",
      className,
    )}
    {...props}
  >
    {children}
  </select>
))
Select.displayName = "Select"

export { Select }
