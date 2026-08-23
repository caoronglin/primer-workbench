import { cva } from "class-variance-authority"

import { cn } from "@/lib/utils"

const badgeVariants = cva(
  "inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-medium tracking-wide transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-foreground",
        secondary: "border-transparent bg-secondary text-secondary-foreground",
        outline: "border-border text-foreground bg-surface",
        success: "border-transparent bg-[color-mix(in_srgb,var(--success)_15%,transparent)] text-[color:var(--success)]",
        warning: "border-transparent bg-[color-mix(in_srgb,var(--warn)_15%,transparent)] text-[color:var(--warn)]",
        destructive:
          "border-transparent bg-[color-mix(in_srgb,var(--danger)_12%,transparent)] text-[color:var(--danger)]",
        accent: "border-transparent bg-accent text-accent-foreground",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
)

function Badge({ className, variant, ...props }) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />
}

export { Badge, badgeVariants }
