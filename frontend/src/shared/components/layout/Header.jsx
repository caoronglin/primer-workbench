import { useRef, useState } from "react"
import { BookOpen, CheckCircle2, Globe, Loader2, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, Upload } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/shared/lib/i18n"
import { useTheme } from "@/app/AppProviders"
import { MAX_SEQUENCE_FILE_BYTES, readSequenceFileText } from "@/shared/lib/sequenceFile"
import ColorPalette from "@/shared/components/layout/ColorPalette"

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

export default function Header({ onToggleSidebar, sidebarCollapsed = false, sequenceName = "", onSequenceUpload }) {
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

  return (
    <header className="sticky top-0 z-20 border-b bg-[color-mix(in_srgb,var(--surface)_96%,transparent)] backdrop-blur-sm">
      <div className="flex h-14 items-center gap-3 px-4">
      <Button
        variant="ghost"
        size="icon"
        className="md:hidden"
        onClick={onToggleSidebar}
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

      <h1 className="min-w-0 flex-1 truncate text-sm font-semibold leading-tight sm:text-base">
        {t("appTitle")}
      </h1>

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
          <span className="hidden max-w-[180px] items-center gap-1 truncate rounded-full bg-success/10 px-2 py-1 text-[11px] text-success lg:inline-flex" title={sequenceName}>
            <CheckCircle2 className="h-3 w-3 shrink-0" />
            <span className="truncate">{sequenceName}</span>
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

        <a
          href="#/usage"
          title={t("header.guideLabel")}
          aria-label={t("header.guideLabel")}
          className="inline-flex h-9 w-9 items-center justify-center rounded-md text-foreground/80 transition-colors hover:bg-muted hover:text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
        >
          <BookOpen className="h-4 w-4" />
        </a>

        <ColorPalette />

        <Button
          variant="ghost"
          size="icon"
          onClick={toggleTheme}
          title={theme === "dark" ? t("theme.light") : t("theme.dark")}
          aria-label={t("header.toggleTheme")}
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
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
