/**
 * Simple bilingual (zh/en) i18n using React context.
 * No external deps — just an object of strings plus a Provider + hook.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"

const STRINGS = {
  // App / nav
  appTitle: {
    zh: "Primer3 引物设计工作台",
    en: "Primer3 Workbench",
  },
  loading: { zh: "加载中...", en: "Loading..." },
  save: { zh: "保存", en: "Save" },
  cancel: { zh: "取消", en: "Cancel" },
  submit: { zh: "提交", en: "Submit" },
  reset: { zh: "重置", en: "Reset" },
  copy: { zh: "复制", en: "Copy" },
  copied: { zh: "已复制", en: "Copied" },
  download: { zh: "下载", en: "Download" },
  upload: { zh: "上传", en: "Upload" },
  analyze: { zh: "分析", en: "Analyze" },
  run: { zh: "运行", en: "Run" },
  design: { zh: "设计", en: "Design" },
  close: { zh: "关闭", en: "Close" },
  confirm: { zh: "确认", en: "Confirm" },
  delete: { zh: "删除", en: "Delete" },
  edit: { zh: "编辑", en: "Edit" },
  search: { zh: "搜索", en: "Search" },
  filter: { zh: "筛选", en: "Filter" },
  clear: { zh: "清空", en: "Clear" },
  apply: { zh: "应用", en: "Apply" },
  back: { zh: "返回", en: "Back" },
  next: { zh: "下一步", en: "Next" },
  refresh: { zh: "刷新", en: "Refresh" },
  export: { zh: "导出", en: "Export" },
  import: { zh: "导入", en: "Import" },

  // Nav items
  "nav.primer-design": { zh: "引物设计（单）", en: "Primer Design (Single)" },
  "nav.quality-review": { zh: "质量复核", en: "Quality Review" },
  "nav.thermo": { zh: "热力学检查", en: "Thermo Check" },
  "nav.specificity": { zh: "特异性检查", en: "Specificity" },
  "nav.genome": { zh: "基因组工作区", en: "Genome Workspace" },
  "nav.batch": { zh: "引物设计（多）", en: "Primer Design (Multiple)" },
  "nav.usage": { zh: "使用说明", en: "Guide" },
  "nav.jobs": { zh: "任务历史", en: "Job History" },

  // Statuses
  "status.ready": { zh: "就绪", en: "Ready" },
  "status.running": { zh: "运行中...", en: "Running..." },
  "status.completed": { zh: "完成", en: "Completed" },
  "status.pending": { zh: "等待中", en: "Pending" },
  "status.queued": { zh: "排队中", en: "Queued" },
  "status.succeeded": { zh: "成功", en: "Succeeded" },
  "status.failed": { zh: "失败", en: "Failed" },
  "status.cancelled": { zh: "已取消", en: "Cancelled" },
  "status.interrupted": { zh: "已中断", en: "Interrupted" },
  "status.starting": { zh: "启动中", en: "Starting" },
  "status.processing": { zh: "处理中", en: "Processing" },
  "status.error": { zh: "错误", en: "Error" },
  "status.warning": { zh: "警告", en: "Warning" },
  "status.info": { zh: "信息", en: "Info" },
  "status.waiting": { zh: "等待输入序列。", en: "Waiting for sequence input." },

  // Job history page
  "jobs.title": { zh: "任务历史", en: "Job History" },
  "jobs.description": { zh: "查看最近的设计、分析和批处理任务。", en: "Review recent design, analysis, and batch jobs." },
  "jobs.refresh": { zh: "刷新", en: "Refresh" },
  "jobs.refreshing": { zh: "刷新中...", en: "Refreshing..." },
  "jobs.statusFilter": { zh: "按状态筛选", en: "Filter by status" },
  "jobs.typeFilter": { zh: "按类型筛选", en: "Filter by type" },
  "jobs.allStatuses": { zh: "全部状态", en: "All statuses" },
  "jobs.allTypes": { zh: "全部类型", en: "All types" },
  "jobs.tableCaption": { zh: "最近任务列表", en: "Recent jobs" },
  "jobs.id": { zh: "任务 ID", en: "Job ID" },
  "jobs.type": { zh: "类型", en: "Type" },
  "jobs.status": { zh: "状态", en: "Status" },
  "jobs.progress": { zh: "进度", en: "Progress" },
  "jobs.created": { zh: "创建时间", en: "Created" },
  "jobs.completed": { zh: "完成时间", en: "Completed" },
  "jobs.actions": { zh: "操作", en: "Actions" },
  "jobs.details": { zh: "查看结果与元数据", en: "View result and metadata" },
  "jobs.result": { zh: "结果", en: "Result" },
  "jobs.error": { zh: "错误", en: "Error" },
  "jobs.metadata": { zh: "元数据", en: "Metadata" },
  "jobs.noMetadata": { zh: "此任务没有可展开的结果、错误或元数据。", en: "This job has no expandable result, error, or metadata." },
  "jobs.cancel": { zh: "取消任务", en: "Cancel job" },
  "jobs.cancelling": { zh: "取消中...", en: "Cancelling..." },
  "jobs.empty": { zh: "没有符合当前筛选条件的任务。", en: "No jobs match the current filters." },
  "jobs.loadError": { zh: "任务历史加载失败。", en: "Unable to load job history." },
  "jobs.cancelError": { zh: "任务取消失败。", en: "Unable to cancel the job." },
  "jobs.cancelSuccess": { zh: "任务取消请求已提交。", en: "Job cancellation requested." },
  "jobs.cancelConfirm": { zh: "确定要取消这个任务吗？", en: "Cancel this job?" },
  "jobs.type.genomeUpload": { zh: "基因组上传", en: "Genome upload" },
  "jobs.type.specificityCheck": { zh: "特异性检查", en: "Specificity check" },
  "jobs.type.batchDesign": { zh: "批量设计", en: "Batch design" },
  "jobs.type.promoterDesign": { zh: "启动子设计", en: "Promoter design" },
  "jobs.type.export": { zh: "结果导出", en: "Result export" },
  "jobs.unknownType": { zh: "未知类型", en: "Unknown type" },

  // Errors
  "error.network": { zh: "网络错误，请检查连接。", en: "Network error. Check your connection." },
  "error.unknown": { zh: "发生未知错误。", en: "An unknown error occurred." },
  "error.invalidSequence": { zh: "请先输入有效 DNA 序列。", en: "Please enter a valid DNA sequence first." },
  "error.required": { zh: "此字段为必填项。", en: "This field is required." },

  // Sequence
  "sequence.placeholder": {
    zh: "粘贴 DNA 序列（支持 FASTA；非法字符只提示，不修改原文）...",
    en: "Paste DNA sequence here (FASTA accepted; invalid characters are reported, not modified)...",
  },
  "sequence.length": { zh: "长度", en: "Length" },
  "sequence.gcContent": { zh: "GC 含量", en: "GC content" },
  "sequence.nCount": { zh: "N 数量", en: "N count" },
  "sequence.reverseComplement": { zh: "反向互补", en: "Reverse complement" },
  "sequence.filterPreview": { zh: "过滤预览", en: "Filter preview" },
  "sequence.uploadFile": { zh: "上传序列文件", en: "Upload sequence file" },

  // Theme
  "theme.light": { zh: "浅色模式", en: "Light mode" },
  "theme.dark": { zh: "深色模式", en: "Dark mode" },
  "language.switch": { zh: "Switch to English", en: "切换到中文" },

  // Common form
  "form.min": { zh: "最小", en: "Min" },
  "form.opt": { zh: "最优", en: "Opt" },
  "form.max": { zh: "最大", en: "Max" },

  // Engine / status bar
  "engine.offline": { zh: "引擎未连接", en: "Engine offline" },
  "engine.online": { zh: "Primer3 引擎已就绪", en: "Primer3 engine ready" },

  // Primer design page
  "design.title": { zh: "引物设计（单）", en: "Primer Design (Single)" },
  "design.runDesign": { zh: "设计引物", en: "Design Primers" },
  "design.designing": { zh: "设计中...", en: "Designing..." },
  "design.sequenceLabel": { zh: "模板序列", en: "Template Sequence" },
  "design.sequenceValid": { zh: "序列有效", en: "Valid sequence" },
  "design.sequenceInvalid": { zh: "序列无效：仅允许 A、C、G、T、N；原始文本未被修改", en: "Invalid sequence: only A, C, G, T, N are allowed; the original text was not modified" },
  "design.invalidSequence": { zh: "序列包含不支持的碱基", en: "Sequence contains unsupported bases" },
  "design.taskMode": { zh: "任务模式", en: "Task mode" },
  "design.task.generic": { zh: "通用设计", en: "Generic design" },
  "design.task.pickPcr": { zh: "PCR 引物对", en: "Pick PCR primers" },
  "design.task.pickProbe": { zh: "PCR 引物 + 探针", en: "PCR primers + probe" },
  "design.task.leftOnly": { zh: "仅正向引物", en: "Left primer only" },
  "design.task.rightOnly": { zh: "仅反向引物", en: "Right primer only" },
  "design.task.probeOnly": { zh: "仅探针", en: "Probe only" },
  "design.task.check": { zh: "检查已有引物", en: "Check existing primers" },
  "design.primerType": { zh: "引物类型", en: "Primer type" },
  "design.primerType.pair": { zh: "正反向引物对", en: "Forward + reverse pair" },
  "design.primerType.left": { zh: "仅正向引物", en: "Forward only" },
  "design.primerType.right": { zh: "仅反向引物", en: "Reverse only" },
  "design.primerType.probe": { zh: "引物对 + 内部探针", en: "Pair + internal probe" },
  "design.basicParams": { zh: "基本参数", en: "Basic Parameters" },
  "design.advancedParams": { zh: "高级参数", en: "Advanced Parameters" },
  "design.showAdvanced": { zh: "显示高级参数", en: "Show advanced" },
  "design.hideAdvanced": { zh: "隐藏高级参数", en: "Hide advanced" },
  "design.productSize": { zh: "产物长度范围 (bp)", en: "Product size range (bp)" },
  "design.productSizeHint": { zh: "设置扩增产物最小值–最大值；最大值支持到 1,000,000 bp。", en: "Set the amplicon minimum–maximum; the maximum supports up to 1,000,000 bp." },
  "design.primerSize": { zh: "引物长度 (nt)", en: "Primer length (nt)" },
  "design.primerTm": { zh: "引物 Tm (°C)", en: "Primer Tm (°C)" },
  "design.primerGc": { zh: "GC 含量 (%)", en: "GC content (%)" },
  "design.numReturn": { zh: "返回引物对数", en: "Number of pairs" },
  "design.autoOptimize": { zh: "自动优化", en: "Auto-optimize" },
  "design.autoOptimizeHint": { zh: "若未找到引物，自动放宽参数重试", en: "If no primers found, auto-relax constraints and retry" },
  "design.boundaryProtection": { zh: "边界保护", en: "Boundary protection" },
  "design.boundaryProtectionHint": { zh: "限制引物在目标区域两侧窗口内", en: "Restrict primers to windows flanking the target" },
  "design.includedRegions": { zh: "包含区域 (start,length，多个用;分隔)", en: "Included regions (start,length; semicolons for multiple)" },
  "design.targetRegions": { zh: "目标区域 (start,length)", en: "Target regions (start,length)" },
  "design.excludedRegions": { zh: "排除区域 (start,length，多个用;分隔)", en: "Excluded regions (start,length; semicolons for multiple)" },
  "design.coordinateHint": { zh: "所有区间均使用 0-based、半开区间。包含区域允许多个 start,length，用分号分隔；例如 100,50 表示 [100,150)，不包含 150。", en: "All intervals use 0-based half-open coordinates. Included/excluded fields accept multiple start,length values separated by semicolons; 100,50 means [100,150), excluding 150." },
  "design.explainResults": { zh: "保留淘汰原因", en: "Keep rejection explanations" },
  "design.screenSpecificity": { zh: "设计后筛查局部特异性", en: "Screen local specificity after design" },
  "design.maxMismatches": { zh: "特异性允许错配数", en: "Allowed specificity mismatches" },
  "design.specificityPassed": { zh: "特异性筛查完成：{count} 对通过", en: "Specificity screen complete: {count} pair(s) passed" },
  "design.specificityFailed": { zh: "特异性筛查发现风险：{count} 对通过", en: "Specificity screen found risks: {count} pair(s) passed" },
  "localData.title": { zh: "本地数据目录", en: "Local data directory" },
  "localData.hint": { zh: "本机模式下扫描配置目录中的基因组 FASTA、CDS/GFF/GTF/BED、引物/探针模板和表格数据。目录必须位于 PRIMER_LOCAL_DATA_ROOT 配置的根目录内。", en: "In local mode, scan configured host files such as genome FASTA, CDS/GFF/GTF/BED, primer/probe templates, and tables. The directory must be inside PRIMER_LOCAL_DATA_ROOT." },
  "localData.directory": { zh: "本地数据目录路径", en: "Local data directory path" },
  "localData.directoryPlaceholder": { zh: "留空使用默认目录，或输入配置根目录下的子目录", en: "Leave blank for the default, or enter a subdirectory of the configured root" },
  "localData.scan": { zh: "读取目录", en: "Read directory" },
  "localData.scanning": { zh: "读取中...", en: "Reading..." },
  "localData.root": { zh: "当前目录", en: "Current directory" },
  "localData.empty": { zh: "目录中未发现支持的文件。", en: "No supported files found in this directory." },
  "localData.kind.genome": { zh: "基因组", en: "Genome" },
  "localData.kind.cds-reference": { zh: "CDS/注释", en: "CDS/annotation" },
  "localData.kind.primer-template": { zh: "引物/探针模板", en: "Primer/probe template" },
  "localData.kind.table": { zh: "表格", en: "Table" },
  "localData.kind.other": { zh: "其他", en: "Other" },

  "design.noSequence": { zh: "请先输入或准备 DNA 序列。", en: "Please enter or prepare a DNA sequence first." },
  "design.noPrimers": { zh: "未找到符合条件的引物。请尝试放宽参数或启用自动优化。", en: "No primers found satisfying the constraints. Try relaxing parameters or enabling auto-optimize." },
  "design.resultsTitle": { zh: "设计结果", en: "Design Results" },
  "design.positionMap": { zh: "引物位置与扩增示意", en: "Primer position and amplicon map" },
  "design.positionMapHint": { zh: "位置使用 0-based 坐标；横线表示扩增产物，两端短线表示正向/反向引物。", en: "Positions use 0-based coordinates; the long line is the amplicon and the end marks are forward/reverse primers." },
  "design.mapPrimer": { zh: "引物/产物", en: "Primer/amplicon" },
  "design.mapTarget": { zh: "目标区域", en: "Target" },
  "design.mapExcluded": { zh: "排除区域", en: "Excluded" },
  "design.pairsFound": { zh: "找到 {count} 对引物", en: "{count} primer pair(s) found" },
  "design.metrics": { zh: "运行指标", en: "Run metrics" },
  "design.enterSequence": { zh: "在左侧输入序列并点击“设计引物”以查看结果。", en: "Enter a sequence on the left and click Design Primers to see results." },

  // Primer pair display
  "pair.leftPrimer": { zh: "正向引物 (Left)", en: "Forward (Left)" },
  "pair.rightPrimer": { zh: "反向引物 (Right)", en: "Reverse (Right)" },
  "pair.internalProbe": { zh: "内部探针", en: "Internal probe" },
  "pair.position": { zh: "位置", en: "Position" },
  "pair.length": { zh: "长度", en: "Length" },
  "pair.productSize": { zh: "产物", en: "Product" },
  "pair.tm": { zh: "Tm", en: "Tm" },
  "pair.gc": { zh: "GC%", en: "GC%" },
  "pair.penalty": { zh: "Penalty", en: "Penalty" },
  "pair.quality": { zh: "质量", en: "Quality" },
  "pair.thermoDetails": { zh: "热力学详情", en: "Thermo details" },
  "pair.hairpin": { zh: "发卡 ΔG", en: "Hairpin ΔG" },
  "pair.homodimer": { zh: "同源二聚体 ΔG", en: "Homodimer ΔG" },
  "pair.heterodimer": { zh: "异源二聚体 ΔG", en: "Heterodimer ΔG" },
  "pair.tmDiff": { zh: "Tm 差", en: "Tm diff" },
  "pair.endStability": { zh: "3' 端稳定性 ΔG", en: "3' end stability ΔG" },
  "pair.copyPair": { zh: "复制引物对", en: "Copy pair" },
  "pair.quality.excellent": { zh: "优秀", en: "Excellent" },
  "pair.quality.good": { zh: "良好", en: "Good" },
  "pair.quality.acceptable": { zh: "可接受", en: "Acceptable" },
  "pair.quality.poor": { zh: "较差", en: "Poor" },
  "pair.risk.pass": { zh: "通过", en: "Pass" },
  "pair.risk.warning": { zh: "警告", en: "Warning" },
  "pair.risk.high": { zh: "高风险", en: "High risk" },
  "pair.risk.unknown": { zh: "未知", en: "Unknown" },

  // Export
  "export.csv": { zh: "导出 CSV", en: "Export CSV" },
  "export.tsv": { zh: "导出 TSV", en: "Export TSV" },
  "export.json": { zh: "导出 JSON", en: "Export JSON" },
  "export.xlsx": { zh: "导出 XLSX", en: "Export XLSX" },
  "export.xlsxUnavailable": { zh: "导出 XLSX（需要服务器任务）", en: "Export XLSX (server job required)" },
  "export.fasta": { zh: "导出 FASTA", en: "Export FASTA" },
  "export.download": { zh: "下载结果", en: "Download results" },
  "export.server": { zh: "从服务器下载", en: "Download from server" },
  "exporting": { zh: "导出中...", en: "Exporting..." },

  // Batch page
  "batch.title": { zh: "引物设计（多）", en: "Primer Design (Multiple)" },
  "batch.parameters": { zh: "共享引物参数", en: "Shared primer parameters" },
  "batch.parametersHint": { zh: "批量任务使用与单条引物设计相同的任务模式、引物长度、Tm、GC 和产物范围；每行序列共享这些约束。", en: "Batch jobs use the same task mode, primer size, Tm, GC, and product range as single design; every row shares these constraints." },
  "batch.uploadCsv": { zh: "上传 CSV 文件", en: "Upload CSV file" },
  "batch.pasteSequences": { zh: "粘贴序列", en: "Paste sequences" },
  "batch.csvFormat": { zh: "CSV 格式：name,sequence[,preset_id,product_min,product_max]", en: "CSV format: name,sequence[,preset_id,product_min,product_max]" },
  "batch.textHint": { zh: "每行一条序列，或使用 FASTA 格式（>名称）。支持 name,sequence 格式。", en: "One sequence per line, or FASTA (>name). Also supports name,sequence per line." },
  "batch.preset": { zh: "默认预设", en: "Default preset" },
  "batch.run": { zh: "开始批量设计", en: "Start batch design" },
  "batch.processing": { zh: "正在处理...", en: "Processing..." },
  "batch.progress": { zh: "进度", en: "Progress" },
  "batch.results": { zh: "批量结果", en: "Batch results" },
  "batch.total": { zh: "总计", en: "Total" },
  "batch.successful": { zh: "成功", en: "Successful" },
  "batch.failed": { zh: "失败", en: "Failed" },
  "batch.pairsFound": { zh: "引物对数", en: "Primer pairs" },
  "batch.sequenceName": { zh: "序列名称", en: "Sequence name" },
  "batch.status": { zh: "状态", en: "Status" },
  "batch.pairs": { zh: "引物对数", en: "Pairs" },
  "batch.error": { zh: "错误", en: "Error" },
  "batch.noResults": { zh: "提交批量任务后，结果将在此处显示。", en: "Submit a batch job to see results here." },
  "batch.chooseFile": { zh: "选择文件", en: "Choose file" },
  "batch.noFileChosen": { zh: "未选择文件", en: "No file chosen" },
  "batch.inputMode": { zh: "输入方式", en: "Input mode" },
  "batch.modeFile": { zh: "文件上传", en: "File upload" },
  "batch.modeText": { zh: "文本输入", en: "Text input" },
  "batch.sequencesPasted": { zh: "已粘贴 {count} 条序列", en: "{count} sequence(s) pasted" },
  "batch.exportCsv": { zh: "导出 CSV", en: "Export CSV" },
  "batch.exportTsv": { zh: "导出 TSV", en: "Export TSV" },
  "batch.exportXlsx": { zh: "导出 XLSX", en: "Export XLSX" },
  "batch.exportJson": { zh: "导出 JSON", en: "Export JSON" },
  "batch.viewDetails": { zh: "查看详情", en: "View details" },

  // Quality review page
  "quality.title": { zh: "引物质量复核", en: "Primer Quality Review" },
  "quality.inputTitle": { zh: "输入引物", en: "Input primers" },
  "quality.leftLabel": { zh: "正向引物 (Left/Forward)", en: "Forward (Left) primer" },
  "quality.rightLabel": { zh: "反向引物 (Right/Reverse)", en: "Reverse (Right) primer" },
  "quality.placeholder": { zh: "输入引物序列 (ACGT)...", en: "Enter primer sequence (ACGT)..." },
  "quality.analyze": { zh: "分析质量", en: "Analyze quality" },
  "quality.analyzing": { zh: "分析中...", en: "Analyzing..." },
  "quality.overallScore": { zh: "综合评分", en: "Overall score" },
  "quality.metrics": { zh: "详细指标", en: "Detailed metrics" },
  "quality.tmMatch": { zh: "Tm 匹配", en: "Tm match" },
  "quality.gcContent": { zh: "GC 含量", en: "GC content" },
  "quality.gcClamp": { zh: "GC 钳", en: "GC clamp" },
  "quality.polyX": { zh: "多聚体串联", en: "Poly-X runs" },
  "quality.primerLength": { zh: "引物长度", en: "Primer length" },
  "quality.hairpin": { zh: "发卡结构", en: "Hairpin" },
  "quality.homodimer": { zh: "同源二聚体", en: "Homodimer" },
  "quality.heterodimer": { zh: "异源二聚体", en: "Heterodimer" },
  "quality.endStability": { zh: "3' 端稳定性", en: "3' end stability" },
  "quality.recommendations": { zh: "建议", en: "Recommendations" },
  "quality.left": { zh: "正向", en: "Forward" },
  "quality.right": { zh: "反向", en: "Reverse" },
  "quality.good": { zh: "良好", en: "Good" },
  "quality.moderate": { zh: "中等", en: "Moderate" },
  "quality.missing": { zh: "缺失", en: "Missing" },
  "quality.excellent": { zh: "优秀", en: "Excellent" },
  "quality.ideal": { zh: "理想", en: "Ideal" },
  "quality.acceptable": { zh: "可接受", en: "Acceptable" },
  "quality.borderline": { zh: "边缘", en: "Borderline" },
  "quality.poor": { zh: "较差", en: "Poor" },
  "quality.pass": { zh: "通过", en: "Pass" },
  "quality.warning": { zh: "警告", en: "Warning" },
  "quality.high": { zh: "高风险", en: "High risk" },
  "quality.unknown": { zh: "未知", en: "Unknown" },
  "quality.weak": { zh: "弱", en: "Weak" },
  "quality.strong": { zh: "强", en: "Strong" },
  "quality.selectHint": { zh: "输入一对引物序列，点击“分析质量”查看详细的热力学与序列质量评估。", en: "Enter a primer pair and click Analyze to see detailed thermodynamic and sequence quality assessment." },
  "quality.tmDiff": { zh: "Tm 差值", en: "Tm difference" },
  "quality.dimerRisk": { zh: "二聚体风险", en: "Dimer risk" },
  "quality.detailedQuality": { zh: "详细质量分析", en: "Detailed quality analysis" },
  "quality.scoreBand": { zh: "评分等级", en: "Score tier" },
  "quality.colorLegend": { zh: "颜色说明", en: "Color legend" },
  "quality.legendExcellent": { zh: "绿色：优秀 / 通过", en: "Green: excellent / pass" },
  "quality.legendAcceptable": { zh: "黄色：可接受 / 注意", en: "Amber: acceptable / review" },
  "quality.legendWarning": { zh: "橙色：警告 / 边缘", en: "Orange: warning / borderline" },
  "quality.legendPoor": { zh: "红色：较差 / 高风险", en: "Red: poor / high risk" },

  // Thermo page
  "thermo.title": { zh: "热力学检查", en: "Thermo Check" },
  "thermo.modeSingle": { zh: "单条引物", en: "Single primer" },
  "thermo.modePair": { zh: "引物对", en: "Primer pair" },
  "thermo.sequence": { zh: "引物序列", en: "Primer sequence" },
  "thermo.leftSequence": { zh: "正向引物序列", en: "Forward primer sequence" },
  "thermo.rightSequence": { zh: "反向引物序列", en: "Reverse primer sequence" },
  "thermo.runCheck": { zh: "运行检查", en: "Run check" },
  "thermo.checking": { zh: "检查中...", en: "Checking..." },
  "thermo.results": { zh: "热力学结果", en: "Thermodynamic results" },
  "thermo.advancedParams": { zh: "反应体系参数", en: "Reaction conditions" },
  "thermo.mvConc": { zh: "一价离子 (mM)", en: "Monovalent (mM)" },
  "thermo.dvConc": { zh: "二价离子 Mg²⁺ (mM)", en: "Divalent Mg²⁺ (mM)" },
  "thermo.dntpConc": { zh: "dNTP (mM)", en: "dNTP (mM)" },
  "thermo.dnaConc": { zh: "寡核苷酸浓度 (nM)", en: "Oligo conc (nM)" },
  "thermo.tempC": { zh: "温度 (°C)", en: "Temperature (°C)" },
  "thermo.enterSequence": { zh: "输入引物序列以运行热力学检查。", en: "Enter a primer sequence to run thermodynamics." },
  "thermo.meltingTemp": { zh: "熔解温度 Tm", en: "Melting temp Tm" },

  // Presets page
  "presets.title": { zh: "参数模板", en: "Presets" },
  "presets.builtin": { zh: "内置模板", en: "Built-in presets" },
  "presets.custom": { zh: "自定义模板", en: "Custom presets" },
  "presets.apply": { zh: "应用", en: "Apply" },
  "presets.applied": { zh: "已应用", en: "Applied" },
  "presets.createNew": { zh: "新建模板", en: "New preset" },
  "presets.nameZh": { zh: "中文名", en: "Name (中文)" },
  "presets.nameEn": { zh: "英文名", en: "Name (English)" },
  "presets.descZh": { zh: "中文描述", en: "Description (中文)" },
  "presets.descEn": { zh: "英文描述", en: "Description (English)" },
  "presets.create": { zh: "创建", en: "Create" },
  "presets.noCustom": { zh: "暂无自定义模板。点击“新建模板”创建第一个。", en: "No custom presets yet. Click New preset to create one." },
  "presets.confirmDelete": { zh: "确定删除此模板？", en: "Delete this preset?" },
  "presets.templateType": { zh: "模板类型", en: "Template type" },
  "presets.count": { zh: "共 {count} 个模板", en: "{count} preset(s) total" },

  // Common labels
  "common.kcalPerMol": { zh: "kcal/mol", en: "kcal/mol" },
  "common.celsius": { zh: "°C", en: "°C" },
  "common.bp": { zh: "bp", en: "bp" },
  "common.nt": { zh: "nt", en: "nt" },

  // Genome workspace
  "genome.title": { zh: "基因组工作区", en: "Genome Workspace" },
  "genome.uploadFasta": { zh: "上传 FASTA 文件", en: "Upload FASTA File" },
  "genome.uploadHint": { zh: "选择 FASTA 建立参考基因组索引；可同时选择 GFF/GTF/BED 注释和 .fai 索引文件。支持 .gz 压缩。", en: "Choose a FASTA to build the reference index; optionally select GFF/GTF/BED annotation and a .fai index. gzip .gz is supported." },
  "genome.uploadFormats": { zh: ".fasta、.fa、.fna；支持 gzip 压缩（.gz）", en: ".fasta, .fa, .fna; gzip-compressed (.gz) supported" },
  "genome.supportingFiles": { zh: "配套文件（可同时选择）", en: "Supporting files (select together)" },
  "genome.annotationFile": { zh: "注释文件（GFF/GTF/BED）", en: "Annotation (GFF/GTF/BED)" },
  "genome.faiFile": { zh: "FASTA 索引（.fai）", en: "FASTA index (.fai)" },
  "genome.chooseFile": { zh: "选择文件", en: "Choose file" },
  "genome.attachFiles": { zh: "上传配套文件", en: "Attach files" },
  "genome.attachAfterIndex": { zh: "FASTA 建立索引后会自动附加已选文件。", en: "Selected files will be attached after FASTA indexing." },
  "genome.supportingUploaded": { zh: "配套文件已上传", en: "Supporting files uploaded" },
  "genome.rename": { zh: "重命名", en: "Rename" },
  "genome.saveName": { zh: "保存名称", en: "Save name" },
  "genome.cancelRename": { zh: "取消重命名", en: "Cancel rename" },
  "genome.referenceGenome": { zh: "设计物种 / 参考基因组", en: "Design species / reference genome" },
  "genome.noReferenceGenome": { zh: "不指定（仅使用输入序列）", en: "Not specified (use input sequence only)" },
  "genome.referenceHint": { zh: "选择已上传并完成索引的基因组，设计记录会绑定该物种。", en: "Choose an indexed upload to bind this design to a species/reference." },
  "genome.referenceFiles": { zh: "参考基因组与注释", en: "Reference genome & annotation" },
  "genome.referenceFilesHint": { zh: "上传 FASTA 后等待索引完成；可在此选择 GFF/GTF/BED/CDS 注释和 .fai。删除会永久移除该参考目录。", en: "Upload FASTA and wait for indexing; attach GFF/GTF/BED/CDS annotation or .fai here. Deletion permanently removes the reference directory." },
  "genome.selectReference": { zh: "选择已索引的参考基因组", en: "Select an indexed reference" },
  "genome.uploadReference": { zh: "上传 FASTA", en: "Upload FASTA" },
  "genome.deleteReference": { zh: "删除参考", en: "Delete reference" },
  "genome.confirmDelete": { zh: "确定删除参考 {name}？此操作不可撤销。", en: "Delete reference {name}? This cannot be undone." },
  "genome.deleted": { zh: "参考基因组已删除", en: "Reference genome deleted" },
  "genome.indexed": { zh: "已建立索引", en: "Indexed" },
  "genome.indexedReady": { zh: "参考索引已就绪", en: "Reference index is ready" },
  "genome.indexFailed": { zh: "参考索引失败", en: "Reference indexing failed" },
  "genome.attached": { zh: "已附加", en: "Attached" },
  "genome.chooseAnnotation": { zh: "选择 GFF/GTF/BED/CDS", en: "Choose GFF/GTF/BED/CDS" },
  "genome.chooseFai": { zh: "选择 .fai（可选）", en: "Choose .fai (optional)" },
  "genome.attachSupporting": { zh: "附加配套文件", en: "Attach supporting files" },
  "genome.attaching": { zh: "附加中...", en: "Attaching..." },
  "genome.supportingFilesAttached": { zh: "配套参考文件已附加", en: "Supporting reference files attached" },
  "genome.coordinateDesign": { zh: "按染色体坐标设计", en: "Design by chromosome coordinate" },
  "genome.coordinateHint": { zh: "输入 1-based 染色体坐标，提取上下游窗口后直接生成引物。边界会自动限制在染色体范围内。", en: "Enter a 1-based chromosome coordinate to extract an upstream/downstream window for primer design. Chromosome boundaries are clamped automatically." },
  "genome.chromosome": { zh: "染色体 / 序列 ID", en: "Chromosome / sequence ID" },
  "genome.selectChromosome": { zh: "选择染色体或序列", en: "Select chromosome or sequence" },
  "genome.coordinatePosition": { zh: "坐标（1-based）", en: "Position (1-based)" },
  "genome.coordinatePositionHint": { zh: "用户坐标从 1 开始；Primer3 内部使用 0-based 区域。", en: "User coordinates start at 1; Primer3 regions use 0-based offsets internally." },
  "genome.upstream": { zh: "上游长度 (bp)", en: "Upstream length (bp)" },
  "genome.downstream": { zh: "下游长度 (bp)", en: "Downstream length (bp)" },
  "genome.extractRegion": { zh: "提取区域", en: "Extract region" },
  "genome.extracting": { zh: "提取中...", en: "Extracting..." },
  "genome.coordinateMissing": { zh: "请选择参考基因组和染色体，并填写有效坐标。", en: "Select a reference and chromosome, then enter a valid coordinate." },
  "genome.coordinateExtracted": { zh: "已提取 {start}–{end} 区域", en: "Extracted region {start}–{end}" },
  "genome.bundledResources": { zh: "预制参考资源", en: "Bundled reference resources" },
  "genome.installResource": { zh: "安装并索引", en: "Install & index" },
  "genome.installingResource": { zh: "正在安装参考序列和注释...", en: "Installing reference and annotation..." },
  "genome.resourceInstallFailed": { zh: "预制参考资源安装失败。", en: "Bundled reference installation failed." },
  "genome.dragDrop": { zh: "拖拽文件到此处，或点击选择", en: "Drag & drop a file here, or click to select" },
  "genome.uploading": { zh: "上传中...", en: "Uploading..." },
  "genome.indexing": { zh: "建立索引中...", en: "Indexing genome..." },
  "genome.uploaded": { zh: "上传完成", en: "Upload complete" },
  "genome.sequences": { zh: "序列数", en: "Sequences" },
  "genome.totalBases": { zh: "总碱基数", en: "Total bases" },
  "genome.gcPercent": { zh: "GC 含量", en: "GC content" },
  "genome.fileSize": { zh: "文件大小", en: "File size" },
  "genome.featuresCount": { zh: "注释特征", en: "Annotated features" },
  "genome.featureBrowser": { zh: "特征浏览器", en: "Feature Browser" },
  "genome.noFeatures": { zh: "尚未附加注释特征。请上传 GFF/GTF/BED/CDS 参考文件。", en: "No annotation features attached yet. Upload a GFF/GTF/BED/CDS reference file." },
  "genome.strandFilter": { zh: "链", en: "Strand" },
  "genome.strandAll": { zh: "全部", en: "All" },
  "genome.strandPlus": { zh: "正链 (+)", en: "Forward (+)" },
  "genome.strandMinus": { zh: "负链 (-)", en: "Reverse (-)" },
  "genome.colFeatureId": { zh: "ID", en: "ID" },
  "genome.colSeqid": { zh: "序列", en: "Seq" },
  "genome.colStart": { zh: "起始", en: "Start" },
  "genome.colEnd": { zh: "终止", en: "End" },
  "genome.colStrand": { zh: "链", en: "Strand" },
  "genome.colLength": { zh: "长度", en: "Length" },
  "genome.colFrame": { zh: "读框", en: "Frame" },
  "genome.colAaLen": { zh: "AA", en: "AA" },
  "genome.designPromoter": { zh: "设计启动子引物", en: "Design promoter primers" },
  "genome.promoterConfig": { zh: "启动子区域配置", en: "Promoter region config" },
  "genome.promoterUpstream": { zh: "上游长度 (bp)", en: "Upstream (bp)" },
  "genome.promoterDownstream": { zh: "CDS 内延伸 (bp)", en: "Into CDS (bp)" },
  "genome.designing": { zh: "设计中...", en: "Designing..." },
  "genome.promoterRegion": { zh: "启动子区域", en: "Promoter region" },
  "genome.regionInfo": { zh: "区域 {seqid}:{start}-{end} ({length} bp, {strand}链)", en: "Region {seqid}:{start}-{end} ({length} bp, {strand})" },
  "genome.primerPairsFound": { zh: "找到 {count} 对引物", en: "{count} primer pair(s) found" },
  "genome.noGenome": { zh: "请先上传 FASTA 参考基因组。", en: "Please upload a FASTA reference genome first." },
  "genome.pagination": { zh: "第 {page} / {total} 页", en: "Page {page} of {total}" },
  "genome.prevPage": { zh: "上一页", en: "Previous" },
  "genome.nextPage": { zh: "下一页", en: "Next" },
  "genome.selectedCds": { zh: "选中 CDS", en: "Selected CDS" },

  // Specificity page
  "spec.title": { zh: "特异性检查", en: "Specificity Check" },
  "spec.localCheck": { zh: "局部特异性检查", en: "Local Specificity Check" },
  "spec.localHint": { zh: "在给定模板序列中扫描引物结合位点（支持 0-N 个错配），用于快速评估引物在局部区域的特异性。", en: "Scan primer binding sites within a template sequence (with 0-N mismatches allowed) to quickly assess primer specificity in a local region." },
  "spec.primerSeq": { zh: "引物序列", en: "Primer sequence" },
  "spec.templateSeq": { zh: "模板序列", en: "Template sequence" },
  "spec.maxMismatches": { zh: "最大错配数", en: "Max mismatches" },
  "spec.runCheck": { zh: "运行检查", en: "Run Check" },
  "spec.checking": { zh: "检查中...", en: "Checking..." },
  "spec.enterSeq": { zh: "输入引物和模板序列以开始检查。", en: "Enter primer and template sequences to run the check." },
  "spec.totalSites": { zh: "结合位点总数", en: "Total binding sites" },
  "spec.forwardSites": { zh: "正链位点", en: "Forward sites" },
  "spec.reverseSites": { zh: "负链位点", en: "Reverse sites" },
  "spec.primerTm": { zh: "引物 Tm (估算)", en: "Primer Tm (est.)" },
  "spec.bindingSites": { zh: "结合位点列表", en: "Binding sites" },
  "spec.colPosition": { zh: "位置", en: "Position" },
  "spec.colStrand": { zh: "链", en: "Strand" },
  "spec.colMismatches": { zh: "错配", en: "Mismatches" },
  "spec.colSeq": { zh: "匹配序列", en: "Matched seq" },
  "spec.noSites": { zh: "未发现结合位点。", en: "No binding sites found." },
  "spec.uniqueSite": { zh: "唯一结合位点 — 特异性良好。", en: "Unique binding site — good specificity." },
  "spec.multipleSites": { zh: "发现多个结合位点，存在非特异扩增风险。", en: "Multiple binding sites detected — risk of non-specific amplification." },
  "spec.templateLen": { zh: "模板长度", en: "Template length" },
  "spec.primerLen": { zh: "引物长度", en: "Primer length" },
}

const LanguageContext = createContext({
  language: "zh",
  setLanguage: () => {},
  t: (key) => key,
})

function readStoredLanguage() {
  if (typeof window === "undefined") return "zh"
  try {
    const stored = window.localStorage.getItem("primer3-language")
    if (stored === "zh" || stored === "en") return stored
  } catch { /* ignore */ }
  // Auto-detect from navigator
  const nav = typeof navigator !== "undefined" ? navigator.language || "" : ""
  return nav.toLowerCase().startsWith("zh") ? "zh" : "en"
}

