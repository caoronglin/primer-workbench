import { BrandAppIcon } from "@/shared/components/brand/BrandIcons"
import * as React from "react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { NAV_GROUPS, NAV_ITEMS } from "@/app/navigation"
import { useI18n } from "@/shared/lib/i18n"
import { useActiveView } from "@/shared/hooks/useActiveView"

const ROW_HEIGHT = 36
const ROW_GAP = 2
// First row sits under the brand header (h-8 icon + py-3) and the nav's own
// padding; measured against the rendered rail, not derived from the CSS.
const RAIL_TOP = 93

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
      data-nav-active={active ? "true" : undefined}
      // The 2px marker is a pseudo-element (see `.nav-item::before` in
      // theme.css) rather than a border: a border would shift the row by 2px
      // when the active item changes and the whole rail would twitch.
      className={cn(
        "nav-item relative w-full justify-start gap-3 overflow-hidden px-3 font-normal",
        collapsed && "mx-auto w-10 justify-center px-0",
        !active && "text-[var(--sidebar-fg)]",
        active && "bg-[var(--sidebar-active)] font-semibold",
        !active && "hover:bg-[var(--sidebar-hover)]",
      )}
    >
      <Icon className={cn("h-4 w-4 shrink-0", active && "stroke-[2.5]")} aria-hidden="true" />
      {!collapsed && <span className="truncate">{label}</span>}
    </Button>
  )
  if (!collapsed) return <li>{button}</li>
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
 * The accent marker that slides between rail rows.
 *
 * Ant Design's motion language asks for one continuous object moving, not two
 * objects fading in and out; a bar that walks from "Thermo" to "Cloning" reads
 * as the same selection moving, which is cheaper to follow than a jump. The bar
 * keeps its geometry and only switches visibility, so moving it is one
 * transform transition.
 */
function MoveBar({ visible, offset, inset }) {
  const style = { top: RAIL_TOP + offset * (ROW_HEIGHT + ROW_GAP) }
  if (!visible) {
    return (
      <li aria-hidden="true" data-nav-indicator="hidden" className="nav-indicator" style={{ ...style, opacity: 0 }} />
    )
  }
  return <li aria-hidden="true" data-nav-indicator="visible" className="nav-indicator" style={{ ...style, inset }} />
}

/**
 * Left sidebar navigation.
 *
 * The rail is a list of what the user came here to do, so it is grouped into
 * Design / Evaluate / Reference instead of one flat column of twelve equal
 * entries. Archived entries (`hidden: true`, e.g. the experimental methylation
 * page) stay folded into a "history" section so old bookmarks keep working
 * without competing with the real work.
 */
export default function Sidebar({ activeView, onNavigate, collapsed = false }) {
  const { t, language } = useI18n()
  const reportedActiveView = useActiveView()
  // Accept a prop (tests, storybook) but prefer the live store the shell writes.
  const currentView = reportedActiveView ?? activeView
  const otherLabel = t("nav.other")
  const primaryItems = NAV_ITEMS.filter((item) => !item.hidden && !item.group)
  const otherItems = NAV_ITEMS.filter((item) => item.group === "other" || (item.hidden && item.id === "methylation"))
  const otherHoldsActive = otherItems.some((item) => item.id === currentView)
  // The rail can be icon-only, so the name has to arrive on hover or focus.
  const [hoveredId, setHoveredId] = React.useState(null)

  // An item without a navGroup still has to render somewhere; park it in the
  // reference section instead of silently dropping a reachable route.
  const sections = NAV_GROUPS.map((groupId) => ({
    id: groupId,
    items: primaryItems.filter((item) => (item.navGroup || "resources") === groupId),
  })).filter((section) => section.items.length > 0)

  // Where the active marker has to live: inside a group, or inside the folded
  // "other" section.
  let activeGroupId = null
  let activeOtherIndex = -1
  for (const section of sections) {
    const index = section.items.findIndex((item) => item.id === currentView)
    if (index >= 0) {
      activeGroupId = section.id
      break
    }
  }
  if (!activeGroupId) activeOtherIndex = otherItems.findIndex((item) => item.id === currentView)

  const renderItems = (items) =>
    items.map((item) => (
      <NavButton
        key={item.id}
        item={item}
        label={language === "zh" ? item.labelZh : item.labelEn}
        active={currentView === item.id}
        collapsed={collapsed}
        hoveredId={hoveredId}
        onNavigate={onNavigate}
        onHover={setHoveredId}
        onLeave={() => setHoveredId((current) => (current === item.id ? null : current))}
      />
    ))

  return (
    <aside
      data-sidebar="true"
      className={cn(
        "flex h-full flex-col border-r bg-[var(--sidebar-bg)] text-[var(--sidebar-fg)]",
        "transition-[width] duration-[300ms] ease-[cubic-bezier(0.645,0.045,0.355,1)]",
        collapsed ? "w-14" : "w-56",
      )}
    >
      <div className={cn("flex items-center gap-2 border-b px-3 py-3", collapsed && "justify-center px-0")}>
        <BrandAppIcon className="h-8 w-8 shrink-0" />
        {/* Collapsed, the wordmark is hidden but the accessible name stays:
            an unnamed banner is a landmark a screen reader cannot announce. */}
        <span className={cn("text-sm font-semibold leading-tight", collapsed && "sr-only")}>
          Primer3
          <span className="block text-xs font-normal text-[var(--sidebar-muted)]">
            {language === "zh" ? "引物设计平台" : "Primer Design Platform"}
          </span>
        </span>
      </div>

      <nav className="flex-1 overflow-y-auto py-3">
        {sections.map((section) => {
          const label = t(`nav.group.${section.id}`)
          const holdsActive = section.items.some((item) => item.id === currentView)
          return (
            <div
              key={section.id}
              data-nav-group={section.id}
              data-nav-group-active={holdsActive ? "true" : undefined}
              aria-label={label}
              role="group"
              className="mb-2 px-2 last:mb-0"
            >
              {!collapsed && (
                <div
                  data-nav-heading={section.id}
                  className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--sidebar-muted)]"
                >
                  {label}
                </div>
              )}
              <ul className="relative space-y-0.5">
                <MoveBar
                  visible={activeGroupId === section.id}
                  offset={section.items.findIndex((item) => item.id === currentView)}
                  inset={12}
                />
                {renderItems(section.items)}
              </ul>
            </div>
          )
        })}

        {otherItems.length > 0 && (
          <div className="mt-3 px-2" data-testid="nav-other">
            <details className="group" open={otherHoldsActive || undefined} data-testid="nav-other-group">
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
                      className="ml-auto h-3.5 w-3.5 shrink-0 transition-transform duration-200 group-open:rotate-180"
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
              <ul className="relative mt-1 space-y-0.5">
                <MoveBar visible={activeOtherIndex >= 0} offset={activeOtherIndex} inset={12} />
                {renderItems(otherItems)}
              </ul>
            </details>
          </div>
        )}
      </nav>

      <div className={cn("border-t p-2 text-xs font-medium text-[var(--sidebar-muted)]", collapsed && "text-center")}>
        {collapsed ? `V${__APP_VERSION__}` : `Primer3 引物设计平台 · V${__APP_VERSION__}`}
      </div>
    </aside>
  )
}
