import { useState } from "react"
import { useForm } from "react-hook-form"
import { Check, Plus, Trash2, Bookmark, Layers, Save } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { useT, useI18n } from "@/shared/lib/i18n"
import FormField from "@/shared/components/forms/FormField"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import ConfirmDialog from "@/shared/components/feedback/ConfirmDialog"
import { usePresets, useCreatePreset, useDeletePreset } from "@/shared/api/hooks"
import { cn } from "@/lib/utils"

/**
 * Preset card.
 */
function PresetCard({ preset, selected, onSelect, onDelete, canDelete, language, t }) {
  const name = language === "zh" ? preset.name : (preset.name_en || preset.name)
  const desc = language === "zh" ? preset.description : (preset.description_en || preset.description)
  return (
    <div
      className={cn(
        "rounded-lg border p-3 transition-colors cursor-pointer",
        selected ? "border-primary bg-primary/5 ring-1 ring-primary/20" : "hover:bg-muted/30",
      )}
      onClick={() => onSelect?.(preset)}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-medium text-sm truncate">{name}</span>
            {preset.builtin ? (
              <Badge variant="secondary" className="text-[10px]">
                <Layers className="h-2.5 w-2.5 mr-1" />
                {language === "zh" ? "内置" : "Built-in"}
              </Badge>
            ) : (
              <Badge variant="outline" className="text-[10px]">
                {language === "zh" ? "自定义" : "Custom"}
              </Badge>
            )}
            {selected && (
              <Badge variant="success" className="text-[10px]">
                <Check className="h-2.5 w-2.5 mr-1" />
                {t("presets.applied")}
              </Badge>
            )}
          </div>
          {desc && <p className="mt-1 text-xs text-muted-foreground line-clamp-2">{desc}</p>}
          {preset.template_type && (
            <p className="mt-1 text-[11px] text-muted-foreground/70">
              {t("presets.templateType")}: {preset.template_type}
            </p>
          )}
        </div>
        {canDelete && !preset.builtin && (
          <Button
            variant="ghost"
            size="sm"
            className="h-7 w-7 p-0 text-destructive hover:text-destructive shrink-0"
            onClick={(e) => {
              e.stopPropagation()
              onDelete?.(preset)
            }}
            title={t("delete")}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        )}
      </div>
      {/* Summary of key params */}
      {preset.global_args && (
        <div className="mt-2 flex flex-wrap gap-1 text-[10px] font-mono text-muted-foreground">
          {preset.global_args.PRIMER_PRODUCT_SIZE_RANGE && (
            <span className="rounded bg-muted px-1.5 py-0.5">
              {Array.isArray(preset.global_args.PRIMER_PRODUCT_SIZE_RANGE[0])
                ? `${preset.global_args.PRIMER_PRODUCT_SIZE_RANGE[0][0]}-${preset.global_args.PRIMER_PRODUCT_SIZE_RANGE[0][1]}bp`
                : `${preset.global_args.PRIMER_PRODUCT_SIZE_RANGE[0]}-${preset.global_args.PRIMER_PRODUCT_SIZE_RANGE[1]}bp`}
            </span>
          )}
          {preset.global_args.PRIMER_OPT_TM != null && (
            <span className="rounded bg-muted px-1.5 py-0.5">Tm {preset.global_args.PRIMER_OPT_TM}°C</span>
          )}
          {preset.global_args.PRIMER_OPT_SIZE != null && (
            <span className="rounded bg-muted px-1.5 py-0.5">{preset.global_args.PRIMER_OPT_SIZE}nt</span>
          )}
        </div>
      )}
    </div>
  )
}

