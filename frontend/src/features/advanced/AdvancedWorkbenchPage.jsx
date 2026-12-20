import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Select } from "@/components/ui/select"
import StatusMessage from "@/shared/components/feedback/StatusMessage"
import { useMVU } from "@/mvu/runtime"
import { initAdvancedModel, runAdvancedEffect, updateAdvancedModel } from "./mvuModel"
import { Dna, Grid3x3, Layers, Loader2, Play, Upload } from "lucide-react"

export default function AdvancedWorkbenchPage({ initialTab = "assembly" }) {
  const [model, dispatch] = useMVU(() => initAdvancedModel(initialTab), updateAdvancedModel, runAdvancedEffect)
  const set = (field, value) => dispatch({ type: "SET_FIELD", field, value })

  return (
    <div className="page-shell flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant={model.tab === "assembly" ? "default" : "outline"} onClick={() => set("tab", "assembly")}>
          <Layers className="mr-1.5 h-3.5 w-3.5" /> Gibson / Golden Gate 组装
        </Button>
        <Button size="sm" variant={model.tab === "multiplex" ? "default" : "outline"} onClick={() => set("tab", "multiplex")}>
          <Grid3x3 className="mr-1.5 h-3.5 w-3.5" /> 多重 PCR 二聚体矩阵
        </Button>
        <Button size="sm" variant={model.tab === "sanger" ? "default" : "outline"} onClick={() => set("tab", "sanger")}>
          <Upload className="mr-1.5 h-3.5 w-3.5" /> Sanger (.ab1) 克隆验证
        </Button>
        <Button size="sm" variant={model.tab === "assays" ? "default" : "outline"} onClick={() => set("tab", "assays")}>
          <Dna className="mr-1.5 h-3.5 w-3.5" /> 外显子跨接 / SNP KASP
        </Button>
        <Badge variant="outline" className="ml-auto font-mono text-[11px]">MVU Architecture · Isolated Effects</Badge>
      </div>

      {model.error && <StatusMessage type="error" title={model.error} />}

      {model.tab === "assembly" && (
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
              <span>Gibson / Golden Gate 多片段组装引物与接头模拟</span>
              <div className="flex gap-2">
                <Select value={model.assemblyMode} onChange={(e) => set("assemblyMode", e.target.value)} className="w-40">
                  <option value="gibson">Gibson (50°C 重叠臂)</option>
                  <option value="golden-gate">Golden Gate (Type-IIS)</option>
                </Select>
                {model.assemblyMode === "golden-gate" && (
                  <Select value={model.assemblyEnzyme} onChange={(e) => set("assemblyEnzyme", e.target.value)} className="w-28">
                    <option value="BsaI">BsaI</option>
                    <option value="BsmBI">BsmBI</option>
                    <option value="BbsI">BbsI</option>
                    <option value="SapI">SapI</option>
                  </Select>
                )}
                <Button size="sm" disabled={model.loading} onClick={() => dispatch({ type: "RUN_ASSEMBLY" })}>
                  {model.loading ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
                  生成组装引物
                </Button>
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Textarea rows={6} value={model.fragmentsText} onChange={(e) => set("fragmentsText", e.target.value)} className="font-mono text-xs" />
            {model.assemblyResult && (
              <div className="space-y-2 rounded-md border border-border bg-background p-3 text-xs">
                <div className="flex flex-wrap gap-2">
                  <Badge variant="success">组装全长 {model.assemblyResult.assembled_length} bp</Badge>
                  {model.assemblyResult.fidelity_score != null && (
                    <Badge variant="outline">4-nt 正交保真度 {(model.assemblyResult.fidelity_score * 100).toFixed(1)}%</Badge>
                  )}
                  {model.assemblyResult.overhangs?.map((oh) => (
                    <Badge key={oh} variant="secondary" className="font-mono">{oh}</Badge>
                  ))}
                </div>
                {model.assemblyResult.primers?.map((p, idx) => (
                  <div key={idx} className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-1.5 font-mono">
                    <span>{p.fragment} ({p.direction === "forward" ? "FWD" : "REV"})</span>
                    <span className="break-all text-muted-foreground">
                      <strong className="text-primary">{p.tail}</strong>{p.core}
                    </span>
                    <Badge variant="outline">Core Tm {p.core_tm?.toFixed(1)}°C</Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {model.tab === "multiplex" && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between text-base">
              <span>多重 PCR 交叉二聚体热力学矩阵（Primer3 C ntthal）</span>
              <Button size="sm" disabled={model.loading} onClick={() => dispatch({ type: "RUN_MULTIPLEX" })}>
                {model.loading ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
                计算 N×N 二聚体矩阵
              </Button>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Textarea rows={5} value={model.multiplexPrimersText} onChange={(e) => set("multiplexPrimersText", e.target.value)} className="font-mono text-xs" />
            {model.multiplexResult && (
              <div className="space-y-2 rounded-md border border-border bg-background p-3 text-xs">
                <div className="flex flex-wrap gap-2">
                  <Badge variant={model.multiplexResult.compatible ? "success" : "destructive"}>
                    {model.multiplexResult.compatible ? "单管兼容 PASS" : `发现 ${model.multiplexResult.incompatible_count} 处二聚体冲突`}
                  </Badge>
                  <Badge variant="outline">最差 ΔG: {model.multiplexResult.worst_dg?.toFixed(2)} kcal/mol ({model.multiplexResult.worst_pair})</Badge>
                </div>
                <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
                  {model.multiplexResult.cells?.map((c, idx) => (
                    <div key={idx} className="flex items-center justify-between rounded border border-border px-2 py-1 font-mono">
                      <span>{c.primer_a} × {c.primer_b}</span>
                      <Badge variant={c.compatible ? "outline" : "destructive"}>{c.dg?.toFixed(2)} kcal</Badge>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {model.tab === "sanger" && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between text-base">
              <span>Sanger 测序峰图（.ab1 / FASTQ / FASTA）比对与克隆验证</span>
              <Button size="sm" disabled={model.loading} onClick={() => dispatch({ type: "RUN_SANGER" })}>
                {model.loading ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
                比对并检测突变
              </Button>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Input type="file" accept=".ab1,.abi,.fastq,.fq,.fa,.fasta,.txt" onChange={(e) => set("sangerFile", e.target.files?.[0] || null)} className="max-w-xs" />
              <span className="text-muted-foreground">支持原生二进制 ABIF (.ab1) 峰图解析或直接粘贴参考/测序读段</span>
            </div>
            <Textarea rows={3} placeholder="参考质粒 / 扩增子序列" value={model.sangerRef} onChange={(e) => set("sangerRef", e.target.value)} className="font-mono text-xs" />
            {!model.sangerFile && (
              <Textarea rows={3} placeholder="或粘贴测序读段 (FASTA/FASTQ)" value={model.sangerReadText} onChange={(e) => set("sangerReadText", e.target.value)} className="font-mono text-xs" />
            )}
            {model.sangerResult && (
              <div className="space-y-2 rounded-md border border-border bg-background p-3 text-xs">
                <div className="flex flex-wrap gap-2">
                  <Badge variant={model.sangerResult.clone_verified ? "success" : "warning"}>
                    {model.sangerResult.clone_verified ? "克隆 100% 匹配" : `检出 ${model.sangerResult.mismatches} SNP / ${model.sangerResult.indels} Indel`}
                  </Badge>
                  <Badge variant="outline">相似度 {model.sangerResult.identity_percent}%</Badge>
                  <Badge variant="outline">平均 Q{model.sangerResult.mean_quality}</Badge>
                  <Badge variant="outline">方向 {model.sangerResult.strand}</Badge>
                </div>
                {model.sangerResult.variants?.map((v, idx) => (
                  <div key={idx} className="font-mono text-warning">
                    {v.type} @ Ref {v.ref_pos}: {v.ref_base} → {v.read_base} {v.quality ? `(Q${v.quality})` : ""}
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {model.tab === "assays" && (
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
              <span>外显子跨接 RT-qPCR 与 SNP 等位基因特异性（ARMS / KASP）</span>
              <div className="flex gap-2">
                <Select value={model.assayMode} onChange={(e) => set("assayMode", e.target.value)} className="w-44">
                  <option value="exon-junction">外显子跨接 RT-qPCR</option>
                  <option value="snp-arms">SNP ARMS / KASP 分型</option>
                </Select>
                <Button size="sm" disabled={model.loading} onClick={() => dispatch({ type: "RUN_ASSAY" })}>
                  {model.loading ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
                  运行设计
                </Button>
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {model.assayMode === "exon-junction" ? (
              <Textarea rows={5} value={model.exonText} onChange={(e) => set("exonText", e.target.value)} className="font-mono text-xs" />
            ) : (
              <div className="space-y-2">
                <Textarea rows={3} value={model.snpSeq} onChange={(e) => set("snpSeq", e.target.value)} className="font-mono text-xs" />
                <div className="grid grid-cols-4 gap-2">
                  <Input type="number" value={model.snpPos} onChange={(e) => set("snpPos", e.target.value)} placeholder="SNP 0-based 位置" />
                  <Input value={model.refAllele} onChange={(e) => set("refAllele", e.target.value)} placeholder="Ref (如 A)" />
                  <Input value={model.altAllele} onChange={(e) => set("altAllele", e.target.value)} placeholder="Alt (如 G)" />
                  <Select value={model.kaspMode} onChange={(e) => set("kaspMode", e.target.value)}>
                    <option value="kasp">KASP (FAM/HEX)</option>
                    <option value="arms">ARMS-PCR</option>
                  </Select>
                </div>
              </div>
            )}
            {model.assayResult && (
              <pre className="max-h-60 overflow-auto rounded-md border border-border bg-[var(--code-bg)] p-3 font-mono text-xs text-[var(--code-fg)]">
                {JSON.stringify(model.assayResult, null, 2)}
              </pre>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
