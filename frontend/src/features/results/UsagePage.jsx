import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { useI18n } from "@/shared/lib/i18n"

const COPY = {
  zh: {
    title: "使用说明与设计指南",
    intro: "D509引物设计平台是本机优先的引物设计工作台。下面按实际实验流程说明输入、约束、候选筛选、特异性与历史任务的关系。",
    steps: [
      ["1. 准备序列", "在引物设计页直接粘贴 FASTA/纯 DNA 或上传文件。基因组参考支持 .fasta/.fa/.fna 以及 gzip（.gz）与 BGZF（.bgz/.bgzf）压缩 FASTA；FASTA 标题行会被识别，设计前会显示长度、GC%、N 碱基和非法字符提示。"],
      ["2. 选择参考来源", "基因组工作区可以上传自己的 FASTA；也可以选择“预制参考资源”。本地数据目录还能读取配置目录中的基因组、CDS/注释和引物模板。预制资源会由 Host 复制到本地内容寻址存储、建立索引，并同时挂载随附的 GFF3 注释。演示资源是合成小序列，不代表完整物种基因组。"],
      ["3. 选择设计任务", "任务模式决定 Primer3 工作流（PCR 引物对、引物+探针、单侧引物、仅探针或检查已有引物）；引物类型决定需要返回 left/right/internal oligo 的组合。"],
      ["4. 设置区间与物理指标", "输入目标、包含、排除区间，格式为 start,length；同时设置引物长度、Tm、GC%和产物长度范围。界面区间使用 0-based 半开区间，例如 100,50 表示 [100,150)。"],
      ["5. 控制候选输出", "返回引物对数控制候选数量；保留淘汰原因可帮助解释 Primer3 的约束筛选；自动优化只在未找到候选时逐步放宽 Tm/GC/长度与产物范围，并在结果中记录变化。"],
      ["6. 复核与特异性", "结果会展示每条 oligo 的长度、Tm、GC%、Penalty、发卡/二聚体和 3' 端稳定性。可选的局部特异性筛查会在原模板上扫描正反向结合位点，并按允许的序列差异数报告非特异性风险；基因组级扫描在基因组工作区的特异性流程中以后台任务运行。"],
      ["7. 保存与导出", "同步引物设计和后台批任务都会写入任务历史。历史保存在 PRIMER_DATA_DIR/jobs；服务重启时未完成任务会标记为“已中断”，不会伪装成成功。结果可导出 CSV/TSV/JSON。"],
    ],
    sections: [
      { title: "区间语义与常见错误", items: [
        "Primer3 使用 0-based start + length；不要把 GFF 的 1-based closed 坐标直接粘贴进设计表单。",
        "target 是必须覆盖/围绕的目标；included 是允许搜索的窗口；excluded 是禁止使用的区间。",
        "目标靠近模板边缘时，边界保护可能没有足够的左右侧窗口；此时应扩大模板或关闭边界保护。",
        "包含区域 included 允许 Primer3 搜索；目标区域 target 必须被覆盖或围绕；排除区域 excluded 禁止放置引物。多个包含/排除区间使用分号分隔，例如 0,500;800,120。",
        "start 从 0 开始，length 是区间长度；100,50 表示 [100,150)，包含 100 到 149，不包含 150。",
        "任务模式决定 PCR 引物对、探针、单侧引物或已有引物检查；primer type 决定返回 left/right/internal oligo 的组合。",
      ]},
      { title: "引物自身质量怎么看", items: [
        "Tm 与 GC 需要在同一实验体系中比较；默认范围适用于常见 PCR/qPCR，但不是实验条件的替代品。",
        "Penalty 越低通常越优；发卡、同源二聚体、异源二聚体和 3' 端稳定性应结合实验用途共同判断。",
        "Primer3 输出的是候选设计，不是合成、扩增或测序成功的保证；请结合样本、聚合酶和退火温度验证。",
        "引物长度使用 min-opt-max（如 18-20-27）；Tm、GC 使用同样的范围语义。产物长度使用 min-max（如 80-400），当前最大输入上限为 1,000,000 bp。",
        "Num return 控制返回候选数量；Auto-optimize 只在无候选时逐步放宽约束，结果中应结合实验条件复核。",
      ]},
      { title: "预制参考模板", items: [
        "预制清单返回 FASTA/GFF3 的版本、大小和 SHA-256；安装后资源成为本地 genome_id，可用于注释特征浏览、启动子设计和基因组特异性筛查。",
        "大型用户文件始终通过流式上传和 FASTA 索引处理；不要把整条染色体粘贴到浏览器表单。",
        "GFF/GTF/BED 的注释坐标保持原格式解析；进入引物设计时请明确转换到 0-based 半开区间。",
      ]},
      { title: "特异性筛查的边界", items: [
        "局部筛查只针对当前模板，适合发现模板内重复结合位点；它不能替代全基因组脱靶分析。",
        "基因组特异性筛查依赖已索引的 FASTA；任务会显示进度、站点上限、唯一性判定与非特异性差异阈值。",
        "重复序列、同源基因、结构变异和物种版本差异需要使用与你的实验样本匹配的参考资源复核。",
      ]},
      { title: "任务历史与数据位置", items: [
        "设计接口仍然立即返回结果，但会额外生成一个 completed/failed 的 primer_design 历史记录和 job_id。",
        "长任务由 Host 执行，关闭浏览器不会停止任务；重新打开页面后可从任务历史查看状态和结果。",
        "运行记录可能包含序列和参数。若数据敏感，请保护本机数据目录并保持服务只绑定 127.0.0.1。",
      ]},
      { title: "结果与证据如何判读", items: [
        "validation_status 为 pass/fail 时表示已有相应的筛查证据；not_screened 表示尚未取得所需筛查证据，绝不等同于通过。",
        "候选排序分数、特异性分数和风险分数均是用于筛选的启发式证据，不是湿实验扩增成功率或临床结论。",
        "ΔG 结合风险会标记 calibrated: false；它能帮助解释 3′ 端延伸风险，但必须由实验条件验证。",
        "结果中的淘汰原因、截断标记和引物结合位点应与候选序列一起查看，避免只依据单一总分选择引物。",
      ]},
      { title: "化学条件与大基因组任务", items: [
        "默认反应条件包含 50 mM 单价盐、1.5 mM 二价盐、50 nM DNA 和 0.25 mM dNTP。需要复现旧版 0.6 mM dNTP 行为时，可在服务启动前设置 PRIMER_LEGACY_DNTP=1。",
        "质量复核将按结构类型给出严重度；引物对 Tm 差超过 10°C 为高风险，引物–产物 Tm 差超过 29°C 会提示重新设计。",
        "大型基因组的第一次 Bowtie/BLAST 使用会先建立索引，耗时和内存通常明显高于后续搜索。不要在构建未完成时重复提交相同参考；请在任务历史等待其完成。",
      ]},
    ],
    note: "提示：Primer3 参数很多，建议先用基础表单完成一次基线设计，再逐项调整高级参数。",
  },
  en: {
    title: "User guide and design notes",
    intro: "D509 Primer Design Platform is a local-first primer design workbench. The guide below connects input preparation, constraints, candidate review, specificity, and job history.",
    steps: [
      ["1. Prepare a sequence", "Paste FASTA/plain DNA or upload a file directly on Primer Design. Genome references accept .fasta/.fa/.fna and gzip (.gz) or BGZF (.bgz/.bgzf) compressed FASTA. FASTA headers are recognized; the design page shows length, GC%, N bases, and invalid-character feedback without changing the original text."],
      ["2. Choose a reference", "Genome Workspace accepts your own FASTA or a Bundled reference resource. Local data can also scan configured genome, CDS/annotation, and primer-template files. Bundled resources are copied by the Host into content-addressed local storage, indexed, and installed with their accompanying GFF3 annotation. The demo resource is synthetic and is not a complete species genome."],
      ["3. Choose a task", "Task mode selects the Primer3 workflow (PCR pair, primers+probe, one-sided primer, probe-only, or checking existing primers); primer type selects the left/right/internal-oligo combination to return."],
      ["4. Set intervals and physical metrics", "Enter target, included, and excluded intervals as start,length; then set primer length, Tm, GC%, and product-size ranges. Form coordinates are 0-based half-open: 100,50 means [100,150)."],
      ["5. Control candidates", "Number of returned pairs controls candidate output. Rejection explanations help interpret Primer3 filtering. Auto-optimize only relaxes Tm/GC/length and product ranges after an unsuccessful attempt, and records its changes."],
      ["6. Review and screen specificity", "Results show oligo length, Tm, GC%, penalty, hairpin/dimer, and 3' stability metrics. Optional local specificity scans both orientations on the current template and reports risks under the selected sequence-difference tolerance; genome-wide checks run as background jobs from Genome Workspace."],
      ["7. Keep and export", "Synchronous designs and background jobs are both written to Job History. Records live under PRIMER_DATA_DIR/jobs; unfinished jobs become interrupted after a restart rather than being reported as successful. Export CSV/TSV/JSON."],
    ],
    sections: [
      { title: "Intervals and common mistakes", items: [
        "Primer3 uses 0-based start + length; do not paste GFF 1-based closed coordinates directly into the design form.",
        "Target is the region to cover/anchor around; included is the search window; excluded is forbidden sequence.",
        "Boundary protection can fail when a target is too close to a template edge; extend the template or disable protection.",
        "Included is the allowed search window; target must be covered or anchored around; excluded forbids primer placement. Separate multiple included/excluded intervals with semicolons, such as 0,500;800,120.",
        "Start is zero-based and length is the interval width; 100,50 means [100,150), including 100 through 149 but not 150.",
        "Task mode chooses PCR pairs, probes, one-sided primers, or existing-primer checks; primer type selects the returned left/right/internal oligo combination.",
      ]},
      { title: "Reading primer quality", items: [
        "Compare Tm and GC% within the same chemistry; defaults fit common PCR/qPCR use but do not replace protocol optimization.",
        "Lower penalty is usually preferable. Interpret hairpins, homo/heterodimers, and 3' stability together with the assay goal.",
        "Primer3 returns candidates, not a guarantee of synthesis, amplification, or sequencing success; validate with your sample and polymerase conditions.",
        "Primer size uses min-opt-max (for example 18-20-27); Tm and GC use the same range semantics. Product size uses min-max (for example 80-400), with a current input maximum of 1,000,000 bp.",
        "Number of returned pairs controls candidate count. Auto-optimize only relaxes constraints after no candidates are found and records the changes.",
      ]},
      { title: "Bundled genomes and annotations", items: [
        "The resource manifest reports FASTA/GFF3 version, size, and SHA-256. After installation, the resource becomes a local genome_id for annotation browsing, promoter design, and genome specificity.",
        "Large user files use streaming upload and FASTA indexing; do not paste a whole chromosome into a browser form.",
        "GFF/GTF/BED coordinates are parsed in their native convention; make the conversion to 0-based half-open explicit before primer design.",
      ]},
      { title: "Specificity boundaries", items: [
        "Local screening only checks the current template and is useful for repeated binding sites; it does not replace genome-wide off-target analysis.",
        "Genome specificity screening requires an indexed FASTA and reports progress, site limits, uniqueness, and non-specific difference thresholds.",
        "Repeats, paralogs, structural variation, and reference-version differences require a reference matching the experimental sample.",
      ]},
      { title: "History and data location", items: [
        "The design endpoint still returns immediately, while also creating a completed/failed primer_design history record and job_id.",
        "Long jobs run in the Host; closing the browser does not stop them. Reopen the page and use Job History to inspect status and results.",
        "Records may contain sequences and parameters. Protect the local data directory and keep the service bound to 127.0.0.1 for sensitive data.",
        "Set PRIMER_LOCAL_DATA_ROOT before starting the local service to expose a host directory. The browser can only scan that root and its subdirectories; symlinks and paths outside it are ignored or rejected.",
      ]},
      { title: "Reading results and evidence", items: [
        "A validation_status of pass/fail has corresponding screening evidence. not_screened means that required screening evidence is absent; it never means passed.",
        "Candidate ranking, specificity, and risk scores are screening heuristics, not wet-lab amplification probabilities or clinical conclusions.",
        "Delta-G binding evidence is marked calibrated: false. It helps explain 3-prime extension risk but must be checked under the actual assay conditions.",
        "Read rejection reasons, truncation flags, and binding sites alongside candidate sequence rather than selecting a primer from one aggregate score alone.",
      ]},
      { title: "Chemistry and large-genome tasks", items: [
        "Default conditions use 50 mM monovalent salt, 1.5 mM divalent salt, 50 nM DNA, and 0.25 mM dNTP. Set PRIMER_LEGACY_DNTP=1 before startup only when reproducing the former 0.6 mM dNTP behavior.",
        "Quality review reports structure-specific severity. A primer-pair Tm difference above 10°C is high risk, and a primer-product Tm difference above 29°C recommends redesign.",
        "The first Bowtie/BLAST use of a large genome builds indexes, which can take much longer and use more memory than later searches. Avoid resubmitting the same reference while indexing; wait for the task in Job History to finish.",
      ]},
    ],
    note: "Tip: start with the basic form for a baseline design, then adjust advanced Primer3 parameters one family at a time.",
  },
}

