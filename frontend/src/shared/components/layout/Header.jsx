import { useRef, useState } from "react"
import { BookOpen, CheckCircle2, Globe, Loader2, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, Upload } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/shared/lib/i18n"
import { useTheme } from "@/app/AppProviders"

export default function Header({ onToggleSidebar, sidebarCollapsed = false, engineInfo, sequenceName = "", onSequenceUpload }) {
  const { t, language, setLanguage } = useI18n()
  const uploadRef = useRef(null)
  const [uploading, setUploading] = useState(false)

  async function handleSequenceUpload(event) {
    const file = event.target.files?.[0]
    event.target.value = ""
    if (!file) return
    setUploading(true)
    try {
      onSequenceUpload?.(await file.text(), file.name)
    } catch {
      // The page-level uploader remains available if a browser cannot read the file.
    } finally {
      setUploading(false)
    }
  }
  const { theme, toggleTheme } = useTheme()

  return (
    <header className="sticky top-0 z-20 border-b bg-[color-mix(in_srgb,var(--surface)_96%,transparent)] backdrop-blur-sm">
      <div className="flex h-14 items-center gap-3 px-4">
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
        <input ref={uploadRef} type="file" accept=".fa,.fasta,.fna,.fas,.fastq,.fq,.txt,.seq" className="hidden" onChange={handleSequenceUpload} />
        <Button
          variant="outline"
          size="sm"
          className="hidden h-8 gap-1.5 px-2.5 text-xs sm:inline-flex"
          onClick={() => uploadRef.current?.click()}
          disabled={uploading}
          aria-busy={uploading}
          title={sequenceName ? t("workspace.replaceSequence") : t("workspace.uploadSequence")}
        >
          {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
          <span>{uploading ? t("upload.reading") : sequenceName ? t("workspace.replaceSequence") : t("workspace.uploadSequence")}</span>
        </Button>
        {sequenceName && (
          <span className="hidden max-w-[180px] items-center gap-1 truncate rounded-full bg-success/10 px-2 py-1 text-[11px] text-success lg:inline-flex" title={sequenceName}>
            <CheckCircle2 className="h-3 w-3 shrink-0" />
            <span className="truncate">{sequenceName}</span>
          </span>
        )}
        {engineInfo && (
          <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-success/20 bg-success/10 px-2.5 py-0.5 text-xs font-medium text-success">
            <span className="h-1.5 w-1.5 rounded-full bg-success" />
            Primer3 Web · {engineInfo.version || "3.6.0"}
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
      </div>
      <div className="flex min-h-10 flex-wrap items-center gap-x-2 gap-y-1 border-t border-border/80 bg-[var(--surface-2)] px-4 py-2 text-xs leading-relaxed text-foreground/85">
        <BookOpen className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        <span className="font-semibold text-foreground">{t("header.guideLabel")}</span>
        <span className="min-w-[14rem] flex-1">{t("header.guideSummary")}</span>
        <a className="rounded px-1.5 py-0.5 font-semibold text-primary underline-offset-2 hover:bg-accent hover:text-accent-foreground hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary" href="#/usage">{t("header.guideMore")}</a>
      </div>
    </header>
  )
}
