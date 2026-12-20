import { useEffect, useRef, useState } from "react"
import { BookOpen, ChevronDown, Globe, Loader2, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, Upload, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/shared/lib/i18n"
import { useTheme } from "@/app/AppProviders"
import { MAX_SEQUENCE_FILE_BYTES, readSequenceFileText } from "@/shared/lib/sequenceFile"
import ColorPalette from "@/shared/components/layout/ColorPalette"
import { useEngineHealth } from "@/shared/api/hooks"

// The compressed-reading implementation lives in the shared module so the plain
// sequence pickers on Primer Design and Sequence Prep can use it too. These
// re-exports keep `Header.jsx` as the module's original public surface.
export {
  COMPRESSED_SEQUENCE_EXTENSIONS,
  isCompressedSequenceFile,
  parseBgzfBlockSize,
  isConcatenatedGzipError,
  SequenceFileError,
  readSequenceFileText,
} from "@/shared/lib/sequenceFile"

/** Quick-design sequence files are capped at the shared decompressed size. */
export const MAX_HEADER_SEQUENCE_FILE_BYTES = MAX_SEQUENCE_FILE_BYTES

export default function Header({ onToggleSidebar, sidebarCollapsed = false, sequenceName = "", onSequenceUpload, mobileNavOpen = false }) {
  const { t, language, setLanguage } = useI18n()
  const uploadRef = useRef(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState("")

  async function handleSequenceUpload(event) {
    const file = event.target.files?.[0]
    event.target.value = ""
    setUploadError("")
    if (!file) return
    if (file.size > MAX_HEADER_SEQUENCE_FILE_BYTES) {
      setUploadError(t("header.sequenceFileTooLarge"))
      return
    }
    setUploading(true)
    try {
      onSequenceUpload?.(await readSequenceFileText(file), file.name)
    } catch (error) {
      setUploadError(t(error?.i18nKey || "header.sequenceFileReadFailed"))
    } finally {
      setUploading(false)
    }
  }
  const { theme, toggleTheme } = useTheme()
  const { data: engineHealth } = useEngineHealth()
  // Tools the user reaches for occasionally (guide, accent colour, language)
  // collapse behind one trigger on narrow screens. A 320px header cannot carry
  // seven icon buttons, and the previous layout simply ran out of the bar.
  const [toolsOpen, setToolsOpen] = useState(false)
  const toolsRef = useRef(null)

  useEffect(() => {
    if (!toolsOpen) return
    const onPointerDown = (event) => {
      if (!toolsRef.current?.contains(event.target)) setToolsOpen(false)
    }
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        setToolsOpen(false)
        toolsRef.current?.querySelector("[data-tools-trigger]")?.focus()
      }
    }
    document.addEventListener("pointerdown", onPointerDown)
    document.addEventListener("keydown", onKeyDown)
    return () => {
      document.removeEventListener("pointerdown", onPointerDown)
      document.removeEventListener("keydown", onKeyDown)
    }
  }, [toolsOpen])

  return (
    <header className="sticky top-0 z-20 border-b border-border/85 bg-[color-mix(in_srgb,var(--surface)_92%,transparent)] shadow-[var(--shadow-xs)] backdrop-blur-md">
      <div className="flex h-14 items-center gap-3 px-4">
      <Button
        id="workbench-nav-toggle"
        variant="ghost"
        size="icon"
        className="md:hidden"
        onClick={onToggleSidebar}
        aria-expanded={mobileNavOpen}
        aria-controls="workbench-navigation"
        aria-label={t("header.toggleSidebar")}
      >
        <Menu className="h-5 w-5" />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        className="hidden md:inline-flex"
        onClick={onToggleSidebar}
        aria-label={sidebarCollapsed ? t("header.expandSidebar") : t("header.collapseSidebar")}
        title={sidebarCollapsed ? t("header.expandSidebar") : t("header.collapseSidebar")}
      >
        {sidebarCollapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
      </Button>

      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <h1 className="truncate text-sm font-semibold leading-tight sm:text-base">
          {t("appTitle")}
        </h1>
        <span
          className="hidden items-center gap-1.5 rounded-full border border-border bg-muted/60 px-2 py-0.5 font-mono text-[11px] text-muted-foreground lg:inline-flex"
          title="Primer3 C Engine & Go Runtime"
        >
          <span className="h-1.5 w-1.5 rounded-full bg-success" aria-hidden="true" />
          <span>{engineHealth?.engine_version || "Primer3 2.6.1 C"} · Go</span>
        </span>
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-1">
        <input
          ref={uploadRef}
          type="file"
          accept=".fa,.fasta,.fna,.fas,.fastq,.fq,.txt,.seq,.gz,.bgz,.bgzf"
          className="hidden"
          aria-label={sequenceName ? t("workspace.replaceSequence") : t("workspace.uploadSequence")}
          onChange={handleSequenceUpload}
        />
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
        <Button
          variant="ghost"
          size="icon"
          className="sm:hidden"
          onClick={() => uploadRef.current?.click()}
          disabled={uploading}
          aria-busy={uploading}
          aria-label={uploading ? t("upload.reading") : sequenceName ? t("workspace.replaceSequence") : t("workspace.uploadSequence")}
          title={sequenceName ? t("workspace.replaceSequence") : t("workspace.uploadSequence")}
        >
          {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
        </Button>
        {sequenceName && (
          // The loaded sequence is the main input of every workspace, so it gets
          // a chip that names it and can be dropped again — not a badge the user
          // has to match against an upload button.
          <span
            className="hidden max-w-[220px] items-center gap-1 rounded-full border border-success/30 bg-success/10 py-0.5 pl-2 pr-1 text-[11px] text-success lg:inline-flex"
            title={sequenceName}
          >
            <span className="truncate">{sequenceName}</span>
            <button
              type="button"
              onClick={() => onSequenceUpload?.("", "")}
              className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full hover:bg-success/20 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
              aria-label={t("header.clearSequence")}
              title={t("header.clearSequence")}
            >
              <X aria-hidden="true" className="h-3 w-3" />
            </button>
          </span>
        )}
        <div className="hidden items-center gap-1 sm:flex">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setLanguage(language === "zh" ? "en" : "zh")}
            title={t("language.switch")}
            aria-label={t("language.switch")}
          >
            <Globe className="h-4 w-4" />
          </Button>

          <a
            href="#/usage"
            title={t("header.guideLabel")}
            aria-label={t("header.guideLabel")}
            className="inline-flex h-9 w-9 items-center justify-center rounded-md text-foreground/80 transition-colors hover:bg-muted hover:text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
          >
            <BookOpen className="h-4 w-4" />
          </a>

          <ColorPalette />
        </div>

        <Button
          variant="ghost"
          size="icon"
          onClick={toggleTheme}
          title={theme === "dark" ? t("theme.light") : t("theme.dark")}
          aria-label={t("header.toggleTheme")}
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>

        <div ref={toolsRef} className="relative sm:hidden">
          <Button
            variant="ghost"
            size="icon"
            data-tools-trigger
            onClick={() => setToolsOpen((open) => !open)}
            aria-expanded={toolsOpen}
            aria-haspopup="menu"
            aria-label={t("header.moreTools")}
            title={t("header.moreTools")}
          >
            <ChevronDown aria-hidden="true" className={toolsOpen ? "h-4 w-4 rotate-180 transition-transform" : "h-4 w-4 transition-transform"} />
          </Button>
          {toolsOpen && (
            <div
              role="menu"
              aria-label={t("header.moreTools")}
              className="ui-motion-enter absolute right-0 top-full z-50 mt-1 w-44 overflow-hidden rounded-md border border-border bg-popover py-1 text-popover-foreground shadow-md"
            >
              <a
                role="menuitem"
                href="#/usage"
                onClick={() => setToolsOpen(false)}
                className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
              >
                <BookOpen aria-hidden="true" className="h-3.5 w-3.5" />
                {t("header.guideLabel")}
              </a>
              <button
                role="menuitem"
                type="button"
                onClick={() => {
                  setToolsOpen(false)
                  setLanguage(language === "zh" ? "en" : "zh")
                }}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
              >
                <Globe aria-hidden="true" className="h-3.5 w-3.5" />
                {t("language.switch")}
              </button>
            </div>
          )}
        </div>
      </div>
      </div>
      {uploadError && (
        <p role="alert" className="border-t px-4 py-2 text-xs text-destructive">
          {uploadError}
        </p>
      )}
    </header>
  )
}
