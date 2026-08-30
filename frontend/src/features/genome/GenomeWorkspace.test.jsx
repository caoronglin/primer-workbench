// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { LanguageProvider, useT } from "@/shared/lib/i18n"
import { GenomeOverviewCard } from "./GenomeWorkspace"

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

    expect(screen.getByText("参考基因组信息")).toBeTruthy()
    expect(screen.getByText("685")).toBeTruthy()
    expect(screen.getByText("2,500,000 bp")).toBeTruthy()
    expect(screen.getByText("FASTA · gzip 压缩")).toBeTruthy()
    expect(screen.getByText("平均序列长度")).toBeTruthy()
    expect(screen.getByText("500,000 bp")).toBeTruthy()
    expect(screen.getByText("参考资源")).toBeTruthy()
    expect(screen.getByText("分析就绪状态")).toBeTruthy()
    expect(screen.getByText("序列目录预览")).toBeTruthy()
    expect(screen.getByText("chr 类 ID 5 条")).toBeTruthy()
    expect(screen.getByText("其他序列 0 条")).toBeTruthy()
    expect(screen.getByText(/GFF\/GTF/)).toBeTruthy()
    expect(screen.getByText(/FASTA 索引/)).toBeTruthy()
    expect(screen.getByText("samtools")).toBeTruthy()
    expect(screen.getByText(/1.20/)).toBeTruthy()
    expect(screen.getByText(/json/)).toBeTruthy()
    expect(screen.getByText("坐标提取")).toBeTruthy()
    expect(screen.getByText("版本 1.3.1")).toBeTruthy()
    expect(screen.getByText("版本 2.17.0+")).toBeTruthy()
    expect(screen.getByText("Zm-B73-REFERENCE-NAM-5.0.gff3.gz")).toBeTruthy()
  })

  it("keeps the overview labels available in English", () => {
    render(<OverviewFixture language="en" />)

    expect(screen.getByText("Reference genome information")).toBeTruthy()
    expect(screen.getByText("Sequences")).toBeTruthy()
    expect(screen.getByText("FASTA · gzip")).toBeTruthy()
    expect(screen.getByText("Reference assets")).toBeTruthy()
    expect(screen.getByText("Analysis readiness")).toBeTruthy()
    expect(screen.getByText("Sequence catalog preview")).toBeTruthy()
    expect(screen.getByText("5 chr-like IDs")).toBeTruthy()
    expect(screen.getByText("Local upload")).toBeTruthy()
  })

  it("explains that CDS and template files use the local data import path", () => {
    render(<UploadCopyFixture language="zh" />)

    expect(screen.getByText("上传参考基因组与模板")).toBeTruthy()
    expect(screen.getByText(/CDS\/GFF\/GTF\/BED 注释和引物\/探针模板/)).toBeTruthy()
    expect(screen.getByText(/CDS\/注释和引物\/探针模板请通过本地数据目录导入/)).toBeTruthy()
    expect(screen.getByText("配套注释与索引（可同时选择）")).toBeTruthy()
    expect(screen.getByText("注释 / CDS 文件（GFF/GTF/BED）")).toBeTruthy()
  })

  it("keeps the broader upload guidance available in English", () => {
    render(<UploadCopyFixture language="en" />)

    expect(screen.getByText("Reference genomes & templates")).toBeTruthy()
    expect(screen.getByText(/import CDS\/GFF\/GTF\/BED annotations and primer\/probe templates/)).toBeTruthy()
    expect(screen.getByText(/import CDS\/annotations and primer\/probe templates from the local data directory/)).toBeTruthy()
  })
})
