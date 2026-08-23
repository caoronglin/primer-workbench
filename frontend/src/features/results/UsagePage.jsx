import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useI18n } from "@/shared/lib/i18n"

export default function UsagePage() {
  const { t, language } = useI18n()
  const steps = language === "zh"
    ? [
        { title: "1. 准备序列", body: "在“序列准备”页面粘贴 FASTA 或纯 DNA 序列，或上传序列文件。点击分析查看 GC 含量、长度等指标。" },
        { title: "2. 设计引物", body: "切换到“引物设计”，选择预设模板（qPCR、克隆、测序等），填写目标区域、产物长度、引物长度/Tm/GC 范围，然后点击设计。" },
        { title: "3. 复核质量", body: "在“质量复核”页查看候选引物对的 Tm、GC、二聚体、发卡等指标，排序选择最合适的一对。" },
        { title: "4. 热力学 / 特异性", body: "如需深入检查，可在“热力学检查”页单条 Tm、发卡、二聚体验证；在“特异性检查”页对接参考基因组扫描脱靶。" },
        { title: "5. 批量 / 预设", body: "使用“批量设计”处理 CSV 多序列；在“参数模板”保存常用参数组合以便复用。" },
      ]
    : [
        { title: "1. Prepare sequence", body: "On the Sequence Prep page, paste FASTA or plain DNA, or upload a sequence file. Click Analyze to view GC%, length and other metrics." },
        { title: "2. Design primers", body: "Switch to Primer Design, pick a preset (qPCR, cloning, sequencing, etc.), fill in the target region, product size, primer length/Tm/GC ranges, then click Design." },
        { title: "3. Review quality", body: "On Quality Review, inspect Tm, GC, dimers, hairpins for each candidate pair and pick the best one." },
        { title: "4. Thermo / specificity", body: "For deep checks, use Thermo Check for single-oligo Tm/hairpin/dimers; use Specificity to scan against a reference genome for off-target hits." },
        { title: "5. Batch / presets", body: "Use Batch Design to process multi-sequence CSVs; Presets lets you save parameter combos for reuse." },
      ]

  return (
    <div className="mx-auto max-w-3xl space-y-4 p-6">
      <Card>
        <CardHeader>
          <CardTitle>{t("nav.usage")}</CardTitle>
        </CardHeader>
        <CardContent>
          <ol className="space-y-4">
            {steps.map((s, i) => (
              <li key={i}>
                <div className="font-semibold">{s.title}</div>
                <div className="mt-1 text-sm text-muted-foreground">{s.body}</div>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </div>
  )
}