export default function UsagePage() {
  const { language } = useI18n()
  const copy = COPY[language] || COPY.en
  return (
    <div className="mx-auto max-w-4xl space-y-4 p-6">
      <Card>
        <CardHeader>
          <CardTitle>{copy.title}</CardTitle>
          <p className="text-sm leading-relaxed text-muted-foreground">{copy.intro}</p>
        </CardHeader>
        <CardContent>
          <ol className="space-y-4">
            {copy.steps.map(([title, body]) => (
              <li key={title} className="border-l-2 border-primary/30 pl-4">
                <div className="font-semibold">{title}</div>
                <div className="mt-1 text-sm leading-relaxed text-muted-foreground">{body}</div>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        {copy.sections.map((section) => (
          <Card key={section.title}>
            <CardHeader className="pb-3"><CardTitle className="text-base">{section.title}</CardTitle></CardHeader>
            <CardContent>
              <ul className="space-y-2 text-sm leading-relaxed text-muted-foreground">
                {section.items.map((item) => <li key={item} className="list-disc pl-1 ml-4">{item}</li>)}
              </ul>
            </CardContent>
          </Card>
        ))}
      </div>
      <Card className="border-amber-300/60 bg-amber-50/50 dark:bg-amber-950/20">
        <CardContent className="flex items-start gap-3 py-4 text-sm leading-relaxed">
          <Badge variant="outline" className="mt-0.5 shrink-0">{language === "zh" ? "提示" : "Note"}</Badge>
          <span>{copy.note}</span>
        </CardContent>
      </Card>
    </div>
  )
}
