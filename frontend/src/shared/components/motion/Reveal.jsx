import { cn } from "@/lib/utils"
import { DURATION, EASE_OUT, STAGGER_MS } from "@/shared/lib/timing"

/**
 * Staggered entrance for a set of cards.
 *
 * Ant's motion guidance is "one wave, short delays": the delay is derived from
 * the item's index rather than passed around, and it is capped so the last card
 * of a long list does not appear two seconds after the first. The animation
 * itself lives in theme.css (`[data-reveal]`), which is also where the
 * `prefers-reduced-motion` override lives — so nothing here can keep animating
 * after the user asked it to stop.
 */
export function Reveal({ index = 0, as: Tag = "div", delay, className, style, children, ...props }) {
  const ms = delay ?? Math.min(index, 8) * STAGGER_MS
  return (
    <Tag
      data-reveal="true"
      className={cn(className)}
      style={{ "--reveal-delay": `${ms}ms`, ...style }}
      {...props}
    >
      {children}
    </Tag>
  )
}

export { DURATION, EASE_OUT }
