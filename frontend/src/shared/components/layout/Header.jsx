import { Globe, Moon, Sun, Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/shared/lib/i18n"
import { useTheme } from "@/app/AppProviders"

export default function Header({ onToggleSidebar, sidebarCollapsed = false, engineInfo }) {
  const { t, language, setLanguage } = useI18n()
  const { theme, toggleTheme } = useTheme()

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-[color-mix(in_srgb,var(--surface)_92%,transparent)] px-4 backdrop-blur-sm">
      <Button
        variant="ghost"
        size="icon"
        className="md:hidden"
        onClick={onToggleSidebar}
        aria-label="Toggle sidebar"
      >
        <Menu className="h-5 w-5" />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        className="hidden md:inline-flex"
        onClick={onToggleSidebar}
        aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
        title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
      >
        {sidebarCollapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
      </Button>

      <h1 className="text-base font-semibold leading-tight">
        {t("appTitle")}
      </h1>

      <div className="ml-auto flex items-center gap-1">
        {engineInfo && (
          <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-success/20 bg-success/10 px-2.5 py-0.5 text-xs font-medium text-success">
            <span className="h-1.5 w-1.5 rounded-full bg-success" />
            {engineInfo.version || "Primer3"}
          </span>
        )}

        <Button
          variant="ghost"
          size="icon"
          onClick={() => setLanguage(language === "zh" ? "en" : "zh")}
          title={t("language.switch")}
          aria-label={t("language.switch")}
        >
          <Globe className="h-4 w-4" />
        </Button>

        <Button
          variant="ghost"
          size="icon"
          onClick={toggleTheme}
          title={theme === "dark" ? t("theme.light") : t("theme.dark")}
          aria-label="Toggle theme"
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
      </div>
    </header>
  )
}
