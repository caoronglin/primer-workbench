import { useEffect, useRef, useState } from "react"
import { ChevronDown, FolderSearch } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useT } from "@/shared/lib/i18n"
import { useLocalDataCatalog } from "@/shared/api/hooks"
import StatusMessage from "@/shared/components/feedback/StatusMessage"

export default function LocalDataCatalogPanel() {
  const t = useT()
  const [open, setOpen] = useState(false)
  const [directory, setDirectory] = useState("")
  const [error, setError] = useState(null)
  const scan = useLocalDataCatalog()
  const controller = useRef(null)
  const busy = useRef(false)
  useEffect(() => () => controller.current?.abort(), [])

  async function run(event) {
    event.preventDefault()
    if (busy.current) return
    busy.current = true
    setError(null)
    const current = new AbortController()
    controller.current = current
    try {
      // The request schema is `str | None`; a literal null is rejected with 422,
      // so an empty input is sent as an empty string and normalized server-side.
      await scan.mutateAsync({ directory: directory.trim(), signal: current.signal })
    } catch (failure) {
      if (!current.signal.aborted) setError(failure.message || String(failure))
    } finally {
      busy.current = false
    }
  }

  return <details onToggle={(event) => setOpen(event.currentTarget.open)} className="rounded-lg border bg-card">
    <summary className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
      <FolderSearch className="size-4" aria-hidden="true" />{t("localData.title")}
      <ChevronDown className={`ml-auto size-4 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />
    </summary>
    {open && <div className="space-y-3 border-t p-4">
      <p className="text-sm text-muted-foreground">{t("localData.hint")}</p>
      <form className="flex flex-wrap gap-2" onSubmit={run}>
        <Input className="min-w-0 flex-1" value={directory} disabled={scan.isPending}
          onChange={(event) => setDirectory(event.target.value)} placeholder={t("localData.directoryPlaceholder")} aria-label={t("localData.directory")} />
        <Button type="submit" variant="outline" disabled={scan.isPending}>{scan.isPending ? t("localData.scanning") : t("localData.scan")}</Button>
      </form>
      {error && <StatusMessage type="error">{error}</StatusMessage>}
      {scan.data && <div className="space-y-2 text-sm">
        <p className="break-all text-muted-foreground">{t("localData.root")}: {scan.data.root}</p>
        {scan.data.truncated && <StatusMessage type="warning">{t("localData.truncated")}</StatusMessage>}
        <div className="flex flex-wrap gap-2">{Object.entries(scan.data.counts || {}).map(([kind, count]) => <span key={kind}>{t("localData.kind." + kind)} {count}</span>)}</div>
        {scan.data.files?.length ? <div className="max-h-32 space-y-1 overflow-y-auto">{scan.data.files.slice(0, 12).map((file) =>
          <div key={file.relative_path} className="flex min-w-0 justify-between gap-2"><span className="truncate" title={file.relative_path}>{file.relative_path}</span><span className="shrink-0 text-muted-foreground">{t("localData.kind." + file.kind)}</span></div>,
        )}</div> : <p className="text-muted-foreground">{t("localData.empty")}</p>}
      </div>}
    </div>}
  </details>
}