export default function PresetsPage() {
  const t = useT()
  const { language } = useI18n()
  const { data: presetsData, isLoading } = usePresets()
  const createMutation = useCreatePreset()
  const deleteMutation = useDeletePreset()

  const [selectedId, setSelectedId] = useState(presetsData?.default_preset || "qpcr")
  const [showCreate, setShowCreate] = useState(false)
  const [status, setStatus] = useState(null)
  const [confirmPreset, setConfirmPreset] = useState(null)

  const { register, handleSubmit, reset, formState: { errors } } = useForm({
    defaultValues: {
      name: "",
      name_en: "",
      description: "",
      description_en: "",
    },
  })

  const presets = presetsData?.presets || []
  const builtinPresets = presets.filter((p) => p.builtin)
  const customPresets = presets.filter((p) => !p.builtin)

  async function handleCreate(data) {
    if (!data.name && !data.name_en) {
      setStatus({ type: "error", message: language === "zh" ? "请至少填写一个名称。" : "Please provide at least one name." })
      return
    }
    try {
      await createMutation.mutateAsync({
        id: (data.name_en || data.name).toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || `custom_${Date.now()}`,
        name: data.name || data.name_en,
        name_en: data.name_en || data.name,
        description: data.description || "",
        description_en: data.description_en || "",
        global_args: {},
        builtin: false,
      })
      setShowCreate(false)
      reset()
      setStatus({ type: "success", message: language === "zh" ? "模板已创建。" : "Preset created." })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  function handleDelete(preset) {
    if (preset) setConfirmPreset(preset)
  }

  async function confirmDelete() {
    const preset = confirmPreset
    if (!preset) return
    setConfirmPreset(null)
    try {
      await deleteMutation.mutateAsync(preset.id)
      if (selectedId === preset.id) setSelectedId(presetsData?.default_preset || "qpcr")
      setStatus({ type: "success", message: language === "zh" ? "模板已删除。" : "Preset deleted." })
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) })
    }
  }

  function handleSelect(preset) {
    setSelectedId(preset.id)
    // Store in localStorage so the design page can read it
    try {
      window.localStorage.setItem("primer3-selected-preset", preset.id)
    } catch { /* ignore */ }
    setStatus({ type: "success", message: language === "zh" ? `已选择模板：${language === "zh" ? preset.name : (preset.name_en || preset.name)}` : `Selected preset: ${preset.name_en || preset.name}` })
  }

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-4">
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle className="flex items-center gap-2 text-lg">
              <Bookmark className="h-5 w-5 text-primary" />
              {t("presets.title")}
            </CardTitle>
            {!isLoading && (
              <CardDescription>{t("presets.count", { count: presets.length })}</CardDescription>
            )}
          </div>
          <Button onClick={() => setShowCreate((v) => !v)}>
            <Plus className="h-4 w-4" />
            {t("presets.createNew")}
          </Button>
        </CardHeader>
        <CardContent className="space-y-5">
          {status && (
            <StatusMessage type={status.type} onDismiss={() => setStatus(null)}>
              {status.message}
            </StatusMessage>
          )}

          {showCreate && (
            <Card className="border-dashed">
              <CardHeader>
                <CardTitle className="text-base flex items-center gap-2">
                  <Save className="h-4 w-4" />
                  {t("presets.createNew")}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleSubmit(handleCreate)} className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <FormField label={t("presets.nameZh")} error={errors.name?.message}>
                      <Input {...register("name")} placeholder="qPCR 定量检测" />
                    </FormField>
                    <FormField label={t("presets.nameEn")} error={errors.name_en?.message}>
                      <Input {...register("name_en")} placeholder="qPCR quantification" />
                    </FormField>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <FormField label={t("presets.descZh")}>
                      <Input {...register("description")} />
                    </FormField>
                    <FormField label={t("presets.descEn")}>
                      <Input {...register("description_en")} />
                    </FormField>
                  </div>
                  <div className="flex gap-2">
                    <Button type="submit" disabled={createMutation.isPending}>
                      {t("presets.create")}
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => { setShowCreate(false); reset() }}>
                      {t("cancel")}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          {isLoading ? (
            <div className="py-8 text-center text-sm text-muted-foreground">{t("loading")}</div>
          ) : (
            <>
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {t("presets.builtin")} ({builtinPresets.length})
                </h3>
                <div className="grid gap-3 sm:grid-cols-2">
                  {builtinPresets.map((p) => (
                    <PresetCard
                      key={p.id}
                      preset={p}
                      selected={selectedId === p.id}
                      onSelect={handleSelect}
                      language={language}
                      t={t}
                    />
                  ))}
                </div>
              </div>

              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {t("presets.custom")} ({customPresets.length})
                </h3>
                {customPresets.length === 0 ? (
                  <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
                    {t("presets.noCustom")}
                  </p>
                ) : (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {customPresets.map((p) => (
                      <PresetCard
                        key={p.id}
                        preset={p}
                        selected={selectedId === p.id}
                        onSelect={handleSelect}
                        onDelete={handleDelete}
                        canDelete
                        language={language}
                        t={t}
                      />
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </CardContent>
      </Card>
      <ConfirmDialog
        open={Boolean(confirmPreset)}
        title={t("delete")}
        description={t("presets.confirmDelete")}
        onCancel={() => setConfirmPreset(null)}
        onConfirm={confirmDelete}
      />
    </div>
  )
}