export function LanguageProvider({ children, initialLang }) {
  const [language, setLanguageState] = useState(() => initialLang || readStoredLanguage())

  useEffect(() => {
    try {
      window.localStorage.setItem("primer3-language", language)
    } catch { /* ignore */ }
    document.documentElement.lang = language === "zh" ? "zh-CN" : "en"
  }, [language])

  const setLanguage = useCallback((lang) => {
    if (lang !== "zh" && lang !== "en") return
    setLanguageState(lang)
  }, [])

  const t = useCallback(
    (key, vars) => {
      const entry = STRINGS[key]
      let text = entry ? (entry[language] ?? entry.en ?? entry.zh ?? key) : key
      if (vars && typeof vars === "object") {
        Object.entries(vars).forEach(([k, v]) => {
          text = text.replace(new RegExp(`\\{${k}\\}`, "g"), String(v))
        })
      }
      return text
    },
    [language],
  )

  const value = useMemo(() => ({ language, setLanguage, t }), [language, setLanguage, t])

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useI18n() {
  return useContext(LanguageContext)
}

/** Shortcut hook for the translate function. */
export function useT() {
  return useContext(LanguageContext).t
}

export const t = (key, lang = "zh") => {
  const entry = STRINGS[key]
  return entry ? (entry[lang] ?? entry.en ?? key) : key
}

export { STRINGS }
export default LanguageContext
