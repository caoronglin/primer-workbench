import * as React from "react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { NAV_ITEMS } from "@/app/navigation"
import { useI18n } from "@/shared/lib/i18n"

function NavButton({ item, label, active, collapsed, onNavigate, onHover, onLeave, hoveredId }) {
  const Icon = item.icon
  const button = (
    <Button
      variant="ghost"
      onClick={() => onNavigate?.(item.id)}
      onMouseEnter={() => onHover?.(item.id)}
      onMouseLeave={() => onLeave?.(item.id)}
      onFocus={() => onHover?.(item.id)}
      onBlur={() => onLeave?.(item.id)}
      aria-current={active ? "page" : undefined}
      aria-label={collapsed ? label : undefined}
      data-tooltip={collapsed ? label : undefined}
      // Set inline because the button variant's own colour wins the cascade
      // against a text utility: `--primary` is not defined in this theme, so
      // `text-primary` resolved to nothing and the active row rendered body
      // text dark beside a teal bar — half-emphasised. The token that does
      // exist for this is `--sidebar-active-fg`.
      style={active ? { color: "var(--sidebar-active-fg)" } : undefined}
      className={cn(
        "w-full justify-start gap-3 px-3 font-normal",
        collapsed && "justify-center px-0 w-10 mx-auto",
        item.priority && !active && "bg-primary/5 font-medium text-primary",
        active &&
          "bg-[var(--sidebar-active)] font-semibold hover:bg-[var(--sidebar-active)] border-l-2 border-primary pl-[10px]",
        !active && "hover:bg-[var(--sidebar-hover)]",
      )}
    >
      <Icon className={cn("h-4 w-4 shrink-0", active && "stroke-[2.5]")} aria-hidden="true" />
      {!collapsed && <span className="truncate">{label}</span>}
    </Button>
  )
  if (!collapsed) return button
  return (
    <li className="relative">
      {button}
      {/* Driven by React rather than a `group-hover:` rule: Tailwind compiles
          those inside `@media (hover:hover)`, which a headless or
          touch-primary client reports as not matching, so the label would
          simply never appear there. State also covers keyboard focus, which a
          CSS-only tooltip cannot. */}
      {hoveredId === item.id && (
        <span
          role="tooltip"
          className="pointer-events-none absolute left-full top-1/2 z-50 ml-2 -translate-y-1/2 whitespace-nowrap rounded-md border border-border bg-popover px-2 py-1 text-xs text-popover-foreground shadow-md"
        >
          {label}
        </span>
      )}
    </li>
  )
}

/**
 * Left sidebar navigation. Renders visible NAV_ITEMS; archived entries
 * (`hidden: true`, e.g. the experimental methylation page) live in a
 * collapsed "history" section so old bookmarks keep working without
 * cluttering the primary workflow.
 */
export default function Sidebar({ activeView, onNavigate, collapsed = false }) {
  const { language } = useI18n()
  const otherLabel = language === "zh" ? "其他功能" : "Other"
  // The rail is a list of what the user came here to do. Specialist tools
  // stay reachable but stop competing with that list for the same column.
  const primaryItems = NAV_ITEMS.filter((item) => !item.hidden && !item.group)
  const otherItems = NAV_ITEMS.filter((item) => item.group === "other" || (item.hidden && item.id === "methylation"))
  const otherHoldsActive = otherItems.some((item) => item.id === activeView)
  // The rail shows icons only, so the name has to arrive on hover or focus.
  const [hoveredId, setHoveredId] = React.useState(null)

  const renderItems = (items) =>
    items.map((item) => {
      const button = (
        <NavButton
          item={item}
          label={language === "zh" ? item.labelZh : item.labelEn}
          active={activeView === item.id}
          collapsed={collapsed}
          hoveredId={hoveredId}
          onNavigate={onNavigate}
          onHover={setHoveredId}
          onLeave={() => setHoveredId((current) => (current === item.id ? null : current))}
        />
      )
      // Collapsed, the entry carries its own relative wrapper for the tooltip.
      return collapsed ? <React.Fragment key={item.id}>{button}</React.Fragment> : <li key={item.id}>{button}</li>
    })

  return (
    <aside
      data-sidebar="true"
      className={cn(
        "flex h-full flex-col border-r bg-[var(--sidebar-bg)] text-[var(--sidebar-fg)] transition-[width]",
        collapsed ? "w-14" : "w-56",
      )}
    >
      <div className={cn("flex items-center gap-2 border-b px-3 py-3", collapsed && "justify-center px-0")}>
        {collapsed ? (
          <span className="text-lg font-bold text-primary">D5</span>
        ) : (
          <>
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground font-bold">
              D5
            </span>
            <span className="text-sm font-semibold leading-tight">
              D509
              <span className="block text-xs font-normal text-[var(--sidebar-muted)]">
                {language === "zh" ? "引物设计平台" : "Primer Design Platform"}
              </span>
            </span>
          </>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto py-3">
        <ul className="space-y-1 px-2">{renderItems(primaryItems)}</ul>
        {otherItems.length > 0 && (
          <div className="mt-3 px-2" data-testid="nav-other">
            <details
              className="group"
              open={otherHoldsActive || undefined}
              data-testid="nav-other-group"
            >
              <summary
                className={cn(
                  "flex cursor-pointer list-none items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium text-[var(--sidebar-muted)] hover:bg-[var(--sidebar-hover)]",
                  collapsed && "justify-center px-0",
                )}
                aria-label={otherLabel}
              >
                {collapsed ? (
                  <span aria-hidden="true">⋯</span>
                ) : (
                  <>
                    <span className="truncate">{otherLabel}</span>
                    <svg
                      className="ml-auto h-3.5 w-3.5 shrink-0 transition-transform group-open:rotate-180"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      aria-hidden="true"
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                  </>
                )}
              </summary>
              <ul className="mt-1 space-y-1">{renderItems(otherItems)}</ul>
            </details>
          </div>
        )}
      </nav>

      <div className={cn("border-t p-2 text-xs font-medium text-[var(--sidebar-muted)]", collapsed && "text-center")}>
        {collapsed ? `V${__APP_VERSION__}` : `D509引物设计平台 · ${__APP_VERSION__}`}
      </div>
    </aside>
  )
}
