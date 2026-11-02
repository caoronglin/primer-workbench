import { useState } from "react"
import { Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useT, useI18n } from "@/shared/lib/i18n"
import ProgressBar from "@/shared/components/feedback/ProgressBar"
import { formatBytes } from "@/shared/lib/upload-utils"

export default function BundledReferenceResources({ resources, mutation, jobId, job, disabled, onInstall }) {
  const t = useT()
  const { language } = useI18n()
  const [open, setOpen] = useState(false)
  if (!resources.length) return null
  const expanded = open || Boolean(jobId)
  return <div className="rounded-lg border">
    <details open={expanded} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="min-h-11 cursor-pointer px-3 py-2 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">{t("genome.bundledResources")}</summary>
      {expanded && <div className="space-y-2 border-t p-3">{resources.map((resource) =>
        <div key={resource.id} className="flex min-w-0 flex-wrap items-start justify-between gap-2 rounded border p-3">
          <div className="min-w-0 flex-1">
            <p className="break-words text-sm font-medium">{language === "zh" ? resource.name_zh : resource.name}</p>
            <p className="mt-1 text-sm text-muted-foreground">{language === "zh" ? resource.description_zh : resource.description}</p>
            <p className="mt-1 font-mono text-xs text-muted-foreground">FASTA {formatBytes(resource.fasta_size)} · GFF3 {resource.has_annotation ? "included" : "—"}</p>
          </div>
          <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={() => onInstall(resource.id)}>
            {mutation.isPending && mutation.variables === resource.id ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : t("genome.installResource")}
          </Button>
        </div>,
      )}</div>}
    </details>
    {jobId && <div className="space-y-1 border-t p-3 text-sm" role="status">
      <p>{t("genome.installingResource")}</p><ProgressBar value={job?.progress?.percent ?? null} />
    </div>}
  </div>
}
