import * as React from "react"

import { cn } from "@/lib/utils"

const Label = React.forwardRef(({ className, ...props }, ref) => (
  // Consumers must pass htmlFor (or wrap the control); the shared wrapper
  // cannot know the control id. See the a11y follow-up in plan.md.
  // eslint-disable-next-line jsx-a11y/label-has-associated-control
  <label
    ref={ref}
    className={cn(
      "text-[13px] font-medium leading-none text-foreground",
      className,
    )}
    {...props}
  />
))
Label.displayName = "Label"

export { Label }
