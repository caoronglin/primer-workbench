import { useMemo, useState } from "react"
import { Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import ConfirmDialog from "@/shared/components/feedback/ConfirmDialog"
import { useI18n, useT } from "@/shared/lib/i18n"
import { cn } from "@/lib/utils"

const PAGE_SIZE = 50
const isReference = (genome) => Boolean(genome.resource_id || genome.is_demo_resource)

/**
 * Turn an ApiError into something the panel can act on. A 409 is the server
 * refusing to delete because a job is still reading the genome: the entry has
 * to stay in the library and the message has to name what the user is waiting
 * for, so it is never reported as a failed removal of something that is fine.
 */
function deleteFailureText(error, t) {
  const details = error?.data?.error?.details
  if (error?.status === 409 && Array.isArray(details?.job_ids) && details.job_ids.length) {
    return t("genome.libraryDeleteBusy", { jobs: details.job_ids.join(", ") })
  }
  return error?.message || t("genome.libraryDeleteFailed")
}

export default function GenomeLibraryPanel({ genomes = [], selectedGenomeId, onSelect, isPending, error, onRetry, busy = false, onDeleted, onDeleteGenome }) {
  const t = useT()
  const { language } = useI18n()
  const [search, setSearch] = useState("")
  const [source, setSource] = useState("all")
  const [page, setPage] = useState(0)
  const [pendingDelete, setPendingDelete] = useState(null)
  const [deleteError, setDeleteError] = useState(null)
  const filtered = useMemo(() => {
    const needle = search.trim().toLocaleLowerCase(language)
    return genomes.filter((genome) => {
      const reference = isReference(genome)
      return (source === "all" || (source === "reference" ? reference : !reference))
        && (!needle || [genome.name, genome.genome_id, genome.resource_id]
          .some((value) => String(value || "").toLocaleLowerCase(language).includes(needle)))
    })
  }, [genomes, search, source, language])
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  // A deletion or refetch can shrink the list while the user is on a later page.
  const visiblePage = Math.min(page, pages - 1)
  const items = filtered.slice(visiblePage * PAGE_SIZE, (visiblePage + 1) * PAGE_SIZE)

  function confirmDelete() {
    if (!pendingDelete) return
    const target = pendingDelete
    setPendingDelete(null)
    setDeleteError(null)
    if (!onDeleteGenome) {
      setDeleteError(t("genome.libraryDeleteFailed"))
      return
    }
    onDeleteGenome(target.genome_id, {
      onSuccess: () => onDeleted?.(target.genome_id),
      onError: (mutationError) => setDeleteError(deleteFailureText(mutationError, t)),
    })
  }

  return (
    <Card>
      <CardHeader className="pb-3"><CardTitle className="text-base">{t("genome.libraryInstalled")}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <Input className="min-w-0 flex-1" aria-label={t("genome.librarySearch")} placeholder={t("genome.librarySearch")}
            value={search} onChange={(event) => { setSearch(event.target.value); setPage(0) }} />
          <select className="h-9 rounded-md border bg-background px-2 text-sm text-foreground" aria-label={t("genome.librarySource")}
            value={source} onChange={(event) => { setSource(event.target.value); setPage(0) }}>
            <option value="all">{t("genome.libraryAllSources")}</option>
            <option value="upload">{t("genome.sourceUpload")}</option>
            <option value="reference">{t("genome.sourceBundled")}</option>
          </select>
        </div>
        {busy && <p className="text-xs text-muted-foreground">{t("genome.libraryBusy")}</p>}
        {error && <div role="alert" className="flex items-center justify-between gap-2 text-sm text-destructive">
          <span>{t("genome.libraryError")}</span>
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>{t("genome.libraryRetry")}</Button>
        </div>}
        {isPending ? <p role="status" className="text-sm text-muted-foreground">{t("genome.loading")}</p>
          : <>
            <p role="status" className="text-xs text-muted-foreground">{t("genome.libraryCount", { shown: items.length, matched: filtered.length, total: genomes.length })}</p>
            {!filtered.length && !error && <p className="text-sm text-muted-foreground">{t(genomes.length ? "genome.libraryNoMatches" : "genome.libraryEmpty")}</p>}
            <div className="max-h-80 space-y-1 overflow-y-auto">
              {items.map((genome) => {
                // Two entries may share a display name — dedup is by content,
                // so one entry per optimisation run under one family name is
                // ordinary. Nothing is lost by that, but two rows that read
                // alike, each with its own delete button, are a coin flip. The
                // content hash is the fact that tells them apart, and it is
                // short enough to always fit.
                const conflicted = genome.name_conflict === true
                const entryId = String(genome.genome_id || "").slice(0, 8)
                const displayName = genome.name || genome.genome_id
                const disambiguator = conflicted
                  ? ` · ${t("genome.libraryEntryId", { id: entryId })}`
                  : ""
                return (
                <div key={genome.genome_id} className="flex items-stretch gap-1">
                <button type="button" aria-pressed={selectedGenomeId === genome.genome_id}
                  aria-label={conflicted ? displayName + disambiguator : undefined}
                  disabled={busy} onClick={() => onSelect(genome.genome_id)}
                  className={cn("flex min-w-0 flex-1 items-center justify-between gap-3 rounded-md border px-3 py-2 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50",
                    selectedGenomeId === genome.genome_id ? "border-primary bg-primary/5" : "hover:bg-muted/50")}>
                  <span className="min-w-0">
                    <span className="flex items-center gap-1.5">
                      <span className="truncate font-medium" title={genome.name}>{displayName}</span>
                      {conflicted && (
                        <Badge variant="outline" className="shrink-0 text-[10px] text-warning">
                          {t("genome.libraryNameConflict", { count: genome.name_conflict_count })}
                        </Badge>
                      )}
                      {conflicted && <span className="shrink-0 font-mono text-[10px] text-muted-foreground">{entryId}</span>}
                    </span>
                    <span className="text-xs text-muted-foreground">{t(isReference(genome) ? "genome.sourceBundled" : "genome.sourceUpload")}
                      {genome.sequence_count != null && <> · {t("genome.librarySequences", { count: new Intl.NumberFormat(language).format(genome.sequence_count) })}</>}
                    </span>
                  </span>
                  {selectedGenomeId === genome.genome_id && <Badge variant="outline" className="shrink-0">{t("genome.librarySelected")}</Badge>}
                </button>
                {/* The selected genome is in use by the workspace, so its entry
                    has no delete button: refusing server-side with a 409 the
                    user cannot act on would be the worse experience. */}
                {selectedGenomeId !== genome.genome_id && (
                  <Button type="button" variant="ghost" size="icon" disabled={busy || !onDeleteGenome}
                    aria-label={t("genome.libraryDelete", { name: displayName }) + disambiguator}
                    title={t("genome.libraryDelete", { name: displayName }) + disambiguator}
                    onClick={() => { setDeleteError(null); setPendingDelete(genome) }}
                    className="shrink-0 text-muted-foreground hover:text-destructive">
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                  </Button>
                )}
              </div>)})}
            </div>
            {deleteError && <div role="alert" className="text-sm text-destructive">{deleteError}</div>}
            {pages > 1 && <div className="flex items-center justify-between gap-2">
              <Button type="button" variant="outline" size="sm" disabled={visiblePage === 0} onClick={() => setPage(visiblePage - 1)}>{t("genome.libraryPrevious")}</Button>
              <span className="text-xs text-muted-foreground">{t("genome.libraryPage", { page: visiblePage + 1, pages })}</span>
              <Button type="button" variant="outline" size="sm" disabled={visiblePage + 1 === pages} onClick={() => setPage(visiblePage + 1)}>{t("genome.libraryNext")}</Button>
            </div>}
          </>}
      </CardContent>
      <ConfirmDialog
        open={Boolean(pendingDelete)}
        title={t("genome.libraryDeleteTitle")}
        description={t("genome.libraryDeleteConfirm", { name: pendingDelete?.name || pendingDelete?.genome_id || "" })}
        onConfirm={confirmDelete}
        onCancel={() => setPendingDelete(null)}
      />
    </Card>
  )
}
