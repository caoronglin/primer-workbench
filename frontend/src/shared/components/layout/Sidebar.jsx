import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { NAV_ITEMS } from "@/app/navigation"
import { useI18n } from "@/shared/lib/i18n"

/**
 * Left sidebar navigation. Renders NAV_ITEMS and highlights the active one.
 */
export default function Sidebar({ activeView, onNavigate, collapsed = false }) {
  const { language } = useI18n()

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
          <span className="text-lg font-bold text-primary">P3</span>
        ) : (
          <>
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground font-bold">
              P3
            </span>
            <span className="text-sm font-semibold leading-tight">
              Primer3
              <span className="block text-xs font-normal text-[var(--sidebar-muted)]">
                {language === "zh" ? "引物工作台" : "Workbench"}
              </span>
            </span>
          </>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto py-3">
        <ul className="space-y-1 px-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const label = language === "zh" ? item.labelZh : item.labelEn
            const active = activeView === item.id
            return (
              <li key={item.id}>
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
              </li>
            )
          })}
        </ul>
      </nav>

      <div className={cn("border-t p-2 text-xs font-medium text-[var(--sidebar-muted)]", collapsed && "text-center")}>
        {collapsed ? `V${__APP_VERSION__}` : `Primer3 Web · ${__APP_VERSION__}`}
      </div>
    </aside>
  )
}
