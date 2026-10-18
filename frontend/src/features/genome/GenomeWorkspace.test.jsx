// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { LanguageProvider, useT } from "@/shared/lib/i18n"
import { GenomeOverviewCard } from "./GenomeWorkspace"
import { findA11yViolations } from "@/test-utils/a11y"

const genomeInfo = {
  genome_id: "sha256-example-genome-id",
  name: "Zm-B73-REFERENCE-NAM-5.0.fa.gz",
  file_size: 1234567,
  sequence_count: 685,
  total_length: 2500000,
  gc_percent: 46.8,
  indexed: true,
  has_gff: true,
  has_bed: false,
  has_fai: true,
  fai_filename: "Zm-B73-REFERENCE-NAM-5.0.fa.gz.fai",
  annotation_filename: "Zm-B73-REFERENCE-NAM-5.0.gff3.gz",
  features_count: 1024,
  seqids: ["chr1", "chr2", "chr3", "chr4", "chr5"],
  index_backend: "samtools",
  index_tool: "samtools",
  index_tool_version: "1.20",
  index_format: "json",
  specificity_indexes: {
    bowtie: { status: "ready", version: "1.3.1" },
    blast: { status: "ready", version: "2.17.0+" },
  },
}

function OverviewCardWithTranslation() {
  const t = useT()
  return <GenomeOverviewCard genomeInfo={genomeInfo} t={t} />
}

function OverviewFixture({ language }) {
  return (
    <LanguageProvider initialLang={language}>
      <OverviewCardWithTranslation />
    </LanguageProvider>
  )
}

function UploadCopyProbe() {
  const t = useT()
  return (
    <div>
      <span>{t("genome.uploadFasta")}</span>
      <span>{t("genome.uploadHint")}</span>
      <span>{t("genome.uploadFormats")}</span>
      <span>{t("genome.supportingFiles")}</span>
      <span>{t("genome.annotationFile")}</span>
      <span>{t("genome.repeatAnnotationFile")}</span>
    </div>
  )
}

function UploadCopyFixture({ language }) {
  return (
    <LanguageProvider initialLang={language}>
      <UploadCopyProbe />
    </LanguageProvider>
  )
}

