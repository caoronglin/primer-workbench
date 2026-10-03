import { useMemo, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { useI18n, useT } from "@/shared/lib/i18n"
import { cn } from "@/lib/utils"

const PAGE_SIZE = 50
const isReference = (genome) => Boolean(genome.resource_id || genome.is_demo_resource)

export default function GenomeLibraryPanel({ genomes = [], selectedGenomeId, onSelect, isPending, error, onRetry, busy = false }) {
  const t = useT()
  const { language } = useI18n()
  const [search, setSearch] = useState("")
  const [source, setSource] = useState("all")
  const [page, setPage] = useState(0)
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
              {items.map((genome) => <button key={genome.genome_id} type="button" aria-pressed={selectedGenomeId === genome.genome_id}
                disabled={busy} onClick={() => onSelect(genome.genome_id)}
                className={cn("flex w-full items-center justify-between gap-3 rounded-md border px-3 py-2 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50",
                  selectedGenomeId === genome.genome_id ? "border-primary bg-primary/5" : "hover:bg-muted/50")}>
                <span className="min-w-0">
                  <span className="block truncate font-medium" title={genome.name}>{genome.name || genome.genome_id}</span>
                  <span className="text-xs text-muted-foreground">{t(isReference(genome) ? "genome.sourceBundled" : "genome.sourceUpload")}
                    {genome.sequence_count != null && <> · {t("genome.librarySequences", { count: new Intl.NumberFormat(language).format(genome.sequence_count) })}</>}
                  </span>
                </span>
                {selectedGenomeId === genome.genome_id && <Badge variant="outline" className="shrink-0">{t("genome.librarySelected")}</Badge>}
              </button>)}
            </div>
            {pages > 1 && <div className="flex items-center justify-between gap-2">
              <Button type="button" variant="outline" size="sm" disabled={visiblePage === 0} onClick={() => setPage(visiblePage - 1)}>{t("genome.libraryPrevious")}</Button>
              <span className="text-xs text-muted-foreground">{t("genome.libraryPage", { page: visiblePage + 1, pages })}</span>
              <Button type="button" variant="outline" size="sm" disabled={visiblePage + 1 === pages} onClick={() => setPage(visiblePage + 1)}>{t("genome.libraryNext")}</Button>
            </div>}
          </>}
      </CardContent>
    </Card>
  )
}
