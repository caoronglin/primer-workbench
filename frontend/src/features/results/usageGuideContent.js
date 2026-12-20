/**
 * User guide copy grounded in the actual navigation and current UI/API behavior.
 * Keep feature statements aligned with the implementation; do not promise that
 * computational specificity is experimental validation.
 */
export const GUIDE_COPY = {
  "zh": {
    "eyebrow": "使用帮助",
    "title": "从序列到可复核的引物候选",
    "subtitle": "按实际操作顺序快速上手；所有“通过”仅指相应计算检查通过，不代表实验验证。左侧导航按「设计 / 评估 / 资料」分组，先做设计，再按需评估，资料随时可查。",
    "primary": "开始单序列设计",
    "secondary": "管理参考基因组",
    "startTitle": "四步完成第一次设计",
    "startLead": "不需要基因组即可先尝试 Primer3 设计；需要全基因组特异性时再安装参考。",
    "steps": [
      {
        "title": "准备模板",
        "description": "进入「引物设计（单）」，粘贴 DNA/FASTA 或载入示例。只使用第一条 FASTA 记录；检查非法字符与 N 的数量。",
        "routeId": "primer-design",
        "action": "打开设计页"
      },
      {
        "title": "设置设计条件",
        "description": "选择任务类型与返回数量，确认长度、Tm、GC 和产物范围；有目标或排除区域时使用 start,length 格式。",
        "routeId": "primer-design",
        "action": "设置参数"
      },
      {
        "title": "检查并筛选",
        "description": "先看序列、Penalty、Tm 和二聚体风险；需要基因组脱靶证据时，先在「模板库」索引参考，再开启特异性检查。",
        "routeId": "specificity",
        "action": "查看检查工具"
      },
      {
        "title": "保存与导出",
        "description": "候选可导出 CSV、TSV 或 JSON；有服务端任务 ID 时还可导出 XLSX。失败与中断任务可在「任务历史」查看。",
        "routeId": "jobs",
        "action": "查看历史"
      }
    ],
    "topicsTitle": "按功能查找帮助",
    "topicsLead": "输入功能名、格式或问题关键词，快速定位对应的页面与操作。",
    "search": "搜索 FASTA、BLAST、坐标、任务失败…",
    "empty": "没有匹配结果，试试“序列”“坐标”“特异性”或“任务”。",
    "open": "前往功能",
    "topics": [
      {
        "id": "single",
        "title": "单序列引物设计",
        "summary": "PCR/qPCR、探针与单侧引物的基础设计入口。",
        "points": [
          "支持纯 DNA、FASTA、示例序列和 Primer3 高级参数。",
          "默认不会强制执行全基因组特异性；勾选对应选项并指定已索引参考。",
          "自动优化可能放宽条件，必须检查结果中的实际参数。"
        ],
        "routeId": "primer-design",
        "action": "打开单序列设计",
        "keywords": "pcr qpcr primer3 fwd rev probe"
      },
      {
        "id": "genome",
        "title": "模板库与参考基因组",
        "summary": "上传 FASTA、挂载注释、建立索引，再从基因或坐标提取模板。",
        "points": [
          "参考 FASTA 支持 .fa、.fasta、.fna、.fas，以及 gzip（.gz）与 BGZF（.bgz/.bgzf）压缩文件；大型文件走分片上传。",
          "按需挂载 GFF3/GTF、BED 或重复区域注释，检查参考版本及染色体名称。",
          "索引需时间与磁盘空间；演示参考资源不是完整物种基因组。"
        ],
        "routeId": "genome",
        "action": "管理模板库",
        "keywords": "fasta fastq gff gtf bed gzip bgzf bgz reference index"
      },
      {
        "id": "specificity",
        "title": "BLAST / Bowtie 特异性",
        "summary": "明确参考范围、引物方向、潜在产物与检索完整性。",
        "points": [
          "NCBI BLAST+ 是全基因组特异性判定的权威计算证据；Bowtie 1 只提供辅助命中信息。",
          "仅有 Bowtie 命中或模板内局部检查，不等于完成全基因组筛查。",
          "注意参考版本、预期靶标坐标、命中限制与截断标志。"
        ],
        "routeId": "specificity",
        "action": "打开特异性检查",
        "keywords": "blast bowtie off-target genome mispriming mismatch"
      },
      {
        "id": "batch",
        "title": "批量引物设计",
        "summary": "处理多个模板并查看任务进度和逐行失败原因。",
        "points": [
          "支持 CSV、TSV、TXT、XLSX、XLSM 文件输入；也可粘贴 FASTA/序列文本。",
          "批量设计在后台执行，完成后检查失败行与具体错误，不要只看成功数量。",
          "避免高并发重复上传同一数据；队列已满时等待当前任务释放容量。"
        ],
        "routeId": "batch",
        "action": "打开批量设计",
        "keywords": "excel csv tsv xlsx xlsm fasta multi batch"
      },
      {
        "id": "quality",
        "title": "质量复核与热力学",
        "summary": "综合检查发卡、二聚体、Tm 差及模板匹配信息。",
        "points": [
          "优先对比真实实验条件下的 Tm、GC、产物长度与 Primer3 Penalty。",
          "∆G 等结构风险是模型估计，不是扩增成功率。",
          "质量复核与热力学检查分别提供综合展示和结构计算。"
        ],
        "routeId": "quality-review",
        "action": "打开质量复核",
        "keywords": "thermo dg hairpin dimer penalty tm gc"
      },
      {
        "id": "presets",
        "title": "参数模板与高级参数",
        "summary": "以预设为起点，逐项改变 Primer3 设计条件。",
        "points": [
          "长度/Tm 常用 min-opt-max（如 18-20-27）；产物范围为 min-max（如 80-400）。",
          "不要为了产出更多候选同时放宽过多条件；先核对被放宽的参数。",
          "结构化 API 使用 0-based 坐标，不允许 PRIMER_FIRST_BASE_INDEX 非零覆盖。"
        ],
        "routeId": "presets",
        "action": "查看参数模板",
        "keywords": "preset primer first base index optimize"
      },
      {
        "id": "jobs",
        "title": "任务历史、取消与恢复",
        "summary": "追踪索引、BLAST 和批量设计的排队、运行和最终状态。",
        "points": [
          "排队中可查看位置，正在运行时显示已有的进度信息；进度未知不代表失败。",
          "取消请求不一定能立即终止已启动的外部计算。",
          "服务重启后未完成任务可能标记为 interrupted，应确认结果后重新执行。"
        ],
        "routeId": "jobs",
        "action": "查看任务历史",
        "keywords": "queue cancel restart interrupted 429 failed progress"
      },
      {
        "id": "exports",
        "title": "结果导出与可复现性",
        "summary": "保留序列、引物方向、参考版本、参数和筛查范围。",
        "points": [
          "单序列结果支持 CSV、TSV、JSON；有任务 ID 时支持服务器侧 XLSX 导出。",
          "优先保存完整原始结果，不要只截图排名或复制两条引物序列。",
          "比对结果应记录 genome_id、染色体坐标、BLAST/Bowtie 状态及截断信息。"
        ],
        "routeId": "primer-design",
        "action": "打开结果导出",
        "keywords": "json csv tsv xlsx reproducibility export"
      }
    ],
    "evidenceTitle": "如何判断结果是否可信",
    "evidenceLead": "不同层级的证据不能相互替代。界面里的“推荐”仅是计算筛选建议。",
    "evidence": [
      {
        "id": "designed",
        "title": "Primer3 设计候选",
        "tag": "计算预测",
        "description": "引物长度、Tm、GC、Penalty、二聚体与发卡风险用于初筛；无需基因组也能生成候选。",
        "note": "设计分高 ≠ 特异性已验证"
      },
      {
        "id": "screened",
        "title": "参考序列筛查",
        "tag": "计算证据",
        "description": "基于选定参考和 BLAST+ 参数搜索结合位点与可能的非目标产物。仅完成、完整的证据才可支持当前范围内的结论。",
        "note": "not_screened / failed / truncated ≠ 通过"
      },
      {
        "id": "wetlab",
        "title": "实验确认",
        "tag": "实验结果",
        "description": "需要在真实样本和具体反应体系下开展 PCR/qPCR 等验证，检查预期产物和实验对照。",
        "note": "平台计算不会自动产生实验验证"
      }
    ],
    "coordTitle": "坐标怎么填？",
    "coordLead": "最常见的错误是把基因组注释坐标直接当作 Primer3 的相对区间。",
    "coords": [
      {
        "label": "设计表单",
        "value": "100,50",
        "description": "模板内 0-based 起点 + 长度，覆盖第 101–150 个碱基（半开区间 [100,150)）。"
      },
      {
        "label": "GFF3 / GTF",
        "value": "101..150",
        "description": "通常是 1-based 双端闭区间。要用作相同模板相对区域，需转换为 start=100、length=50。"
      },
      {
        "label": "BED",
        "value": "100 150",
        "description": "通常是 0-based 半开区间，转换为 start=100、length=50；同时确认染色体与模板偏移。"
      }
    ],
    "coordNotice": "按染色体坐标设计时使用页面提供的 1-based 基因组位置/区间入口；不要把基因组绝对位置直接贴进模板相对的「包含/目标/排除」输入框。多个区间可用分号分隔，如 0,500;800,120。",
    "faqTitle": "常见问题与排查",
    "faqLead": "点击问题展开，只显示需要的说明。",
    "faqs": [
      {
        "question": "为什么没有设计出任何引物？",
        "answer": "先查看序列长度、非法字符与 N；检查目标/排除区域是否合理，产物长度是否能放入模板，然后逐项调整 Tm、GC 与引物长度。开启 explain 查看淘汰原因；不要直接无限放宽约束。",
        "routeId": "primer-design"
      },
      {
        "question": "为什么显示“未筛查”或“仅 Bowtie 辅助证据”？",
        "answer": "单序列设计的全基因组筛查默认关闭；需要选择已索引的基因组并启用特异性选项。仅检测本地模板或 Bowtie 不能替代 BLAST+。若 BLAST 不可用、失败或报告截断，需先解决相应问题。",
        "routeId": "specificity"
      },
      {
        "question": "为什么参考基因组上传很慢或检索不到染色体？",
        "answer": "大 FASTA 需要上传和建立随机访问索引；BLAST/Bowtie 数据库可在首次使用时按需建立。检查任务历史的状态、剩余磁盘空间、FASTA 标题中的染色体 ID 与参考版本；上传中不要重复提交。",
        "routeId": "genome"
      },
      {
        "question": "为什么任务排队、失败或提示 429？",
        "answer": "后端使用有界队列，过多并行任务会被拒绝（HTTP 429）。先查看「任务历史」中运行/排队任务，取消不再需要的任务，等容量释放后重试；不要高频刷新或反复提交同一输入。",
        "routeId": "jobs"
      },
      {
        "question": "为什么刷新页面后没有结果或任务显示 interrupted？",
        "answer": "已经提交的后台任务可在任务历史核对；服务器重启会中断未完成的计算，interrupted 并不代表完成。同步设计结果和浏览器草稿的保存方式不同，不应只依赖当前标签页保留科研记录。",
        "routeId": "jobs"
      },
      {
        "question": "如何选择最可信的引物？",
        "answer": "先核对设计条件及模板与基因组坐标，再比较 Primer3、热力学和完整 BLAST+ 非目标扩增证据。明确排除 failed、not_screened、截断而不能判定的候选；最后仍需结合实验体系做验证。",
        "routeId": "quality-review"
      },
      {
        "question": "结果可以直接用于实验报告吗？",
        "answer": "可以将其作为软件预测和参考序列筛查的结果，但不要表述为实验已确认。记录 Primer3/BLAST 版本、参考 FASTA 与注释版本、运行参数、日期及实际候选序列。",
        "routeId": "primer-design"
      },
      {
        "question": "怎么修改页面颜色？",
        "answer": "点击顶部调色盘图标，选择预设或输入 HEX 颜色；深色与浅色模式会分别调整可读性，颜色只保存在此浏览器。需要还原时点击「恢复默认主题色」。成功、警告、失败的状态颜色不会被覆盖。",
        "routeId": "usage"
      }
    ],
    "noteTitle": "科研使用提醒",
    "note": "实验结果的真实性取决于样本、引物条件和所选参考。全基因组“未发现脱靶”是当前参考与搜索阈值下的计算结论，不是绝对保证。",
    "count": "匹配条目"
  },
  "en": {
    "eyebrow": "Help",
    "title": "From DNA sequence to reviewable primer candidates",
    "subtitle": "Follow the real workflow. A computational pass is not experimental validation. The rail is grouped into Design, Evaluate and Reference: design first, evaluate as needed, reference whenever you need it.",
    "primary": "Start single design",
    "secondary": "Open template library",
    "startTitle": "Your first design in four steps",
    "startLead": "Start with a template alone; add an indexed reference when genome-wide specificity is needed.",
    "steps": [
      {
        "title": "Prepare the template",
        "description": "Open Primer Design (Single) and paste DNA/FASTA or load the example. A single design uses the first FASTA record; check N and invalid characters.",
        "routeId": "primer-design",
        "action": "Open designer"
      },
      {
        "title": "Choose design constraints",
        "description": "Set task, number of results, primer length, Tm, GC and product size. Use start,length for template-relative target or excluded regions.",
        "routeId": "primer-design",
        "action": "Edit parameters"
      },
      {
        "title": "Review and screen",
        "description": "Inspect sequences, penalty, Tm and dimer risk. For whole-genome off-target evidence, first index a reference and enable screening.",
        "routeId": "specificity",
        "action": "Open specificity"
      },
      {
        "title": "Export and track",
        "description": "Export CSV, TSV or JSON; server job IDs can enable XLSX export. Failed or interrupted work is visible in Job History.",
        "routeId": "jobs",
        "action": "View job history"
      }
    ],
    "topicsTitle": "Browse by task",
    "topicsLead": "Search for a feature, file format, engine or symptom to find the relevant workflow.",
    "search": "Search FASTA, BLAST, coordinates, failed jobs…",
    "empty": "No matching topics. Try sequence, coordinates, specificity or jobs.",
    "open": "Open tool",
    "topics": [
      {
        "id": "single",
        "title": "Single-template primer design",
        "summary": "Design PCR/qPCR pairs, probes and one-sided primers.",
        "points": [
          "Paste DNA/FASTA, use the example, and tune standard or advanced Primer3 parameters.",
          "Whole-genome screening is optional and disabled by default; select an indexed reference and opt in.",
          "Auto-optimize may relax constraints. Review the actual settings used."
        ],
        "routeId": "primer-design",
        "action": "Open single design",
        "keywords": "pcr qpcr primer3 forward reverse probe"
      },
      {
        "id": "genome",
        "title": "Template library and references",
        "summary": "Upload FASTA, attach annotations, index, and extract sequences by gene or coordinate.",
        "points": [
          "Supported references include .fa, .fasta, .fna, .fas, plus gzip (.gz) and BGZF (.bgz/.bgzf) compression; large uploads are chunked.",
          "Attach GFF3/GTF, BED and repeat annotations as needed; verify reference version and chromosome IDs.",
          "Indexing consumes time and disk space. Demo data is synthetic, not a complete species genome."
        ],
        "routeId": "genome",
        "action": "Open template library",
        "keywords": "fasta fastq gff gtf bed gzip bgzf bgz reference index"
      },
      {
        "id": "specificity",
        "title": "BLAST / Bowtie specificity",
        "summary": "Review search scope, orientation, possible amplicons and completeness.",
        "points": [
          "NCBI BLAST+ is authoritative for whole-genome specificity; Bowtie 1 provides supporting evidence only.",
          "Bowtie-only or local-template screening does not establish genome-wide specificity.",
          "Inspect genome version, expected target coordinates, hit limits and truncation."
        ],
        "routeId": "specificity",
        "action": "Open specificity",
        "keywords": "blast bowtie off-target genome mismatches"
      },
      {
        "id": "batch",
        "title": "Batch primer design",
        "summary": "Process multiple templates and inspect progress and per-row failures.",
        "points": [
          "Upload CSV, TSV, TXT, XLSX or XLSM; or paste FASTA/sequence text.",
          "Batch jobs run in the background. Investigate failed rows, not just the number that succeeded.",
          "Avoid duplicate uploads; if the bounded queue is full, retry after capacity becomes available."
        ],
        "routeId": "batch",
        "action": "Open batch design",
        "keywords": "excel csv tsv xlsx xlsm fasta multi batch"
      },
      {
        "id": "quality",
        "title": "Quality and thermodynamics",
        "summary": "Compare hairpins, dimers, Tm differences and template evidence.",
        "points": [
          "Compare Tm, GC, product size and Primer3 penalty under the intended assay conditions.",
          "ΔG structure risk is a model estimate, not a PCR success probability.",
          "Quality Review and Thermo Check offer complementary views."
        ],
        "routeId": "quality-review",
        "action": "Open quality review",
        "keywords": "thermo dg hairpin dimer penalty tm gc"
      },
      {
        "id": "presets",
        "title": "Presets and advanced parameters",
        "summary": "Start from a preset, then adjust Primer3 constraints deliberately.",
        "points": [
          "Size/Tm often use min-opt-max (18-20-27); product size uses min-max (80-400).",
          "Check any relaxed settings instead of broadening every threshold just to obtain hits.",
          "The structured API assumes zero-based positions and rejects nonzero PRIMER_FIRST_BASE_INDEX."
        ],
        "routeId": "presets",
        "action": "Open presets",
        "keywords": "preset primer first base index optimize"
      },
      {
        "id": "jobs",
        "title": "Job history, cancellation and interruption",
        "summary": "Monitor indexing, BLAST and batch work from queue to terminal state.",
        "points": [
          "Queued jobs may show position; running jobs show progress when available.",
          "Cancellation is cooperative and might not stop an external process immediately.",
          "Server restart can mark unfinished jobs interrupted; inspect and resubmit if needed."
        ],
        "routeId": "jobs",
        "action": "Open history",
        "keywords": "queue cancel restart interrupted 429 failed progress"
      },
      {
        "id": "exports",
        "title": "Export and reproducibility",
        "summary": "Preserve sequences, orientation, reference versions, parameters and scope.",
        "points": [
          "Single results export CSV, TSV or JSON; XLSX is available when a server job ID exists.",
          "Keep full raw results rather than a screenshot or just the two primer sequences.",
          "Record genome_id, chromosome coordinates, BLAST/Bowtie status and truncation."
        ],
        "routeId": "primer-design",
        "action": "Open results",
        "keywords": "json csv tsv xlsx reproducibility export"
      }
    ],
    "evidenceTitle": "How much does the result prove?",
    "evidenceLead": "These three evidence levels cannot be substituted for one another. Recommendations are computational rankings.",
    "evidence": [
      {
        "id": "designed",
        "title": "Primer3 design candidate",
        "tag": "Prediction",
        "description": "Length, Tm, GC, penalty, hairpin and dimer metrics guide initial selection without requiring a reference genome.",
        "note": "High design score ≠ verified specificity"
      },
      {
        "id": "screened",
        "title": "Reference-sequence screening",
        "tag": "Computational evidence",
        "description": "BLAST+ searches potential binding sites and off-target amplicons in the chosen reference under specified parameters. Only complete results support scoped conclusions.",
        "note": "not_screened / failed / truncated ≠ passed"
      },
      {
        "id": "wetlab",
        "title": "Experimental validation",
        "tag": "Lab evidence",
        "description": "PCR/qPCR experiments with samples, protocol conditions and controls must establish actual assay performance.",
        "note": "Computed results do not imply wet-lab validation"
      }
    ],
    "coordTitle": "Which coordinate system?",
    "coordLead": "Do not paste genomic annotation coordinates directly into Primer3's template-relative interval fields.",
    "coords": [
      {
        "label": "Design form",
        "value": "100,50",
        "description": "Zero-based start and length on the template; covers bases 101–150, the half-open interval [100,150)."
      },
      {
        "label": "GFF3 / GTF",
        "value": "101..150",
        "description": "Typically 1-based closed. For the same template-relative region, convert to start=100, length=50."
      },
      {
        "label": "BED",
        "value": "100 150",
        "description": "Usually 0-based half-open. Convert to start=100, length=50; account for chromosome and template offsets."
      }
    ],
    "coordNotice": "For chromosome-based design, use the page's 1-based genomic position/range controls. Do not paste absolute genomic positions into template-relative included/target/excluded fields. Separate multiple intervals with semicolons, e.g. 0,500;800,120.",
    "faqTitle": "Troubleshooting",
    "faqLead": "Expand only the question you need.",
    "faqs": [
      {
        "question": "Why were no primer candidates found?",
        "answer": "Check template length, invalid bases and N; confirm target/excluded intervals and product sizes fit the template. Adjust Tm/GC/length one constraint at a time, and inspect rejection explanations. Do not relax everything without reviewing risks.",
        "routeId": "primer-design"
      },
      {
        "question": "Why does it say not_screened or Bowtie-only?",
        "answer": "Genome screening is off by default. Select an indexed reference and enable it. Local template or Bowtie hits cannot replace BLAST+. Address unavailable, failed or truncated BLAST results before concluding specificity.",
        "routeId": "specificity"
      },
      {
        "question": "Why is reference upload/indexing slow or a chromosome missing?",
        "answer": "Large FASTA files must upload and be indexed. BLAST/Bowtie databases may be built on demand. Check Job History, disk space, FASTA chromosome headers and reference version; do not resubmit repeatedly.",
        "routeId": "genome"
      },
      {
        "question": "Why is the job queued, failed or returning HTTP 429?",
        "answer": "The executor has a bounded queue. Check active jobs, cancel unnecessary work and retry after capacity is released. Repeated submissions and frantic refreshing will not increase capacity.",
        "routeId": "jobs"
      },
      {
        "question": "Why are results missing after refresh, or marked interrupted?",
        "answer": "Inspect submitted background work in Job History. A server restart can interrupt unfinished tasks, which must not be treated as completed. Browser drafts and server history are stored separately; keep durable research records.",
        "routeId": "jobs"
      },
      {
        "question": "How do I choose a reliable primer pair?",
        "answer": "Check design constraints and coordinate mapping, then Primer3, thermodynamic risks and complete BLAST+ off-target evidence. Do not treat failed, missing or indeterminate truncated checks as passes. Verify experimentally.",
        "routeId": "quality-review"
      },
      {
        "question": "Can I cite the results in my report?",
        "answer": "Describe software predictions and reference screening accurately, not as experimental confirmation. Record software and reference versions, run settings, date and actual sequences.",
        "routeId": "primer-design"
      },
      {
        "question": "How can I change the interface color?",
        "answer": "Open the color palette in the top bar. Choose a preset or enter a HEX color; light and dark modes adjust it for readability. Your choice stays in this browser; use Restore default accent to reset. Scientific status colors remain unchanged.",
        "routeId": "usage"
      }
    ],
    "noteTitle": "Research-use boundary",
    "note": "A 'no off-targets found' result is limited to the chosen reference and search thresholds. Sample variation, assay chemistry and experimental controls still matter.",
    "count": "matching entries"
  }
}

export function filterGuideEntries(entries, term) {
  const needle = String(term || "").normalize("NFKC").trim().toLocaleLowerCase()
  if (!needle) return entries
  return entries.filter((entry) => [
    entry.title, entry.summary, entry.question, entry.answer, entry.keywords,
    ...(entry.points || []),
  ].filter(Boolean).join(" ").normalize("NFKC").toLocaleLowerCase().includes(needle))
}