describe("GenomeOverviewCard", () => {
  afterEach(() => cleanup())

  it("shows sequence statistics, upload type, annotations, and index metadata", () => {
    render(<OverviewFixture language="zh" />)
    fireEvent.click(screen.getByText("资源与索引详情"))

    expect(screen.getByText("参考基因组信息")).toBeTruthy()
    expect(screen.getByText("685")).toBeTruthy()
    expect(screen.getByText("2,500,000 bp")).toBeTruthy()
    expect(screen.getAllByText("FASTA · gzip 压缩")).toHaveLength(2)
    expect(screen.getByText("平均序列长度")).toBeTruthy()
    expect(screen.getByText("3,650 bp")).toBeTruthy()
    expect(screen.getByText("参考资源")).toBeTruthy()
    expect(screen.getByText("分析就绪状态")).toBeTruthy()
    expect(screen.getByText("序列目录预览")).toBeTruthy()
    expect(screen.getAllByText("chr 类 ID 5 条")).toHaveLength(2)
    expect(screen.getByText("其他序列 0 条")).toBeTruthy()
    expect(screen.getAllByText(/GFF\/GTF/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/FASTA 索引/).length).toBeGreaterThan(0)
    expect(screen.getAllByText("samtools").length).toBeGreaterThan(0)
    expect(screen.getAllByText(/1.20/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/json/).length).toBeGreaterThan(0)
    expect(screen.getByText("坐标提取")).toBeTruthy()
    expect(screen.getByText("版本 1.3.1")).toBeTruthy()
    expect(screen.getByText("版本 2.17.0+")).toBeTruthy()
    expect(screen.getByText("Zm-B73-REFERENCE-NAM-5.0.gff3.gz")).toBeTruthy()
  })

  it("keeps core statistics visible while secondary resource details start collapsed", () => {
    render(<OverviewFixture language="zh" />)
    expect(screen.getByText("685")).toBeTruthy()
    expect(screen.getByText("资源与索引详情").closest("details").open).toBe(false)
    expect(screen.getByRole("heading", { name: "分析就绪状态" }).closest("details").open).toBe(false)
    fireEvent.click(screen.getByText("资源与索引详情"))
    expect(screen.getByRole("heading", { name: "分析就绪状态" }).closest("details").open).toBe(true)
  })

  it("keeps GFF and BED files associated with their own feature counts", () => {
    function MultiAnnotationOverview() {
      const t = useT()
      return (
        <GenomeOverviewCard
          t={t}
          genomeInfo={{
            ...genomeInfo,
            has_bed: true,
            has_repeat: true,
            annotation_filenames: { gff: "reference.gff3.gz", bed: "targets.bed", repeat: "maize-te.gff3" },
            annotation_feature_counts: { gff: 1024, bed: 18, repeat: 37 },
            annotation_formats: { gff: "gff3", bed: "bed", repeat: "gff3" },
            features_count: 1079,
          }}
        />
      )
    }

    render(<LanguageProvider initialLang="en"><MultiAnnotationOverview /></LanguageProvider>)

    expect(screen.getByText("reference.gff3.gz")).toBeTruthy()
    expect(screen.getByText("targets.bed")).toBeTruthy()
    expect(screen.getByText("gff3 · 1,024 features")).toBeTruthy()
    expect(screen.getByText("bed · 18 features")).toBeTruthy()
    expect(screen.getByText("maize-te.gff3")).toBeTruthy()
    expect(screen.getByText("gff3 · 37 features")).toBeTruthy()
    expect(screen.getAllByText("TE / repeat").length).toBeGreaterThan(0)
    expect(screen.queryByText("gff3 · 1,079 features")).toBeNull()
  })

  it("keeps the overview labels available in English", () => {
    render(<OverviewFixture language="en" />)

    expect(screen.getByText("Reference genome information")).toBeTruthy()
    expect(screen.getByText("Sequences")).toBeTruthy()
    expect(screen.getAllByText("FASTA · gzip")).toHaveLength(2)
    expect(screen.getByText("Reference assets")).toBeTruthy()
    expect(screen.getByText("Analysis readiness")).toBeTruthy()
    expect(screen.getByText("Sequence catalog preview")).toBeTruthy()
    expect(screen.getAllByText("5 chr-like IDs")).toHaveLength(2)
    expect(screen.getAllByText("Local upload")).toHaveLength(3)
  })

  it("explains that CDS and template files use the local data import path", () => {
    render(<UploadCopyFixture language="zh" />)

    expect(screen.getByText("上传参考基因组与模板")).toBeTruthy()
    expect(screen.getByText(/CDS\/GFF\/GTF\/BED 注释和引物\/探针模板/)).toBeTruthy()
    expect(screen.getByText(/CDS\/注释和引物\/探针模板请通过本地数据目录导入/)).toBeTruthy()
    expect(screen.getByText("配套注释与索引（可同时选择）")).toBeTruthy()
    expect(screen.getByText("基因注释 / CDS（GFF/GTF/BED）")).toBeTruthy()
    expect(screen.getByText("当前 TE / 重复序列叠加层（可选；上传会替换）")).toBeTruthy()
  })

  it("keeps the broader upload guidance available in English", () => {
    render(<UploadCopyFixture language="en" />)

    expect(screen.getByText("Reference genomes & templates")).toBeTruthy()
    expect(screen.getByText("Current TE / repeat overlay (optional; upload replaces it)")).toBeTruthy()
    expect(screen.getByText(/import CDS\/GFF\/GTF\/BED annotations and primer\/probe templates/)).toBeTruthy()
    expect(screen.getByText(/import CDS\/annotations and primer\/probe templates from the local data directory/)).toBeTruthy()
  })

  it("has no axe violations in the genome overview", async () => {
    const { container } = render(<OverviewFixture language="en" />)
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
