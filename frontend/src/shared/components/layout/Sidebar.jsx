import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { NAV_ITEMS } from "@/app/navigation"
import { useI18n } from "@/shared/lib/i18n"

function NavButton({ item, label, active, collapsed, onNavigate }) {
  const Icon = item.icon
  return (
    <Button
      variant="ghost"
      onClick={() => onNavigate?.(item.id)}
      aria-current={active ? "page" : undefined}
      aria-label={collapsed ? label : undefined}
      title={collapsed ? label : undefined}
      className={cn(
        "w-full justify-start gap-3 px-3 font-normal",
        collapsed && "justify-center px-0 w-10 mx-auto",
        item.priority && "bg-primary/5 font-medium text-primary",
        active &&
          "bg-[var(--sidebar-active)] text-primary font-semibold hover:bg-[var(--sidebar-active)] border-l-2 border-primary pl-[10px]",
        !active && "hover:bg-[var(--sidebar-hover)]",
      )}
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
      {!collapsed && <span className="truncate">{label}</span>}
    </Button>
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
  const archiveLabel = language === "zh" ? "历史记录" : "History"
  const visibleItems = NAV_ITEMS.filter((item) => !item.hidden)
  const archivedItems = NAV_ITEMS.filter((item) => item.hidden)
  const archiveHoldsActive = archivedItems.some((item) => item.id === activeView)

  const renderItems = (items) =>
    items.map((item) => (
      <li key={item.id}>
        <NavButton
          item={item}
          label={language === "zh" ? item.labelZh : item.labelEn}
          active={activeView === item.id}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
      </li>
    ))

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
        <ul className="space-y-1 px-2">{renderItems(visibleItems)}</ul>
        {archivedItems.length > 0 && (
          <div className="mt-3 px-2">
            <details
              className="group"
              open={archiveHoldsActive || undefined}
              data-testid="nav-archive"
            >
              <summary
                className={cn(
                  "flex cursor-pointer list-none items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium text-[var(--sidebar-muted)] hover:bg-[var(--sidebar-hover)]",
                  collapsed && "justify-center px-0",
                )}
                aria-label={archiveLabel}
              >
                {collapsed ? (
                  <span title={archiveLabel} aria-hidden="true">⋯</span>
                ) : (
                  <>
                    <span className="truncate">{archiveLabel}</span>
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
              <ul className="mt-1 space-y-1">{renderItems(archivedItems)}</ul>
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
