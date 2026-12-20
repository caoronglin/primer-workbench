/**
 * Simple bilingual (zh/en) i18n using React context.
 * No external deps — just an object of strings plus a Provider + hook.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

const STRINGS = {
  "outward.oneRecord": {
    zh: "请选择单条环状序列，不能合并多个 FASTA 条目。",
    en: "Choose one circular sequence; multiple FASTA records cannot be concatenated.",
  },
  "outward.title": { zh: "环状扩增", en: "Circular amplification" },
  "outward.input": { zh: "设计输入", en: "Design input" },
  "outward.help": {
    zh: "仅用于已确认的环状 DNA。删除按顺时针方向；起点大于终点表示跨原点。引物位于保留骨架两端窗口内；产物长度按实际结合位点计算。最多 500,000 bp。",
    en: "Use confirmed circular DNA only. Deletions run clockwise; start > end crosses the origin. Primers bind in the two backbone windows; product length follows actual binding sites. Maximum 500,000 bp.",
  },
  "outward.source": { zh: "序列来源", en: "Sequence source" },
  "outward.pasted": { zh: "输入序列", en: "Paste sequence" },
  "outward.saved": { zh: "模板库", en: "Template library" },
  "outward.sequence": { zh: "环状 DNA 序列", en: "Circular DNA sequence" },
  "outward.choose": { zh: "请选择", en: "Choose\u2026" },
  "outward.seqid": { zh: "序列条目", en: "Sequence record" },
  "outward.confirm": {
    zh: "我确认输入为环状 DNA",
    en: "I confirm this is circular DNA",
  },
  "outward.operation": { zh: "操作", en: "Operation" },
  "outward.delete": { zh: "删除片段", en: "Delete segment" },
  "outward.linearize": { zh: "单点线性化", en: "Linearize at a breakpoint" },
  "outward.start": { zh: "起点 / 断点", en: "Start / breakpoint" },
  "outward.end": { zh: "终点（不包含）", en: "End (excluded)" },
  "outward.forwardWindow": { zh: "正向窗口（bp）", en: "Forward window (bp)" },
  "outward.reverseWindow": { zh: "反向窗口（bp）", en: "Reverse window (bp)" },
  "outward.options": { zh: "更多选项", en: "More options" },
  "outward.forward_tail": { zh: "正向 5′ 尾序列", en: "Forward 5\u2032 tail" },
  "outward.reverse_tail": { zh: "反向 5′ 尾序列", en: "Reverse 5\u2032 tail" },
  "outward.product_size_range": {
    zh: "产物范围（可选）",
    en: "Product range (optional)",
  },
  "outward.count": { zh: "返回对数", en: "Pairs to return" },
  "outward.run": { zh: "设计引物", en: "Design primers" },
  // 表单校验文案（原来靠浏览器原生气泡，是英文且不落样式）
  "outward.required": { zh: "这一项必填", en: "This field is required" },
  "outward.running": { zh: "正在设计…", en: "Designing\u2026" },
  "outward.results": { zh: "设计结果", en: "Design results" },
  "outward.cancelled": { zh: "设计已取消。", en: "Design cancelled." },
  "outward.interrupted": {
    zh: "任务已中断，请重新设计。",
    en: "Job interrupted. Submit again.",
  },
  "outward.empty": {
    zh: "完成输入后开始设计。",
    en: "Complete the input to design primers.",
  },
  "outward.retained": { zh: "保留骨架", en: "Retained backbone" },
  "outward.evidence": {
    zh: "此结果未做全基因组特异性检查；5′ 尾序列不参与结合区 Tm 计算。",
    en: "Whole-genome specificity has not been screened. Binding-site Tm excludes 5\u2032 tails.",
  },
  "outward.noPairs": {
    zh: "未找到符合条件的引物对。",
    en: "No matching primer pairs found.",
  },
  "outward.full": { zh: "覆盖完整骨架", en: "Covers full backbone" },
  "outward.partial": { zh: "未覆盖完整骨架", en: "Partial backbone coverage" },
  "outward.forward": { zh: "正向引物", en: "Forward primer" },
  "outward.reverse": { zh: "反向引物", en: "Reverse primer" },
  "outward.binding": { zh: "骨架结合区", en: "Backbone binding region" },
  "outward.mapping": {
    zh: "原环坐标与片段",
    en: "Original circle coordinates and segments",
  },
  "outward.deleteRangeExceedsTemplate": {
    zh: "删除区间超出环状模板长度（模板 {length} bp）。",
    en: "Delete interval exceeds the circular template length ({length} bp).",
  },

  "help.open": { zh: "查看说明", en: "Show help" },
  "help.close": { zh: "关闭说明", en: "Dismiss help" },
  "help.coordinates": { zh: "区间坐标", en: "Region coordinates" },
  "help.coordinateShort": {
    zh: "从 0 开始，左闭右开。100–250 表示 [100,250)；多个区间用分号分隔。",
    en: "Start at 0; exclude the end. 100–250 means [100,250). Separate regions with semicolons.",
  },
  "help.legacy": { zh: "旧格式说明", en: "Legacy format" },
  "geneCds.title": { zh: "按 Gene ID 提取 CDS", en: "Extract CDS by Gene ID" },
  "geneCds.options": { zh: "转录本", en: "Transcript" },
  "geneCds.defaultChoice": { zh: "默认最长 CDS", en: "Longest CDS by default" },
  "geneCds.details": {
    zh: "片段与提取说明",
    en: "Segments and extraction details",
  },
  "genome.resourceDetails": {
    zh: "资源与索引详情",
    en: "Resource and index details",
  },
  "localData.truncated": {
    zh: "已达目录扫描上限，结果不完整。",
    en: "The catalogue limit was reached; results are incomplete.",
  },
  "jobs.type.geneCdsExtract": { zh: "按基因提取 CDS", en: "Extract gene CDS" },
  "geneCds.help": {
    zh: "使用当前参考的 GFF3/GTF 注释精确匹配 Gene ID，拼接 CDS 外显子。负链自动反向互补。",
    en: "Match an exact Gene ID in this reference's GFF3/GTF and splice its CDS segments. Minus-strand CDS is reverse-complemented.",
  },
  "geneCds.annotationRequired": {
    zh: "请先为当前参考上传包含 CDS 的 GFF3/GTF 注释。",
    en: "Attach a GFF3/GTF annotation containing CDS records to this reference first.",
  },
  "geneCds.geneId": { zh: "Gene ID（精确匹配）", en: "Gene ID (exact match)" },
  "geneCds.transcriptId": {
    zh: "Transcript ID（可选）",
    en: "Transcript ID (optional)",
  },
  "geneCds.longest": {
    zh: "默认选最长 CDS；等长时按 Transcript ID 排序取首个。",
    en: "Default: longest CDS; ties use the first Transcript ID in lexical order.",
  },
  "geneCds.explicit": {
    zh: "已使用指定的 Transcript ID。",
    en: "Used the explicitly selected Transcript ID.",
  },
  "geneCds.extract": { zh: "提取 CDS", en: "Extract CDS" },
  "geneCds.running": {
    zh: "正在读取注释并提取 CDS…",
    en: "Reading annotation and extracting CDS…",
  },
  "geneCds.cancelled": { zh: "提取已取消。", en: "Extraction cancelled." },
  "geneCds.interrupted": {
    zh: "任务已中断，请重新提取。",
    en: "The job was interrupted. Submit again.",
  },
  "geneCds.selected": {
    zh: "转录本 {transcript} · {length} bp · {strand} 链 · 共比较 {count} 个有 CDS 的转录本",
    en: "Transcript {transcript} · {length} bp · strand {strand} · compared {count} coding transcripts",
  },
  "geneCds.segments": {
    zh: "CDS 片段（1-based 闭区间，转录方向）",
    en: "CDS segments (1-based inclusive, transcript order)",
  },
  "geneCds.fasta": { zh: "提取的 CDS FASTA", en: "Extracted CDS FASTA" },
  "geneCds.copyFailed": {
    zh: "复制失败，请下载 FASTA 或手动复制。",
    en: "Copy failed. Download the FASTA or copy the text manually.",
  },
  "geneCds.phaseNote": {
    zh: "保留注释 CDS 的全部碱基与 phase 信息，不补起止密码子；未做蛋白翻译或实验验证。",
    en: "All annotated CDS bases and phase values are preserved. No start/stop codons are added; translation and experimental validity are not verified.",
  },
  // App / nav
  appTitle: {
    zh: "Primer3 引物设计平台",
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
  "upload.cancel": { zh: "取消上传", en: "Cancel upload" },
  "upload.removeFile": { zh: "移除文件", en: "Remove file" },
  "upload.progress": { zh: "上传进度", en: "Upload progress" },
  "upload.fileReady": {
    zh: "已选择 {name}（{size}）",
    en: "Selected {name} ({size})",
  },
  "upload.fileEmpty": {
    zh: "文件为空，请选择包含内容的文件。",
    en: "The file is empty. Choose a file with content.",
  },
  "upload.fileTooLarge": {
    zh: "文件超过 {size} 上传上限。",
    en: "The file exceeds the {size} upload limit.",
  },
  "upload.fileType": {
    zh: "文件类型不支持，请选择：{extensions}。",
    en: "Unsupported file type. Choose: {extensions}.",
  },
  "upload.readingFile": { zh: "正在读取 {name}...", en: "Reading {name}..." },
  "upload.reading": { zh: "读取中...", en: "Reading..." },
  "upload.cancelled": { zh: "上传已取消。", en: "Upload cancelled." },
  "upload.chunkRetrying": {
    zh: "第 {index}/{count} 个分片上传失败，正在重试（第 {attempt}/{attempts} 次）…",
    en: "Chunk {index}/{count} failed; retrying (attempt {attempt}/{attempts})…",
  },
  "upload.chunkFailed": {
    zh: "第 {index}/{count} 个分片上传失败：{message}。已上传的分片不会丢失，可重新开始上传继续重试。",
    en: "Chunk {index}/{count} failed: {message}. Already uploaded chunks are not lost, but starting the upload again transfers the whole file from the start.",
  },
  "workspace.uploadSequence": { zh: "载入序列", en: "Load sequence" },
  "workspace.replaceSequence": { zh: "更换序列", en: "Replace sequence" },
  "header.sequenceFileTooLarge": {
    zh: "文件超过 64 MiB，无法直接载入工作区。大型参考文件请使用基因组工作区上传。",
    en: "Files over 64 MiB cannot be loaded directly into the workspace. Use Genome Workspace for large reference files.",
  },
  "header.sequenceFileReadFailed": {
    zh: "无法读取此序列文件，请检查文件后重试。",
    en: "Could not read this sequence file. Check the file and try again.",
  },
  "header.sequenceFileDecompressionUnsupported": {
    zh: "当前浏览器不支持 gzip 解压（DecompressionStream），无法读取压缩序列文件。请改用未压缩的 FASTA/FASTQ 文件，或升级浏览器。",
    en: "This browser does not support gzip decompression (DecompressionStream), so compressed sequence files cannot be read. Use an uncompressed FASTA/FASTQ file or upgrade your browser.",
  },
  "header.sequenceFileDecompressedTooLarge": {
    zh: "压缩文件解压后超过 64 MiB，已中止读取。大型参考文件请使用基因组工作区上传。",
    en: "The compressed file expands beyond 64 MiB, so reading was stopped. Use Genome Workspace for large reference files.",
  },
  "header.sequenceFileMultiMemberGzip": {
    zh: "该文件是多段 gzip（多个 gzip 成员拼接），快速设计暂不支持。请改用基因组工作区上传。",
    en: "This file is a multi-member gzip (concatenated gzip streams), which quick design does not support. Upload it in Genome Workspace instead.",
  },
  "header.sequenceFileMalformedBgzf": {
    zh: "该 BGZF（.bgz/.bgzf）文件的分块结构损坏或被截断，无法读取。",
    en: "This BGZF (.bgz/.bgzf) file has a corrupt or truncated block structure, so it cannot be read.",
  },
  analyze: { zh: "分析", en: "Analyze" },
  run: { zh: "运行", en: "Run" },
  design: { zh: "设计", en: "Design" },
  close: { zh: "关闭", en: "Close" },
  gotIt: { zh: "知道了", en: "Got it" },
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
  "nav.jobs": { zh: "任务历史", en: "Job History" },
  "nav.jobsShort": { zh: "历史", en: "Jobs" },
  "nav.presets": { zh: "参数模板", en: "Presets" },
  "nav.sequence-prep": { zh: "序列准备", en: "Sequence Prep" },
  "header.guideLabel": { zh: "使用说明", en: "Guide" },
  "header.moreTools": { zh: "更多工具", en: "More tools" },
  "header.clearSequence": { zh: "清除当前序列", en: "Clear current sequence" },
  "header.toggleSidebar": { zh: "切换导航栏", en: "Toggle sidebar" },
  "header.expandSidebar": { zh: "展开导航栏", en: "Expand sidebar" },
  "header.collapseSidebar": { zh: "收起导航栏", en: "Collapse sidebar" },
  "header.toggleTheme": { zh: "切换主题", en: "Toggle theme" },
  "nav.close": { zh: "关闭导航", en: "Close navigation" },
  "nav.skipToContent": { zh: "跳转到主要内容", en: "Skip to main content" },
  // Rail group headings. They are also the accessible names of the nav regions.
  "nav.other": { zh: "其他功能", en: "Other" },
  "nav.group.design": { zh: "设计", en: "Design" },
  "nav.group.evidence": { zh: "评估", en: "Evaluate" },
  "nav.group.resources": { zh: "资料", en: "Reference" },
  "software.statusRail": {
    zh: "软件组件状态",
    en: "Software component status",
  },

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
  "status.disconnected": { zh: "引擎未连接", en: "Engine disconnected" },
  "status.warning": { zh: "警告", en: "Warning" },
  "status.info": { zh: "信息", en: "Info" },
  "status.waiting": { zh: "等待输入序列。", en: "Waiting for sequence input." },

  // Job history page
  "jobs.retryAfter": {
    zh: "任务队列繁忙，请等待 {count} 秒后再次提交。",
    en: "The job queue is busy. Wait {count} seconds before submitting again.",
  },
  "jobs.title": { zh: "任务历史", en: "Job History" },
  "jobs.description": {
    zh: "查看最近的设计、分析和批处理任务。",
    en: "Review recent design, analysis, and batch jobs.",
  },
  "jobs.queueTitle": { zh: "任务队列", en: "Job queue" },
  "jobs.queueDescription": {
    zh: "仅显示当前浏览器的有界队列、优先级与去重状态。",
    en: "Bounded-queue, priority, and deduplication status for this browser only.",
  },
  "jobs.queueRunning": { zh: "运行中", en: "Running" },
  "jobs.queueQueued": { zh: "排队中", en: "Queued" },
  "jobs.queueAvailable": { zh: "可用槽位", en: "Available slots" },
  "jobs.queueCapacity": { zh: "队列容量", en: "Queue capacity" },
  "jobs.queueOldestWait": { zh: "最长等待", en: "Oldest wait" },
  "jobs.queueDeduplicated": { zh: "活跃去重提交", en: "Active duplicates" },
  "jobs.queueSeconds": { zh: "{count} 秒", en: "{count} sec" },
  "jobs.queueRunningShort": { zh: "运行", en: "run" },
  "jobs.queueQueuedShort": { zh: "排队", en: "queued" },
  "jobs.queueUnavailable": {
    zh: "暂时无法读取队列状态。",
    en: "Queue status is temporarily unavailable.",
  },
  "jobs.priority.interactive": { zh: "交互", en: "Interactive" },
  "jobs.priority.normal": { zh: "常规", en: "Normal" },
  "jobs.priority.background": { zh: "后台", en: "Background" },
  "jobs.refresh": { zh: "刷新", en: "Refresh" },
  "jobs.refreshing": { zh: "刷新中...", en: "Refreshing..." },
  "job.pollFailed": {
    zh: "无法获取任务状态，任务可能仍在运行。请重试获取状态。",
    en: "Could not fetch the task status. The job may still be running; retry to check again.",
  },
  "job.retryPoll": { zh: "重试获取状态", en: "Retry status" },
  "jobs.statusFilter": { zh: "按状态筛选", en: "Filter by status" },
  "jobs.typeFilter": { zh: "按类型筛选", en: "Filter by type" },
  "jobs.allStatuses": { zh: "全部状态", en: "All statuses" },
  "jobs.allTypes": { zh: "全部类型", en: "All types" },
  "jobs.progress": { zh: "进度", en: "Progress" },
  "jobs.created": { zh: "创建时间", en: "Created" },
  "jobs.completed": { zh: "完成时间", en: "Completed" },
  "jobs.details": { zh: "查看结果与元数据", en: "View result and metadata" },
  "jobs.result": { zh: "结果", en: "Result" },
  "jobs.error": { zh: "错误", en: "Error" },
  "jobs.metadata": { zh: "元数据", en: "Metadata" },
  "jobs.cancel": { zh: "取消任务", en: "Cancel job" },
  "jobs.cancelling": { zh: "取消中...", en: "Cancelling..." },
  "jobs.empty": {
    zh: "没有符合当前筛选条件的任务。",
    en: "No jobs match the current filters.",
  },
  "jobs.loadError": {
    zh: "任务历史加载失败。",
    en: "Unable to load job history.",
  },
  "jobs.cancelError": { zh: "任务取消失败。", en: "Unable to cancel the job." },
  "jobs.cancelSuccess": {
    zh: "任务取消请求已提交。",
    en: "Job cancellation requested.",
  },
  "jobs.cancelConfirm": {
    zh: "确定要取消这个任务吗？",
    en: "Cancel this job?",
  },
  "jobs.type.genomeUpload": { zh: "基因组上传", en: "Genome upload" },
  "jobs.type.specificityCheck": { zh: "特异性检查", en: "Specificity check" },
  "jobs.type.batchDesign": { zh: "批量设计", en: "Batch design" },
  "jobs.type.promoterDesign": { zh: "启动子设计", en: "Promoter design" },
  "jobs.type.export": { zh: "结果导出", en: "Result export" },
  "jobs.unknownType": { zh: "未知类型", en: "Unknown type" },
  "jobs.type.primerDesign": { zh: "引物设计", en: "Primer design" },
  "jobs.type.genomeResourceInstall": {
    zh: "参考资源安装",
    en: "Reference resource install",
  },
  "jobs.type.genomeScanCds": { zh: "CDS 扫描", en: "CDS scan" },
  "jobs.type.annotationUpload": { zh: "注释上传", en: "Annotation upload" },
  "jobs.summary": { zh: "摘要", en: "Summary" },
  "jobs.noSummary": { zh: "暂无摘要。", en: "No summary available." },
  "jobs.pairCount": { zh: "引物对", en: "Primer pairs" },
  "jobs.rowCount": { zh: "记录数", en: "Rows" },
  "jobs.itemCount": { zh: "项目数", en: "Items" },
  "jobs.reportCount": { zh: "报告数", en: "Reports" },
  "jobs.resultCount": { zh: "结果数", en: "Results" },
  "jobs.started": { zh: "开始时间", en: "Started" },
  "jobs.duration": { zh: "耗时", en: "Duration" },
  "jobs.durationSeconds": { zh: "{count} 秒", en: "{count} sec" },
  "jobs.durationMinutes": { zh: "{count} 分钟", en: "{count} min" },
  "jobs.durationMinutesSeconds": {
    zh: "{minutes} 分 {seconds} 秒",
    en: "{minutes} min {seconds} sec",
  },
  "jobs.hideDetails": { zh: "收起详情", en: "Hide details" },
  "jobs.showDetailsFor": {
    zh: "查看 {label} 的详情",
    en: "Show details for {label}",
  },
  "jobs.hideDetailsFor": {
    zh: "收起 {label} 的详情",
    en: "Hide details for {label}",
  },
  "jobs.loadingDetails": { zh: "正在加载详细信息…", en: "Loading details…" },
  "jobs.loadDetailsError": {
    zh: "无法加载任务详细信息。",
    en: "Unable to load job details.",
  },
  "jobs.rawDetails": { zh: "原始详细数据", en: "Raw details" },
  "jobs.copyRawData": { zh: "复制原始数据", en: "Copy raw data" },
  "jobs.copyJobId": { zh: "复制任务 ID", en: "Copy job ID" },
  "jobs.rawDataTruncated": {
    zh: "为节省内存，此处仅显示原始数据的前 12,000 个字符。",
    en: "Only the first 12,000 characters are shown here to conserve memory.",
  },
  "jobs.clearFilters": { zh: "清除筛选", en: "Clear filters" },

  // Errors
  "error.network": {
    zh: "网络错误，请检查连接。",
    en: "Network error. Check your connection.",
  },
  "error.unknown": { zh: "发生未知错误。", en: "An unknown error occurred." },
  "error.invalidSequence": {
    zh: "请先输入有效 DNA 序列。",
    en: "Please enter a valid DNA sequence first.",
  },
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
  "theme.palette": { zh: "调色盘", en: "Color palette" },
  "theme.accentTitle": { zh: "主题颜色", en: "Accent color" },
  "theme.presets": { zh: "预设颜色", en: "Preset colors" },
  "theme.custom": { zh: "自定义 HEX 颜色", en: "Custom HEX color" },
  "theme.pickColor": { zh: "选择主题颜色", en: "Pick accent color" },
  "theme.invalidColor": {
    zh: "请输入有效的 HEX 颜色，例如 #0F766E",
    en: "Enter a valid HEX color such as #0F766E",
  },
  "theme.contrastHint": {
    zh: "自动调整明暗以保持文字清晰；不会修改成功、警告或错误颜色。",
    en: "Brightness adjusts for legibility; status colors remain unchanged.",
  },
  "theme.reset": { zh: "恢复默认主题色", en: "Restore default accent" },
  "theme.preset.teal": { zh: "青绿", en: "Teal" },
  "theme.preset.blue": { zh: "蓝色", en: "Blue" },
  "theme.preset.indigo": { zh: "靛蓝", en: "Indigo" },
  "theme.preset.violet": { zh: "紫色", en: "Violet" },
  "theme.preset.rose": { zh: "玫红", en: "Rose" },
  "theme.preset.amber": { zh: "琥珀色", en: "Amber" },
  "language.switch": { zh: "Switch to English", en: "切换到中文" },

  // Common form
  "form.min": { zh: "最小", en: "Min" },
  "form.opt": { zh: "最优", en: "Opt" },
  "form.max": { zh: "最大", en: "Max" },

  // Engine / status bar
  "software.available": { zh: "可用", en: "available" },
  "software.checking": { zh: "检查中", en: "checking" },
  "software.unavailable": { zh: "不可用", en: "unavailable" },

  // Primer design page
  "design.title": { zh: "引物设计（单）", en: "Primer Design (Single)" },
  "design.runDesign": { zh: "设计引物", en: "Design Primers" },
  "design.designing": { zh: "设计中...", en: "Designing..." },
  // 提交按钮被禁用时必须说明原因：静默禁用是典型的"用户不知道该做什么"。
  "design.runDisabledHint": {
    zh: "请先在左侧粘贴或载入一条 DNA 序列（只允许 A/C/G/T/N），序列有效后本按钮才可点击。",
    en: "Paste or load a DNA sequence on the left first (A/C/G/T/N only); this button becomes clickable once the sequence is valid.",
  },
  "design.designingHint": {
    zh: "Primer3 正在生成候选引物并进行质量评估，请勿重复提交。",
    en: "Primer3 is generating and evaluating candidate primers. Please do not submit again.",
  },
  "design.designProgressLabel": {
    zh: "引物设计进度",
    en: "Primer design progress",
  },
  "design.sequenceLabel": { zh: "模板序列", en: "Template Sequence" },
  "design.loadExampleSequence": {
    zh: "载入示例序列",
    en: "Load example sequence",
  },
  "design.saveAsTemplate": { zh: "保存为模板", en: "Save as template" },
  "design.sequenceValid": { zh: "序列有效", en: "Valid sequence" },
  "design.sequenceInvalid": {
    zh: "序列无效：仅允许 A、C、G、T、N；原始文本未被修改",
    en: "Invalid sequence: only A, C, G, T, N are allowed; the original text was not modified",
  },
  "design.invalidSequence": {
    zh: "序列包含不支持的碱基",
    en: "Sequence contains unsupported bases",
  },
  "design.taskMode": { zh: "任务模式", en: "Task mode" },
  "design.task.generic": { zh: "通用设计", en: "Generic design" },
  "design.task.pickPcr": { zh: "PCR 引物对", en: "Pick PCR primers" },
  "design.task.pickProbe": { zh: "PCR 引物 + 探针", en: "PCR primers + probe" },
  "design.task.leftOnly": { zh: "仅正向引物", en: "Left primer only" },
  "design.task.rightOnly": { zh: "仅反向引物", en: "Right primer only" },
  "design.task.probeOnly": { zh: "仅探针", en: "Probe only" },
  "design.task.check": { zh: "检查已有引物", en: "Check existing primers" },
  "design.primerType": { zh: "引物类型", en: "Primer type" },
  "design.primerType.pair": {
    zh: "正反向引物对",
    en: "Forward + reverse pair",
  },
  "design.primerType.left": { zh: "仅正向引物", en: "Forward only" },
  "design.primerType.right": { zh: "仅反向引物", en: "Reverse only" },
  "design.primerType.probe": {
    zh: "引物对 + 内部探针",
    en: "Pair + internal probe",
  },
  "design.basicParams": { zh: "基本参数", en: "Basic Parameters" },
  "design.advancedParams": { zh: "高级参数", en: "Advanced Parameters" },
  "design.advancedParamsActive": {
    zh: "已填 {count} 项",
    en: "{count} active",
  },
  "design.advancedParamsActiveNames": {
    zh: "已填 {count} 项：{names}",
    en: "{count} active: {names}",
  },
  "design.advancedParamsError": {
    zh: "高级参数有 {count} 处错误",
    en: "{count} advanced parameter error(s)",
  },
  "design.productSize": {
    zh: "产物长度范围 (bp)",
    en: "Product size range (bp)",
  },
  "design.productSizeHint": {
    zh: "设置扩增产物最小值–最大值；最大值支持到 1,000,000 bp。",
    en: "Set the amplicon minimum–maximum; the maximum supports up to 1,000,000 bp.",
  },
  "design.primerSize": { zh: "引物长度 (nt)", en: "Primer length (nt)" },
  "design.primerTm": { zh: "引物 Tm (°C)", en: "Primer Tm (°C)" },
  "design.primerGc": { zh: "GC 含量 (%)", en: "GC content (%)" },
  "design.numReturn": {
    zh: "返回最佳引物对数",
    en: "Top primer pairs to return",
  },
  "design.numReturnHint": {
    zh: "系统会生成并验证所选数量的 100 倍候选，再输出综合评分最高的结果。",
    en: "The service generates and validates 100x this count, then returns the highest-scoring pairs.",
  },
  "design.autoOptimize": { zh: "自动优化", en: "Auto-optimize" },
  "design.autoOptimizeHint": {
    zh: "若未找到引物，自动放宽参数重试",
    en: "If no primers found, auto-relax constraints and retry",
  },
  "design.boundaryProtection": { zh: "边界保护", en: "Boundary protection" },
  "design.boundaryProtectionHint": {
    zh: "限制引物在目标区域两侧窗口内",
    en: "Restrict primers to windows flanking the target",
  },
  "design.terminalGc": { zh: "偏好引物端部 C/G", en: "Prefer terminal C/G" },
  "design.terminalGcHint": {
    zh: "按评分优先选择每条引物 5′ 和 3′ 端为 C/G 的候选，不会硬性过滤。",
    en: "Rank candidates with C/G at both 5′ and 3′ termini; this is a soft preference, not a hard filter.",
  },
  "design.includedRegions": {
    zh: "包含区域 (start-end，多个用;分隔)",
    en: "Included regions (start-end; semicolons for multiple)",
  },
  "design.singleIncludedRegion": {
    zh: "包含区域仅支持一个区间；多个目标或排除区域请填写对应字段。",
    en: "Use one included interval; enter multiple target or excluded intervals in their respective fields.",
  },
  "design.targetRegions": {
    zh: "目标区域 (start-end，多个用;分隔)",
    en: "Target regions (start-end; semicolons for multiple)",
  },
  "design.excludedRegions": {
    zh: "排除区域 (start-end，多个用;分隔)",
    en: "Excluded regions (start-end; semicolons for multiple)",
  },
  "design.includedRegionsExample": {
    zh: "例如 0-500；800-920",
    en: "e.g. 0-500; 800-920",
  },
  "design.targetRegionsExample": { zh: "例如 240-270", en: "e.g. 240-270" },
  "design.excludedRegionsExample": {
    zh: "例如 300-320；900-940",
    en: "e.g. 300-320; 900-940",
  },
  "design.coordinateHint": {
    zh: "区间相对当前输入序列，使用 0-based 半开坐标：写 100-250 表示 [100,250)，包含 100 不包含 250。多个区间用分号分隔。旧的 start,length 写法（100,150 表示 [100,250)）仍然可用，但容易与上式混淆，建议改用 start-end。",
    en: "Intervals are relative to the current template and use 0-based half-open coordinates: 100-250 means [100,250), including 100 and excluding 250. Separate intervals with semicolons. The older start,length form (100,150 means [100,250)) still works but is easy to confuse with the above, so prefer start-end.",
  },
  "design.regionInputError": {
    zh: "区间格式无效。请用 start-end（如 300-320），多个区间用分号分隔；坐标从当前序列的 0 开始，且起点必须小于终点。",
    en: "Invalid interval. Use start-end (for example 300-320) and separate intervals with semicolons. Coordinates start at 0 in the current template, and the start must be smaller than the end.",
  },
  "design.regionOutOfBounds": {
    zh: "区间超出当前序列范围（{length} bp）。请使用从 0 开始且不超过序列长度的坐标。",
    en: "The interval exceeds the current template ({length} bp). Use coordinates starting at 0 and ending within the sequence length.",
  },
  "design.regionInputPreview": {
    zh: "按半开区间解释：{ranges}",
    en: "Interpreted as half-open intervals: {ranges}",
  },
  "design.regionGuideTitle": {
    zh: "三个区域的含义",
    en: "What the three regions mean",
  },
  "design.regionGuideSummary": {
    zh: "展开查看区域用途与坐标规则",
    en: "Expand for region roles and coordinate rules",
  },
  "design.includedRegionMeaning": {
    zh: "包含区域：允许放置引物的窗口；未填写时默认使用整个模板。",
    en: "Included: the window where primers may be placed; blank means the whole template.",
  },
  "design.targetRegionMeaning": {
    zh: "目标区域：希望扩增或覆盖的序列，通常让引物位于它的两侧。",
    en: "Target: the sequence to amplify or cover; primers usually flank it.",
  },
  "design.excludedRegionMeaning": {
    zh: "排除区域：禁止放置引物的区段，例如重复序列、变异热点或不希望覆盖的区域。",
    en: "Excluded: sequence where primers must not be placed, such as repeats, variant hotspots, or unwanted regions.",
  },
  "design.explainResults": {
    zh: "保留淘汰原因",
    en: "Keep rejection explanations",
  },
  "design.screenSpecificity": {
    zh: "设计后检查特异性",
    en: "Check specificity after design",
  },
  "design.screenSpecificityHint": {
    zh: "开启后：已选择已索引参考基因组时，设计会在后台运行 BLAST 全基因组验证并按结果筛选引物；未选择参考时执行模板级检查。关闭时不会运行任何全基因组筛查，结果标记为未筛查。",
    en: "When enabled: with an indexed reference genome selected, design runs a genome-wide BLAST check in the background and filters primers by its result; without a reference it runs a template-level check. When disabled no genome-wide screening runs and the result stays marked as not screened.",
  },
  "design.autoBlastHint": {
    zh: "已选择索引基因组：开启“设计后检查特异性”后，设计完成才会在后台运行 BLAST 全基因组验证并按结果筛选引物。",
    en: 'Indexed genome selected: enable "Check specificity after design" to run the genome-wide BLAST check after design and filter primers by its result.',
  },
  "design.screeningPolicy": {
    zh: "特异性预筛策略",
    en: "Specificity prefilter policy",
  },
  "design.screeningPolicyHint": {
    zh: "先按 Primer3 与综合质量筛除弱候选，再进行全基因组 BLAST；数值越严格，筛查负载越低但可能保留更少候选。",
    en: "Weak candidates are removed by Primer3 and composite quality before genome-wide BLAST; stricter values reduce screening load but may leave fewer candidates.",
  },
  "design.minPrimer3ScreenScore": {
    zh: "最低 Primer3 分数",
    en: "Minimum Primer3 score",
  },
  "design.minValidationScreenScore": {
    zh: "最低综合验证分数",
    en: "Minimum validation score",
  },
  "design.specificityCandidateMultiplier": {
    zh: "每个结果的筛查倍数",
    en: "Candidates per requested pair",
  },
  "design.specificityCandidateCap": {
    zh: "筛查候选上限",
    en: "Screening candidate cap",
  },
  "design.maxMismatches": {
    zh: "特异性允许序列差异数",
    en: "Allowed specificity differences",
  },
  "design.specificityGenomeStarted": {
    zh: "已提交 BLAST 全基因组特异性扫描；结果将在完成后更新。",
    en: "Genome-wide BLAST specificity scan submitted; results will update when complete.",
  },
  "design.specificityGenomeRunning": {
    zh: "正在后台使用本机 NCBI BLAST+ 扫描参考基因组。",
    en: "Scanning the reference genome in the background with local NCBI BLAST+.",
  },
  "design.specificityLocalRunning": {
    zh: "正在检查当前模板中的引物特异性，请稍候。",
    en: "Checking primer specificity against the current template. Please wait.",
  },
  "design.specificityProgressLabel": {
    zh: "特异性检查进度",
    en: "Specificity check progress",
  },
  "design.specificityQueuePosition": {
    zh: "后台任务排队位置：第 {position} 项",
    en: "Background queue position: {position}",
  },
  "design.specificityProgressUnknown": {
    zh: "任务正在启动，详细进度即将显示。",
    en: "The task is starting; detailed progress will appear shortly.",
  },
  "design.specificityGenomeFailed": {
    zh: "全基因组特异性扫描失败",
    en: "Whole-genome specificity scan failed",
  },
  "design.specificityBlastUnavailable": {
    zh: "本机 NCBI BLAST+ 不可用，请先在特异性页面检查 BLAST 状态。",
    en: "Local NCBI BLAST+ is unavailable. Check BLAST status on the Specificity page first.",
  },
  "design.specificityGenomeTitle": {
    zh: "全基因组特异性",
    en: "Whole-genome specificity",
  },
  "design.fastaFirstRecord": {
    zh: "已读取 FASTA 的第一个记录：{name}（共发现 {count} 个记录；单次设计只使用第一个）。",
    en: "Loaded the first FASTA record: {name} ({count} records found; single design uses the first).",
  },
  "localData.title": { zh: "本地数据目录", en: "Local data directory" },
  "localData.hint": {
    zh: "本机模式下导入并扫描配置目录中的基因组 FASTA、CDS/GFF/GTF/BED、引物/探针模板和表格数据。目录必须位于 PRIMER_LOCAL_DATA_ROOT 配置的根目录内。",
    en: "In local mode, import and scan configured host files such as genome FASTA, CDS/GFF/GTF/BED, primer/probe templates, and tables. The directory must be inside PRIMER_LOCAL_DATA_ROOT.",
  },
  "localData.directory": {
    zh: "本地数据目录路径",
    en: "Local data directory path",
  },
  "localData.directoryPlaceholder": {
    zh: "留空使用默认目录，或输入配置根目录下的子目录",
    en: "Leave blank for the default, or enter a subdirectory of the configured root",
  },
  "localData.scan": { zh: "读取目录", en: "Read directory" },
  "localData.scanning": { zh: "读取中...", en: "Reading..." },
  "localData.root": { zh: "当前目录", en: "Current directory" },
  "localData.empty": {
    zh: "目录中未发现支持的文件。",
    en: "No supported files found in this directory.",
  },
  "localData.kind.genome": { zh: "基因组", en: "Genome" },
  "localData.kind.cds-reference": { zh: "CDS/注释", en: "CDS/annotation" },
  "localData.kind.primer-template": {
    zh: "引物/探针模板",
    en: "Primer/probe template",
  },
  "localData.kind.table": { zh: "表格", en: "Table" },
  "localData.kind.other": { zh: "其他", en: "Other" },

  "design.noSequence": {
    zh: "请先输入或准备 DNA 序列。",
    en: "Please enter or prepare a DNA sequence first.",
  },
  "design.noPrimers": {
    zh: "未找到符合条件的引物。请尝试放宽参数或启用自动优化。",
    en: "No primers found satisfying the constraints. Try relaxing parameters or enabling auto-optimize.",
  },
  "design.resultsTitle": { zh: "设计结果", en: "Design Results" },
  "design.positionMap": {
    zh: "引物位置与扩增示意",
    en: "Primer position and amplicon map",
  },
  "design.positionMapHint": {
    zh: "模板相对位置使用 0-based 坐标；反向引物按其结合区间显示，横线表示扩增产物。",
    en: "Template-relative positions use 0-based coordinates; the reverse primer is shown at its binding interval and the long line is the amplicon.",
  },
  "design.mapPrimer": { zh: "引物/产物", en: "Primer/amplicon" },
  "design.mapCds": { zh: "CDS/注释", en: "CDS/annotation" },
  "design.mapNoCds": {
    zh: "当前染色体/区域暂无 CDS 或注释",
    en: "No CDS or annotation for this chromosome/region",
  },
  "design.mapIncluded": { zh: "包含区域", en: "Included" },
  "design.mapTarget": { zh: "目标区域", en: "Target" },
  "design.mapExcluded": { zh: "排除区域", en: "Excluded" },
  "design.contextTitle": { zh: "基因组上下文", en: "Gene context" },
  "design.contextLegend": { zh: "图例", en: "Legend" },
  "design.showRepeatTrack": { zh: "显示重复序列", en: "Show repeats" },
  "design.hideRepeatTrack": { zh: "隐藏重复序列", en: "Hide repeats" },
  "design.contextLegendRepeat": { zh: "TE / 重复序列", en: "TE / repeat" },
  "design.contextRepeatFeatureLabel": {
    zh: "TE / 重复序列：{feature}",
    en: "TE / repeat: {feature}",
  },
  "design.contextRepeatSummary": {
    zh: "当前窗口显示 {count} 条 TE / 重复序列；前 {focusable} 条可通过键盘聚焦，其余可用指针查看。",
    en: "{count} TE / repeat annotations are shown in this window; the first {focusable} are keyboard-focusable and the remainder support pointer inspection.",
  },
  "design.contextRepeatTruncated": {
    zh: "该窗口 TE / 重复序列注释分页显示；当前页之外的记录不在图内。",
    en: "TE / repeat annotations in this window are paged; records outside the current page are not on the map.",
  },
  "design.contextRepeatPageSummary": {
    zh: "TE / 重复序列：第 {page} / {pages} 页 · 本页 {loaded} 条 · 窗口共 {total} 条",
    en: "TE / repeats: page {page} of {pages} · {loaded} on this page · {total} in this window",
  },
  "design.contextRepeatPagePrev": {
    zh: "上一页 TE / 重复序列",
    en: "Previous TE / repeat page",
  },
  "design.contextRepeatPageNext": {
    zh: "下一页 TE / 重复序列",
    en: "Next TE / repeat page",
  },
  "design.contextFeaturesTruncated": {
    zh: "该窗口基因注释分页显示；当前页之外的注释不在图内。",
    en: "Gene annotations in this window are paged; annotations outside the current page are not on the map.",
  },
  "design.contextFeaturePageSummary": {
    zh: "第 {page} / {pages} 页 · 本页 {loaded} 条注释（另含 {ancestors} 条祖先记录）· 窗口共 {total} 条",
    en: "Page {page} of {pages} · {loaded} annotations on this page (plus {ancestors} ancestor records) · {total} in this window",
  },
  "design.contextFeaturePagePrev": {
    zh: "上一页注释",
    en: "Previous annotation page",
  },
  "design.contextFeaturePageNext": {
    zh: "下一页注释",
    en: "Next annotation page",
  },
  "design.contextFeaturePageSize": { zh: "每页条数", en: "Records per page" },
  "design.contextFeaturePageSizeOption": { zh: "{size} 条", en: "{size}" },
  "design.contextFeatureType": { zh: "注释类型", en: "Annotation type" },
  "design.contextFeatureTypeAll": { zh: "全部", en: "All" },
  "design.contextFeatureTypeFiltered": {
    zh: "仅显示 {type}",
    en: "Showing {type} only",
  },
  "design.contextFeatureTypeUnavailable": {
    zh: "类型目录不可用，未列出类型筛选：{note}",
    en: "The type catalog is unavailable, so no type list is offered: {note}",
  },
  // The chip carries the fact; the sentence it stands for stays in the tooltip,
  // because an operator reading it is looking at one genome, not scanning a bar.
  "design.contextFeatureTypeUnavailableShort": {
    zh: "类型筛选不可用",
    en: "Type filter unavailable",
  },
  "design.contextAnnotationSelectionOffPage": {
    zh: "所选注释不在当前页（第 {page} / {pages} 页）：{id}",
    en: "The selected annotation is not on this page (page {page} of {pages}): {id}",
  },
  "design.contextAnnotationSelectionClear": {
    zh: "清除所选注释",
    en: "Clear selected annotation",
  },
  "design.contextFeatureParentsUnresolved": {
    zh: "本页注释的父记录未能在注释中解析：{parents}",
    en: "Parent records for this page could not be resolved from the annotation: {parents}",
  },
  "design.contextExportCurrentView": {
    zh: "导出仅含当前页视图",
    en: "Export contains the current page view only",
  },
  "design.contextLegendFivePrimeUtr": { zh: "5′UTR", en: "5′UTR" },
  "design.contextLegendCds": { zh: "CDS", en: "CDS" },
  "design.contextLegendExon": { zh: "外显子", en: "Exon" },
  "design.contextLegendThreePrimeUtr": { zh: "3′UTR", en: "3′UTR" },
  "design.contextLegendDesign": { zh: "设计区间", en: "Design range" },
  "design.contextLegendAmplicon": { zh: "扩增产物", en: "Amplicon" },
  "design.contextHint": {
    zh: "上方 {size} bp 基因组窗口仅用于定位示意；每个基因显示一条优先转录本，完整长度与窗口截断状态会标注在图中。下方引物详情可单独放大。",
    en: "The upper {size} bp genomic window is an overview; one priority transcript per gene is shown with its full span and any window clipping. Zoom the primer detail below independently.",
  },
  "design.contextLoading": {
    zh: "正在读取基因组上下文...",
    en: "Loading genomic context...",
  },
  "design.contextNeedsCoordinate": {
    zh: "选择参考基因组和染色体坐标后显示基因组上下文",
    en: "Select a reference genome and chromosome coordinate to show genomic context",
  },
  "design.contextWindow": { zh: "窗口长度", en: "Window" },
  "design.contextWindowSelect": { zh: "图谱窗口", en: "Genome context window" },
  "design.contextWindowOption": { zh: "{size} kb", en: "{size} kb" },
  "design.contextCoordinate": { zh: "参考区间", en: "Reference interval" },
  "design.contextTarget": { zh: "目标位点", en: "Target locus" },
  "design.contextTargetShort": { zh: "靶标 {pos}", en: "Target {pos}" },
  "design.contextActiveAnnotation": { zh: "目标注释", en: "Target annotation" },
  "design.contextClippedShort": { zh: "窗口已截断", en: "clipped" },
  "design.contextSequence": { zh: "参考序列", en: "Reference sequence" },
  "design.contextGene": { zh: "基因", en: "Gene" },
  "design.contextMrna": { zh: "mRNA / 转录本", en: "mRNA / transcript" },
  "design.contextAnnotation": { zh: "基因注释", en: "Gene annotation" },
  "design.contextAnnotationField": {
    zh: "{label}：{value}",
    en: "{label}: {value}",
  },
  "design.contextAnnotationFeatureType": { zh: "要素类型", en: "Feature type" },
  "design.contextAnnotationStrand": { zh: "链方向", en: "Strand" },
  "design.contextAnnotationPhase": {
    zh: "阅读框 phase",
    en: "Reading-frame phase",
  },
  "design.contextAnnotationScore": { zh: "注释得分", en: "Annotation score" },
  "design.contextAnnotationGene": { zh: "基因", en: "Gene" },
  "design.contextAnnotationTranscript": { zh: "转录本", en: "Transcript" },
  "design.contextAnnotationProtein": { zh: "蛋白", en: "Protein" },
  "design.contextAnnotationBiotype": { zh: "生物类型", en: "Biotype" },
  "design.contextAnnotationFunctionUnavailable": {
    zh: "功能描述：当前注释未提供 function、description、product 或 Note。",
    en: "Function/description: this annotation does not provide function, description, product, or Note.",
  },
  "design.contextAnnotationFunctionUnknown": {
    zh: "功能描述：父级注释未完整载入，无法判断是否提供。",
    en: "Function/description: parent annotation is incomplete, so availability cannot be determined.",
  },
  "design.contextAnnotationParentUnavailable": {
    zh: "父级注释未在当前窗口中载入：{parent}",
    en: "Parent annotation is not loaded in this window: {parent}",
  },
  "design.contextAnnotationAttributes": {
    zh: "GFF/GTF 属性",
    en: "GFF/GTF attributes",
  },
  "design.contextCloseDetails": {
    zh: "关闭注释详情",
    en: "Close annotation details",
  },
  "design.contextAnnotationProvenance": {
    zh: "{source} · {attribute}",
    en: "{source} · {attribute}",
  },
  "design.contextAnnotationCustom": {
    zh: "自定义注释",
    en: "Custom annotation",
  },
  "design.contextAnnotationCustomAttribute": {
    zh: "属性（{attribute}）",
    en: "Attribute ({attribute})",
  },
  "design.contextAnnotationAttributeId": { zh: "ID", en: "ID" },
  "design.contextAnnotationAttributeParent": { zh: "父级", en: "Parent" },
  "design.contextAnnotationAttributeName": { zh: "名称", en: "Name" },
  "design.contextAnnotationAttributeAlias": { zh: "别名", en: "Alias" },
  "design.contextAnnotationAttributeGene": { zh: "基因", en: "Gene" },
  "design.contextAnnotationAttributeGeneId": { zh: "基因 ID", en: "Gene ID" },
  "design.contextAnnotationAttributeTranscriptId": {
    zh: "转录本 ID",
    en: "Transcript ID",
  },
  "design.contextAnnotationAttributeTranslation": {
    zh: "翻译（translation）",
    en: "Translation",
  },
  "design.contextAnnotationAttributePhase": {
    zh: "相位（phase）",
    en: "Phase",
  },
  "design.contextAnnotationAttributeProteinId": {
    zh: "蛋白 ID",
    en: "Protein ID",
  },
  "design.contextAnnotationAttributeBiotype": { zh: "生物类型", en: "Biotype" },
  "design.contextAnnotationAttributeDescription": {
    zh: "功能描述",
    en: "Description",
  },
  "design.contextAnnotationAttributeProduct": { zh: "产物", en: "Product" },
  "design.contextAnnotationAttributeFunction": { zh: "功能", en: "Function" },
  "design.contextAnnotationAttributeNote": { zh: "注释", en: "Note" },
  "design.contextAnnotationAttributeDbxref": {
    zh: "数据库交叉引用",
    en: "Database cross-reference",
  },
  "design.contextAnnotationAttributeOntology": {
    zh: "本体术语",
    en: "Ontology term",
  },
  "design.contextAnnotationAttributeCanonical": {
    zh: "主转录本",
    en: "Canonical transcript",
  },
  "design.contextAnnotationAttributeClassification": {
    zh: "分类",
    en: "Classification",
  },
  "design.contextAnnotationAttributeRepeatClass": {
    zh: "重复序列类别",
    en: "Repeat class",
  },
  "design.contextAnnotationAttributeRepeatFamily": {
    zh: "重复序列家族",
    en: "Repeat family",
  },
  "design.contextAnnotationLoading": {
    zh: "正在加载基因注释...",
    en: "Loading gene annotations...",
  },
  "design.contextAnnotationMissing": {
    zh: "窗口内暂无注释。",
    en: "No annotation in the window.",
  },
  "design.contextRepeatLoading": {
    zh: "正在加载重复注释...",
    en: "Loading repeat annotations...",
  },
  "design.contextRepeatError": {
    zh: "重复注释加载失败",
    en: "Repeat annotation failed to load",
  },
  "design.contextAnnotationError": {
    zh: "基因注释加载失败",
    en: "Gene annotation failed to load",
  },
  "design.contextNoFeatureNames": {
    zh: "未提供 feature 名称",
    en: "Feature names unavailable",
  },
  "design.contextPrimerTrack": {
    zh: "引物与扩增产物",
    en: "Primers & amplicons",
  },
  "design.contextFivePrimeUtr": { zh: "5′UTR", en: "5′UTR" },
  "design.contextThreePrimeUtr": { zh: "3′UTR", en: "3′UTR" },
  "design.contextProtein": { zh: "蛋白 / 多肽", en: "Protein / peptide" },
  "design.contextCds": { zh: "CDS", en: "CDS" },
  "design.contextExon": { zh: "外显子", en: "Exon" },
  "design.contextExportSvg": { zh: "导出 SVG", en: "Export SVG" },
  "design.contextExportFailed": { zh: "导出失败", en: "Export failed" },
  "design.contextZoom": { zh: "图谱缩放", en: "Map zoom" },
  "design.contextZoomOut": { zh: "缩小图谱", en: "Zoom out map" },
  "design.contextZoomIn": { zh: "放大图谱", en: "Zoom in map" },
  "design.contextZoomReset": { zh: "重置缩放", en: "Reset zoom" },
  "design.bowtieOnTarget": { zh: "目标产物", en: "On-target" },
  "design.bowtieOffTarget": { zh: "非目标产物", en: "Off-target" },
  "design.bowtieTargetStatus": { zh: "目标状态", en: "Target status" },
  "design.bowtieStatusOnTarget": { zh: "目标位置", en: "On target" },
  "design.bowtieStatusMixed": { zh: "含非目标", en: "Has off-targets" },
  "design.bowtieStatusOffTarget": { zh: "仅非目标", en: "Off-target only" },
  "design.bowtieStatusNoTarget": {
    zh: "未找到目标",
    en: "Expected target not found",
  },
  "design.bowtieStatusSizeMatch": { zh: "大小匹配", en: "Expected size match" },
  "design.bowtieStatusSizeMissing": {
    zh: "大小未匹配",
    en: "Expected size not found",
  },
  "design.bowtieStatusUnclassified": { zh: "未分类", en: "Unclassified" },
  "design.bowtieThreePrimeSeed": {
    zh: "3′ seed 非特异性差异",
    en: "3′ seed non-specific differences",
  },
  "design.primerEvidence": {
    zh: "引物匹配与特异性证据",
    en: "Primer matching and specificity evidence",
  },
  "design.mismatchEvidence": {
    zh: "模板错配证据",
    en: "Template mismatch evidence",
  },
  "design.templateMismatchRate": {
    zh: "模板错配率",
    en: "Template mismatch rate",
  },
  "design.forwardMismatchRate": {
    zh: "正向引物错配率",
    en: "Forward mismatch rate",
  },
  "design.reverseMismatchRate": {
    zh: "反向引物错配率",
    en: "Reverse mismatch rate",
  },
  "design.internalMismatchRate": {
    zh: "探针错配率",
    en: "Probe mismatch rate",
  },
  "design.notScreenedShort": { zh: "未筛查", en: "Not screened" },
  "design.bowtiePrimerHits": {
    zh: "引物命中（正向 / 反向）",
    en: "Primer hits (forward / reverse)",
  },
  "design.blastHitDetails": {
    zh: "查看 BLAST 命中详情",
    en: "Show BLAST hit details",
  },
  "design.blastHitsTruncated": {
    zh: "命中数已达筛查上限，实际可能更多。",
    en: "Hit count reached the screening cap; more may exist.",
  },
  "design.contextRegionTrack": { zh: "设计区间", en: "Design ranges" },
  "design.contextPrimerUnavailable": {
    zh: "当前引物坐标不在此窗口内；请确认设计序列与参考区间一致。",
    en: "Primer coordinates fall outside this window; confirm that the design sequence matches the reference interval.",
  },
  "design.contextHoverHint": {
    zh: "悬停或聚焦轨道查看功能/属性、完整长度、窗口与基因组坐标；点击可固定并滚动查看详情，再次点击关闭。",
    en: "Hover or focus a track for function/attributes, full span, window and genomic coordinates; click to pin and scroll the details, then click again to close.",
  },
  "design.contextHoverPrimer": {
    zh: "引物对 #{rank}",
    en: "Primer pair #{rank}",
  },
  "design.contextHoverRange": {
    zh: "窗口相对坐标：{range}",
    en: "Window-relative coordinates: {range}",
  },
  "design.contextHoverGenomicRange": {
    zh: "基因组区间：{range}",
    en: "Genomic range: {range}",
  },
  "design.contextHoverLength": { zh: "长度：{length}", en: "Span: {length}" },
  "design.contextHoverVisibleLength": {
    zh: "窗口内显示：{length}",
    en: "Visible in this window: {length}",
  },
  "design.contextHoverClipped": {
    zh: "该注释延伸至当前窗口外。",
    en: "Annotation extends outside this window.",
  },
  "design.contextHoverSource": {
    zh: "注释来源：{source}",
    en: "Annotation source: {source}",
  },
  "design.contextHoverBinding": {
    zh: "结合区间：F {left}；R {right}",
    en: "Binding ranges: F {left}; R {right}",
  },
  "design.contextHoverTarget": {
    zh: "目标位点：{coordinate}",
    en: "Target locus: {coordinate}",
  },
  "design.contextHoverProduct": {
    zh: "扩增产物：{size} bp",
    en: "Amplicon: {size} bp",
  },
  "design.contextHoverValidation": {
    zh: "多因素评分：{score}",
    en: "Validation score: {score}",
  },
  "design.contextHoverSequence": {
    zh: "F：{left}；R：{right}",
    en: "F: {left}; R: {right}",
  },
  "design.noCandidate": { zh: "无候选", en: "No candidate" },
  "design.candidateProduct": { zh: "产物 {size} bp", en: "Product {size} bp" },
  "design.candidateLengthConflict": {
    zh: "长度冲突 报告{reported}/几何{computed}",
    en: "Length conflict: reported {reported} / geometry {computed}",
  },
  "design.contextLegendGeneRange": { zh: "基因范围", en: "Gene range" },
  "design.candidateSummaryList": { zh: "候选摘要", en: "Candidate summaries" },
  "design.candidateTm": {
    zh: "Tm F/R {left}/{right}°C",
    en: "Tm F/R {left}/{right} °C",
  },
  "design.expandDetails": { zh: "展开详情", en: "Expand details" },
  "design.collapseDetails": { zh: "收起详情", en: "Collapse details" },
  "design.copySequence": { zh: "复制序列", en: "Copy sequence" },
  "design.candidateBindingRange": {
    zh: "结合位置 F {left} · R {right}",
    en: "Binding F {left} · R {right}",
  },
  "design.offTargetTable": { zh: "非特异性命中", en: "Off-target hits" },
  "design.offTargetColSide": { zh: "端", en: "Side" },
  "design.offTargetColSite": { zh: "参考", en: "Reference" },
  "design.offTargetColRange": { zh: "区间", en: "Range" },
  "design.offTargetColMismatch": { zh: "错配/缺口", en: "Mismatch/gap" },
  "design.moreOffTargetHits": {
    zh: "另有 {count} 条命中未列出",
    en: "{count} more hit(s) not shown",
  },
  "design.moreCandidates": {
    zh: "另有 {count} 个候选未显示",
    en: "{count} more candidate(s) not shown",
  },
  "design.screen.off_target_products": {
    zh: "发现 {count} 个潜在脱靶产物。",
    en: "Found {count} potential off-target amplicon(s).",
  },
  "design.screen.single_side_hits": {
    zh: "单引物额外命中 F {left} / R {right}（尚未形成产物级结论）。",
    en: "Extra single-primer hits F {left} / R {right} (no amplicon-level conclusion yet).",
  },
  "design.screen.no_products_in_scope": {
    zh: "当前筛查范围内未发现潜在脱靶产物。",
    en: "No potential off-target amplicon within the screened scope.",
  },
  "design.screen.not_screened": {
    zh: "尚未取得完整的 BLAST 特异性证据。",
    en: "Complete BLAST specificity evidence is not available.",
  },
  "design.screen.auxiliary_only": {
    zh: "仅有 Bowtie 辅助证据；BLAST 特异性尚未确认。",
    en: "Bowtie evidence only; BLAST specificity is not verified.",
  },
  "design.screen.local_only": {
    zh: "仅完成模板检查，未筛查参考基因组。",
    en: "Local-template check only; no reference-genome screening.",
  },
  "design.screen.incomplete": {
    zh: "BLAST 证据不完整，不能确认无脱靶。",
    en: "Incomplete BLAST evidence; absence of off-targets cannot be confirmed.",
  },
  "design.resultsWhileScreening": {
    zh: "候选已生成，全基因组特异性筛查尚未完成",
    en: "Candidates ready; genome-wide screening pending",
  },
  "design.resultsWhileScreeningHint": {
    zh: "当前仅为设计候选，尚非验证通过的引物。可以查看序列和计算指标；BLAST 完成后更新排名。",
    en: "These are design candidates, not verified primers. Sequence and computed metrics remain visible; ranking updates after BLAST.",
  },
  "design.screen.running": {
    zh: "特异性检查中。",
    en: "Specificity screening in progress.",
  },
  "design.screen.failed": {
    zh: "特异性筛查失败或工具不可用：{engines}。",
    en: "Specificity screening failed or engine unavailable: {engines}.",
  },
  "design.screen.truncatedSuffix": {
    zh: "（结果被截断，可能不完整）",
    en: " (results truncated; may be incomplete)",
  },
  "design.nearbyGenes": {
    zh: "邻近基因与其他转录本",
    en: "Nearby genes & transcripts",
  },
  "design.transcriptListCounts": {
    zh: "已载入转录本 {shown}/{total}",
    en: "Loaded transcripts {shown}/{total}",
  },
  "design.loadMoreTranscripts": {
    zh: "加载更多转录本",
    en: "Load more transcripts",
  },
  "design.geneListCounts": {
    zh: "已载入基因 {shown}/{total}",
    en: "Loaded genes {shown}/{total}",
  },
  "design.loadMoreGenes": { zh: "加载更多基因", en: "Load more genes" },
  "design.repeatSection": {
    zh: "重复序列（{count}）",
    en: "Repeat sequences ({count})",
  },
  "design.repeatRisk": { zh: "重复序列风险", en: "Repeat risk" },
  "design.noRepeatLoaded": {
    zh: "未加载重复注释",
    en: "No repeat annotation loaded",
  },
  "design.contextRepeatNotLoaded": {
    zh: "重复序列数据未加载（开启轨道或展开列表后获取）",
    en: "Repeat data not loaded (fetched when the track or list is opened)",
  },
  "design.pairsFound": {
    zh: "找到 {count} 对引物",
    en: "{count} primer pair(s) found",
  },
  "design.candidateSummary": {
    zh: "已评估 {candidate} 个候选，输出最优 {selected} 对（多因素验证）",
    en: "Evaluated {candidate} candidates; showing the best {selected} pair(s) after multi-factor validation",
  },
  "design.validationScore": { zh: "多因素评分", en: "Validation score" },
  "design.sortBy": { zh: "排序依据", en: "Sort by" },
  "design.sort.validation": {
    zh: "加权评分（高到低）",
    en: "Weighted score (high to low)",
  },
  "design.sort.penalty": {
    zh: "Primer3 Penalty（低到高）",
    en: "Primer3 penalty (low to high)",
  },
  "design.designScoreHint": {
    zh: "设计评分反映 Primer3 候选设计质量。",
    en: "Design score reflects Primer3 candidate design quality.",
  },
  "design.validationScoreHint": {
    zh: "多因素评分综合 Primer3、热力学与特异性证据；缺少特异性证据时不代表通过。",
    en: "Validation score combines Primer3, thermodynamic, and specificity evidence; missing specificity evidence does not mean pass.",
  },
  "design.penaltyHint": {
    zh: "Primer3 penalty 越低，候选越接近所选设计约束。",
    en: "Lower Primer3 penalty means the candidate more closely matches the selected design constraints.",
  },
  "design.validationAudit": { zh: "判定依据", en: "Validation evidence" },
  "design.validationNotScreened": {
    zh: "特异性证据尚未完成或不完整；该候选不会进入通过分组。",
    en: "Specificity evidence is missing or incomplete; this candidate is excluded from the pass group.",
  },
  "design.hardFailProductCount": {
    zh: "硬失败：扩增产物超过 1 个。",
    en: "Hard fail: more than one amplicon was detected.",
  },
  "design.hardFailOffTargetOnly": {
    zh: "硬失败：仅检测到非目标产物。",
    en: "Hard fail: only off-target amplicons were detected.",
  },
  "design.hardFailHighRisk": {
    zh: "硬失败：热力学风险为高。",
    en: "Hard fail: thermodynamic risk is high.",
  },
  "design.hardFailBlastNoAmplicon": {
    zh: "硬失败：全基因组 BLAST 未找到有效的目标扩增产物。",
    en: "Hard fail: whole-genome BLAST found no valid target amplicon.",
  },
  "design.hardFailBlastLowSpecificity": {
    zh: "硬失败：BLAST 特异性评分低于阈值（存在多个结合位点或非特异产物）。",
    en: "Hard fail: BLAST specificity score is below the threshold (multiple binding sites or off-target products).",
  },
  "design.hardFailBlastTruncated": {
    zh: "硬失败：命中数已达筛查上限并显示多个结合位点；证据虽截断，但不影响该判定。",
    en: "Hard fail: the site limit was already reached with multiple binding sites; the truncated evidence does not change this verdict.",
  },
  "pair.moreDetails": { zh: "更多详情", en: "More details" },
  "pair.lessDetails": { zh: "收起详情", en: "Less details" },
  "design.specificityConflict": {
    zh: "Bowtie 与 BLAST 证据不同；特异性评分以 BLAST 为准。",
    en: "Bowtie and BLAST evidence differ; the specificity score follows BLAST.",
  },
  "design.specificityReportWarning": {
    zh: "特异性报告与候选数量不一致；缺少报告的候选未检测。",
    en: "Specificity reports do not cover every candidate; unmatched candidates were not screened.",
  },
  "design.candidateRank": { zh: "候选排名", en: "Candidate rank" },
  "design.enterSequence": {
    zh: "在左侧输入序列并点击“设计引物”以查看结果。",
    en: "Enter a sequence on the left and click Design Primers to see results.",
  },

  // Primer pair display
  "pair.leftPrimer": { zh: "正向引物 (Left)", en: "Forward (Left)" },
  "pair.rightPrimer": { zh: "反向引物 (Right)", en: "Reverse (Right)" },
  "pair.internalProbe": { zh: "内部探针", en: "Internal probe" },
  "pair.penalty": { zh: "Penalty", en: "Penalty" },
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
  "pair.recommendation.recommended": { zh: "推荐", en: "Recommended" },
  "pair.recommendation.review": { zh: "需复核", en: "Review" },
  "pair.recommendation.pending": {
    zh: "待特异性验证",
    en: "Pending specificity",
  },
  "pair.recommendation.rejected": { zh: "不推荐", en: "Rejected" },
  "pair.risk.pass": { zh: "通过", en: "Pass" },
  "pair.risk.warning": { zh: "警告", en: "Warning" },
  "pair.risk.high": { zh: "高风险", en: "High risk" },
  "pair.risk.unknown": { zh: "未知", en: "Unknown" },

  // Export
  "export.csv": { zh: "导出 CSV", en: "Export CSV" },
  "export.tsv": { zh: "导出 TSV", en: "Export TSV" },
  "export.json": { zh: "导出 JSON", en: "Export JSON" },
  "export.xlsx": { zh: "导出 XLSX", en: "Export XLSX" },
  "export.xlsxUnavailable": {
    zh: "导出 XLSX（需要服务器任务）",
    en: "Export XLSX (server job required)",
  },
  "export.download": { zh: "下载结果", en: "Download results" },
  exporting: { zh: "导出中...", en: "Exporting..." },

  // Batch page
  "batch.title": { zh: "引物设计（多）", en: "Primer Design (Multiple)" },
  "batch.parameters": { zh: "共享引物参数", en: "Shared primer parameters" },
  "batch.parametersHint": {
    zh: "批量任务使用与单条引物设计相同的任务模式、引物长度、Tm、GC 和产物范围；每行序列共享这些约束。",
    en: "Batch jobs use the same task mode, primer size, Tm, GC, and product range as single design; every row shares these constraints.",
  },
  "batch.uploadCsv": {
    zh: "上传数据表（CSV / Excel）",
    en: "Upload table (CSV / Excel)",
  },
  "batch.dropHere": {
    zh: "拖拽文件到此处，或点击选择",
    en: "Drag a file here or click to choose",
  },
  "batch.uploadFormat": {
    zh: "支持 CSV / TSV / TXT / Excel（.xlsx / .xlsm），含 name,sequence 列",
    en: "Supports CSV / TSV / TXT / Excel (.xlsx / .xlsm) with a name,sequence column",
  },
  "batch.pasteSequences": { zh: "粘贴序列", en: "Paste sequences" },
  "batch.csvFormat": {
    zh: "CSV 格式：name,sequence[,preset_id,product_min,product_max]",
    en: "CSV format: name,sequence[,preset_id,product_min,product_max]",
  },
  "batch.textHint": {
    zh: "每行一条序列，或使用 FASTA 格式（>名称）。支持 name,sequence 格式。",
    en: "One sequence per line, or FASTA (>name). Also supports name,sequence per line.",
  },
  "batch.run": { zh: "开始批量设计", en: "Start batch design" },
  "batch.processing": { zh: "正在处理...", en: "Processing..." },
  "batch.progress": { zh: "进度", en: "Progress" },
  "batch.uploading": { zh: "正在上传文件", en: "Uploading file" },
  "batch.results": { zh: "批量结果", en: "Batch results" },
  "batch.total": { zh: "总计", en: "Total" },
  "batch.successful": { zh: "成功", en: "Successful" },
  "batch.failed": { zh: "失败", en: "Failed" },
  "batch.pairsFound": { zh: "引物对数", en: "Primer pairs" },
  "batch.pairs": { zh: "引物对数", en: "Pairs" },
  "batch.noResults": {
    zh: "提交批量任务后，结果将在此处显示。",
    en: "Submit a batch job to see results here.",
  },
  "batch.modeFile": { zh: "文件上传", en: "File upload" },
  "batch.modeText": { zh: "文本输入", en: "Text input" },
  "batch.sequencesPasted": {
    zh: "已粘贴 {count} 条序列",
    en: "{count} sequence(s) pasted",
  },
  "batch.exportCsv": { zh: "导出 CSV", en: "Export CSV" },
  "batch.exportTsv": { zh: "导出 TSV", en: "Export TSV" },
  "batch.exportXlsx": { zh: "导出 XLSX", en: "Export XLSX" },
  "batch.exportJson": { zh: "导出 JSON", en: "Export JSON" },
  "common.enabled": { zh: "已启用", en: "Enabled" },
  "common.disabled": { zh: "已关闭", en: "Off" },
  "common.dismiss": { zh: "知道了", en: "Dismiss" },
  "design.selectionUnavailable": {
    zh: "当前候选已不可用（已被重排或删除），请重新选择",
    en: "The selected candidate is no longer available (removed or re-ranked). Select another one.",
  },
  "synthesis.title": { zh: "合成优化", en: "Synthesis Optimisation" },
  "synthesis.inputKind": { zh: "输入类型", en: "Input" },
  "synthesis.kindProtein": {
    zh: "蛋白序列（反向翻译）",
    en: "Protein (back-translated)",
  },
  "synthesis.kindCds": {
    zh: "CDS（重写密码子）",
    en: "CDS (codons rewritten)",
  },
  "synthesis.sequence": { zh: "序列", en: "Sequence" },
  "synthesis.placeholderProtein": {
    zh: "20 个氨基酸的一字母序列，可用 * 结尾",
    en: "One-letter protein, optionally ending in *",
  },
  "synthesis.placeholderCds": {
    zh: "长度是 3 的倍数的 CDS",
    en: "A CDS whose length is a multiple of 3",
  },
  "synthesis.seed": { zh: "随机种子", en: "Seed" },
  "synthesis.seedHint": {
    zh: "反向翻译是随机的，种子决定基线 DNA；没有它结果无法复现",
    en: "Back-translation is random; the seed fixes the baseline DNA. Without it the result cannot be reproduced.",
  },
  "synthesis.seedInvalid": {
    zh: "种子必须是非负整数",
    en: "The seed must be a non-negative integer",
  },
  "synthesis.avoidEnzymes": { zh: "回避的酶", en: "Enzymes to avoid" },
  "synthesis.avoidEnzymesHint": {
    zh: "空格或逗号分隔，例如 BsaI EcoRI；留空表示不限制",
    en: "Space or comma separated, e.g. BsaI EcoRI. Empty means no constraint.",
  },
  "synthesis.maxHomopolymer": { zh: "同聚物上限", en: "Homopolymer limit" },
  "synthesis.maxHomopolymerHint": {
    zh: "同一种碱基连续出现的最大长度，4–12；留空表示不限制",
    en: "Longest run of one base, 4-12. Empty means no constraint.",
  },
  "synthesis.avoidPatterns": { zh: "回避的片段", en: "Patterns to avoid" },
  "synthesis.avoidPatternsHint": {
    zh: "空格或逗号分隔的 ACGT 片段",
    en: "Space or comma separated ACGT fragments",
  },
  "synthesis.run": { zh: "运行优化", en: "Run optimisation" },
  "synthesis.resultTitle": { zh: "优化结果", en: "Result" },
  "synthesis.proteinIdentical": { zh: "蛋白完全一致", en: "Protein identical" },
  "synthesis.proteinChanged": {
    zh: "蛋白已改变（一致率 {ratio}）",
    en: "Protein changed (identity {ratio})",
  },
  "synthesis.changedCodons": {
    zh: "改动 {n} 个密码子",
    en: "{n} codons changed",
  },
  "synthesis.changedBases": { zh: "改动 {n} 个碱基", en: "{n} bases changed" },
  "synthesis.elapsed": { zh: "耗时 {ms} ms", en: "{ms} ms" },
  "synthesis.constraintBeforeAfter": {
    zh: "优化前 {before} 处 / 优化后 {after} 处",
    en: "{before} before / {after} after",
  },
  "synthesis.baselineDna": { zh: "基线 DNA（优化前）", en: "Baseline DNA" },
  "synthesis.optimizedDna": { zh: "优化后 DNA", en: "Optimised DNA" },
  "synthesis.scoreRaw": {
    zh: "非最优惩罚（0 = 无非最优密码子）：{value}",
    en: "Non-optimality penalty (0 = no non-optimal codon): {value}",
  },
  "synthesis.usageFrequency": {
    zh: "密码子使用频率均值：{value}",
    en: "Mean codon usage frequency: {value}",
  },
  "synthesis.diffTitle": { zh: "改动位点（{n}）", en: "Changed sites ({n})" },
  "synthesis.diffCodonIndex": { zh: "密码子序号", en: "Codon" },
  "synthesis.diffBefore": { zh: "优化前", en: "Before" },
  "synthesis.diffAfter": { zh: "优化后", en: "After" },
  "synthesis.diffAminoAcid": { zh: "氨基酸", en: "Amino acid" },
  "synthesis.jobFailed": {
    zh: "优化任务失败",
    en: "The optimisation job failed",
  },
  "synthesis.jobCancelled": {
    zh: "优化任务已取消",
    en: "The optimisation job was cancelled",
  },
  "synthesis.templateName": { zh: "模板名称", en: "Template name" },
  "synthesis.saveTemplate": { zh: "保存为模板", en: "Save as template" },
  "synthesis.templateSaved": {
    zh: "已保存为模板 {name}",
    en: "Saved as template {name}",
  },
  // "Unsatisfiable" and "timed out" are different answers: the first is a
  // request to revise, the second is a limit to raise. One generic "failed"
  // sentence for both sends the user to the wrong one.
  "synthesis.jobInfeasible": {
    zh: "约束无法同时满足，没有序列能同时满足这些条件",
    en: "These constraints cannot all hold; no sequence satisfies them together",
  },
  "synthesis.jobTimeout": {
    zh: "超过时限仍未完成，已停止；没有产生序列",
    en: "Stopped after the deadline; no sequence was produced",
  },
  "cloning.title": {
    zh: "克隆检查（虚拟酶切）",
    en: "Cloning Check (Virtual Digest)",
  },
  "cloning.intro": {
    zh: "按选定的酶集合在内存中模拟限制性酶切，报告识别位点、上下链切点与片段长度。不运行任何实验，也不预测甲基化、star 活性或缓冲液条件。",
    en: "Simulates restriction digestion in memory for the selected enzymes and reports recognition sites, both strand cuts and fragment lengths. Nothing is run in the lab, and methylation, star activity and buffer conditions are not predicted.",
  },
  "cloning.coordinateNote": {
    zh: "坐标口径：所有区间为提交序列上的 0 基半开区间；下链切点 = 上链切点 + overhang。overhang 取自酶库的带符号值：5′ 突出为负、3′ 突出为正、平端为 0（例如 EcoRI −4、KpnI +4、SmaI 0），所以 5′ 突出的酶下链切点在 0 位的左侧，可能为负数。",
    en: "Coordinates: every interval is 0-based half-open on the submitted sequence; bottom_strand_cut = top_strand_cut + overhang. Overhang is the enzyme library's signed value: negative for a 5' overhang, positive for a 3' overhang, zero when blunt (EcoRI is -4, KpnI is +4, SmaI is 0), so a 5' overhang cut near the start of the sequence can report a negative bottom coordinate.",
  },
  "cloning.inputTitle": { zh: "酶切输入", en: "Digestion input" },
  "cloning.source": { zh: "序列来源", en: "Sequence source" },
  "cloning.sourcePasted": { zh: "粘贴序列", en: "Pasted sequence" },
  "cloning.sourceTemplate": { zh: "模板库", en: "Template library" },
  "cloning.sequence": { zh: "DNA 序列", en: "DNA sequence" },
  "cloning.sequenceHint": {
    zh: "支持 ACGTN 与换行；上限 2 Mbase。",
    en: "ACGTN and line breaks are accepted; up to 2 Mbase.",
  },
  "cloning.template": { zh: "模板", en: "Template" },
  "cloning.seqid": { zh: "序列（seqid）", en: "Sequence (seqid)" },
  "cloning.topology": { zh: "拓扑", en: "Topology" },
  "cloning.topologyLinear": { zh: "线性", en: "Linear" },
  "cloning.topologyCircular": { zh: "环状", en: "Circular" },
  "cloning.enzymes": { zh: "酶集合", en: "Enzymes" },
  "cloning.enzymeSearch": {
    zh: "搜索酶名或识别位点",
    en: "Search enzyme or site",
  },
  "cloning.selectedCount": {
    zh: "已选 {count} 个酶",
    en: "{count} enzyme(s) selected",
  },
  "cloning.run": { zh: "运行酶切", en: "Run digest" },
  "cloning.running": { zh: "酶切中…", en: "Digesting…" },
  "cloning.engineUnavailable": {
    zh: "酶库不可用：{message}",
    en: "Enzyme library unavailable: {message}",
  },
  "cloning.noEnzymesSelected": {
    zh: "请至少选择一个酶。",
    en: "Select at least one enzyme.",
  },
  "cloning.needSequence": {
    zh: "请粘贴序列或选择一个模板。",
    en: "Paste a sequence or pick a template.",
  },
  "cloning.results": { zh: "酶切结果", en: "Digestion result" },
  "cloning.noResult": {
    zh: "尚未运行酶切。",
    en: "No digestion has been run yet.",
  },
  "cloning.templateLength": {
    zh: "序列长度 {length} bp",
    en: "Sequence length {length} bp",
  },
  "cloning.ambiguousBases": {
    zh: "含 {count} 个非 ACGT 碱基：相关匹配不计入确认结果。",
    en: "{count} non-ACGT base(s): matches involving them are never counted as confirmed.",
  },
  "cloning.uniqueSite": { zh: "唯一切点", en: "Unique site" },
  "cloning.noSite": { zh: "未找到位点", en: "No site found" },
  "cloning.cutCount": {
    zh: "{count} 个切割事件",
    en: "{count} cleavage event(s)",
  },
  "cloning.site": { zh: "识别位点", en: "Site" },
  "cloning.elucidate": { zh: "切法", en: "Cut" },
  "cloning.overhang": { zh: "突出端", en: "Overhang" },
  "cloning.overhangBlunt": { zh: "平端", en: "Blunt" },
  "cloning.overhangFive": { zh: "5′ 突出 {n} nt", en: "5′ overhang {n} nt" },
  "cloning.overhangThree": { zh: "3′ 突出 {n} nt", en: "3′ overhang {n} nt" },
  "cloning.orientation": { zh: "方向", en: "Orientation" },
  "cloning.forward": { zh: "正向", en: "Forward" },
  "cloning.reverse": { zh: "反向", en: "Reverse" },
  "cloning.cuts": { zh: "切点", en: "Cuts" },
  "cloning.fragments": { zh: "片段", en: "Fragments" },
  "cloning.fragmentRow": {
    zh: "片段 {index}：{start}–{end}（{length} bp）",
    en: "Fragment {index}: {start}–{end} ({length} bp)",
  },
  "cloning.fragmentSum": {
    zh: "片段长度合计 {sum} bp",
    en: "Fragments total {sum} bp",
  },
  "cloning.capabilitySupported": { zh: "已验证", en: "Verified" },
  "cloning.capabilityTypeIjs": {
    zh: "Type IIS：仅声明能力，不给切点",
    en: "Type IIS: capability only, no cuts",
  },
  "cloning.capabilityUncharacterised": {
    zh: "酶库未表征该酶",
    en: "Library has no geometry for this enzyme",
  },
  "cloning.capabilityUnverified": {
    zh: "几何未交叉验证，切点已隐藏",
    en: "Geometry not cross-checked; cuts withheld",
  },
  "cloning.methylationNotModelled": {
    zh: "甲基化敏感性与 star 活性不在本工具的模型内。",
    en: "Methylation sensitivity and star activity are not modelled by this tool.",
  },
  "methylation.title": {
    zh: "甲基化引物设计（试验）",
    en: "Methylation Primer Design (Experimental)",
  },
  "methylation.experimentalBadge": { zh: "试验功能", en: "Experimental" },
  "methylation.intro": {
    zh: "本部分尝试复现 MethPrimer 的核心思路：先在内存中生成甲基化/未甲基化的亚硫酸氢盐转换序列，再调用 Primer3 生成候选，并应用 BSP/MSP 的额外约束。",
    en: "This experimental section approximates MethPrimer's core idea: create methylated/unmethylated bisulfite-converted templates in memory, generate Primer3 candidates, and apply BSP/MSP-specific constraints.",
  },
  "methylation.sourceLabel": { zh: "来源：", en: "Source: " },
  "methylation.citation": {
    zh: "Li LC, Dahiya R. MethPrimer: designing primers for methylation PCRs. Bioinformatics. 2002;18(11):1427-1431. doi:10.1093/bioinformatics/18.11.1427",
    en: "Li LC, Dahiya R. MethPrimer: designing primers for methylation PCRs. Bioinformatics. 2002;18(11):1427-1431. doi:10.1093/bioinformatics/18.11.1427",
  },
  "methylation.experimentalLimit": {
    zh: "这是独立复现的试验实现，不是原作者的完整源码，也不替代实验验证；结果请结合转换率、样本和 PCR 条件复核。",
    en: "This is an independent experimental approximation, not the authors' complete source implementation and not a substitute for laboratory validation; verify results against conversion rate, sample, and PCR conditions.",
  },
  "methylation.inputTitle": {
    zh: "甲基化设计输入",
    en: "Methylation design input",
  },
  "methylation.sequence": { zh: "原始 DNA 序列", en: "Original DNA sequence" },
  "methylation.sequenceHint": {
    zh: "输入未转换的原始序列；系统内部生成两个转换版本，不需要手工把 C 改成 T。",
    en: "Enter the unconverted sequence; two converted templates are generated internally, so do not replace C with T manually.",
  },
  "methylation.referenceTitle": {
    zh: "参考序列提取",
    en: "Reference sequence extraction",
  },
  "methylation.referenceHint": {
    zh: "选择已建立索引的参考模板，按染色体坐标提取序列并载入下方输入框。坐标为 1-based。",
    en: "Choose an indexed reference template, extract a chromosome region, and load it into the sequence field. Coordinates are 1-based.",
  },
  "methylation.referenceGenome": { zh: "参考模板", en: "Reference template" },
  "methylation.referenceGenomePlaceholder": {
    zh: "选择已建立索引的参考模板",
    en: "Select an indexed reference template",
  },
  "methylation.referenceNoGenomes": {
    zh: "暂无可用参考模板",
    en: "No indexed reference templates",
  },
  "methylation.referenceSeqid": {
    zh: "染色体/序列 ID",
    en: "Chromosome/sequence ID",
  },
  "methylation.referenceSeqidPlaceholder": {
    zh: "选择染色体或序列",
    en: "Select a chromosome or sequence",
  },
  "methylation.referencePosition": { zh: "中心坐标", en: "Center position" },
  "methylation.referenceUpstream": { zh: "上游长度 (bp)", en: "Upstream (bp)" },
  "methylation.referenceDownstream": {
    zh: "下游长度 (bp)",
    en: "Downstream (bp)",
  },
  "methylation.referenceExtract": {
    zh: "提取并载入参考序列",
    en: "Extract and load reference sequence",
  },
  "methylation.referenceExtracting": {
    zh: "正在提取参考序列…",
    en: "Extracting reference sequence…",
  },
  "methylation.referenceLoaded": {
    zh: "参考序列已载入，可继续调整并设计甲基化引物。",
    en: "Reference sequence loaded; adjust it if needed and design methylation primers.",
  },
  "methylation.referenceRequired": {
    zh: "请选择参考模板和染色体/序列 ID。",
    en: "Select a reference template and chromosome/sequence ID.",
  },
  "methylation.referenceError": {
    zh: "参考序列提取失败。",
    en: "Reference sequence extraction failed.",
  },
  "methylation.invalidSequence": {
    zh: "序列为空或包含无法识别的 DNA 字符。",
    en: "The sequence is empty or contains unrecognized DNA characters.",
  },
  "methylation.mode": { zh: "甲基化 PCR 模式", en: "Methylation PCR mode" },
  "methylation.modeBsp": {
    zh: "BSP：亚硫酸氢盐测序 PCR",
    en: "BSP: bisulfite sequencing PCR",
  },
  "methylation.modeMsp": {
    zh: "MSP：甲基化特异性 PCR",
    en: "MSP: methylation-specific PCR",
  },
  "methylation.bspHint": {
    zh: "BSP 引物不能含 CpG，优先保留能反映转换状态的非 CpG C。",
    en: "BSP primers cannot contain CpG sites; candidates favor conversion-informative non-CpG Cs.",
  },
  "methylation.mspHint": {
    zh: "MSP 同时生成 M（甲基化）和 U（未甲基化）两套引物，并匹配它们的 CpG 位点。",
    en: "MSP generates M (methylated) and U (unmethylated) primer sets and matches their CpG sites.",
  },
  "methylation.targetRegion": {
    zh: "目标区域 start,length",
    en: "Target region start,length",
  },
  "methylation.targetHint": {
    zh: "可选；0-based 半开区间。留空时按 CpG 岛预测自动选择目标。100,50 表示 [100,150)。",
    en: "Optional; 0-based half-open. Leave blank to select predicted CpG islands automatically. 100,50 means [100,150).",
  },
  "methylation.cpgTitle": {
    zh: "CpG 岛预测（MethPrimer 默认思路）",
    en: "CpG island prediction (MethPrimer-style defaults)",
  },
  "methylation.autoCpgIsland": {
    zh: "自动预测并选择 CpG 岛",
    en: "Predict and select CpG islands",
  },
  "methylation.autoCpgHint": {
    zh: "默认窗口 200 bp、GC > 50%、CpG Obs/Exp > 0.6；重叠窗口会合并。",
    en: "Defaults are 200 bp, GC > 50%, and CpG Obs/Exp > 0.6; overlapping windows are merged.",
  },
  "methylation.windowSize": { zh: "窗口大小 (bp)", en: "Window size (bp)" },
  "methylation.windowShift": { zh: "滑动步长 (bp)", en: "Window shift (bp)" },
  "methylation.minGc": { zh: "最小 GC (%)", en: "Minimum GC (%)" },
  "methylation.minObsExp": {
    zh: "最小 CpG Obs/Exp",
    en: "Minimum CpG Obs/Exp",
  },
  "methylation.maxIslands": {
    zh: "最多选择 CpG 岛",
    en: "Maximum CpG islands",
  },
  "methylation.primerTitle": {
    zh: "共享引物约束",
    en: "Shared primer constraints",
  },
  "methylation.mspTitle": {
    zh: "MSP 特有约束",
    en: "MSP-specific constraints",
  },
  "methylation.msp3primeDistance": {
    zh: "CpG 距 3′ 端最多碱基数",
    en: "Maximum CpG distance from 3′ end",
  },
  "methylation.msp3primeHint": {
    zh: "论文默认值为 3：最后 3 个碱基内至少有一个 CpG 的 C。",
    en: "The paper default is 3: a CpG C must occur within the last three bases.",
  },
  "methylation.mspTmDifference": {
    zh: "M/U 平均引物 Tm 最大差值 (°C)",
    en: "Maximum M/U average primer-Tm difference (°C)",
  },
  "methylation.mspTmHint": {
    zh: "论文默认值为 5°C，用于让两套反应尽量使用相近的循环条件。",
    en: "The paper default is 5°C so both reactions can use similar cycling conditions.",
  },
  "methylation.relaxedMatching": {
    zh: "无严格匹配时允许共享部分 CpG（试验）",
    en: "Allow partial CpG matching when strict matching fails (experimental)",
  },
  "methylation.relaxedHint": {
    zh: "默认关闭。开启后仍要求共享至少 2 个 CpG 且满足 Tm 差值，但不再要求 M/U 两套引物的 CpG 集合完全相同。",
    en: "Off by default. When enabled, at least two CpGs and the Tm limit are still required, but M/U CpG sets need not be identical.",
  },
  "methylation.run": {
    zh: "开始甲基化引物设计",
    en: "Run methylation primer design",
  },
  "methylation.designing": {
    zh: "正在生成转换序列并筛选...",
    en: "Converting templates and filtering candidates...",
  },
  "methylation.designSuccess": {
    zh: "甲基化候选设计完成。",
    en: "Methylation candidate design completed.",
  },
  "methylation.noPrimers": {
    zh: "当前约束下没有可用的甲基化引物候选。",
    en: "No methylation primer candidates satisfy the current constraints.",
  },
  "methylation.requestError": {
    zh: "甲基化设计请求失败。",
    en: "Methylation design request failed.",
  },
  "methylation.resultsTitle": {
    zh: "甲基化设计结果",
    en: "Methylation design results",
  },
  "methylation.emptyResults": {
    zh: "提交原始序列后，这里会显示转换摘要、CpG 岛和候选引物。",
    en: "Submit an original sequence to see conversion summaries, CpG islands, and candidates here.",
  },
  "methylation.cpgCount": { zh: "CpG 数量", en: "CpG count" },
  "methylation.islandCount": { zh: "CpG 岛数量", en: "CpG islands" },
  "methylation.candidateCount": { zh: "候选数量", en: "Candidates" },
  "methylation.conversionTitle": {
    zh: "亚硫酸氢盐转换摘要",
    en: "Bisulfite conversion summary",
  },
  "methylation.conversionSummary": {
    zh: "甲基化模板保留 {methylated} 个 CpG；甲基化模板转换 C→T {methylatedConverted} 个；未甲基化模板转换 C→T {unmethylatedConverted} 个。",
    en: "The methylated template preserved {methylated} CpGs; it converted {methylatedConverted} C→T sites, while the unmethylated template converted {unmethylatedConverted} C→T sites.",
  },
  "methylation.islandsTitle": {
    zh: "预测的 CpG 岛",
    en: "Predicted CpG islands",
  },
  "methylation.warnings": { zh: "实验提示", en: "Experimental notes" },
  "methylation.bspPairs": {
    zh: "BSP 候选引物对",
    en: "BSP candidate primer pairs",
  },
  "methylation.bspPair": { zh: "BSP 引物对", en: "BSP primer pair" },
  "methylation.mspPairs": {
    zh: "MSP 配对结果（M / U）",
    en: "MSP paired results (M / U)",
  },
  "methylation.mPair": { zh: "M 甲基化引物对", en: "M methylated primer pair" },
  "methylation.uPair": {
    zh: "U 未甲基化引物对",
    en: "U unmethylated primer pair",
  },
  "methylation.sharedSites": { zh: "共享 CpG", en: "Shared CpGs" },
  "methylation.exactMatch": { zh: "严格匹配", en: "Strict match" },
  "methylation.relaxedMatch": { zh: "部分匹配", en: "Partial match" },
  "methylation.cpgSites": { zh: "CpG 位点", en: "CpG sites" },
  "methylation.nonCpgC": { zh: "非 CpG C", en: "non-CpG C" },
  "methylation.threePrimeMatch": {
    zh: "满足 3′ CpG 约束",
    en: "3′ CpG constraint met",
  },
  "methylation.notesTitle": {
    zh: "算法说明与限制",
    en: "Algorithm notes and limitations",
  },

  // Quality review page
  "quality.title": { zh: "引物质量复核", en: "Primer Quality Review" },
  "quality.leftLabel": {
    zh: "正向引物 (Left/Forward)",
    en: "Forward (Left) primer",
  },
  "quality.rightLabel": {
    zh: "反向引物 (Right/Reverse)",
    en: "Reverse (Right) primer",
  },
  "quality.placeholder": {
    zh: "输入引物序列 (ACGT)...",
    en: "Enter primer sequence (ACGT)...",
  },
  "quality.analyze": { zh: "分析质量", en: "Analyze quality" },
  "quality.analyzing": { zh: "分析中...", en: "Analyzing..." },
  "quality.overallScore": { zh: "综合评分", en: "Overall score" },
  "quality.designScore": { zh: "设计评分", en: "Design score" },
  "quality.mismatchRate": { zh: "非特异性率", en: "Non-specificity rate" },
  "quality.mismatchRateHint": {
    zh: "按百分比输入；非特异性率越低，目标结合通常越可靠。",
    en: "Enter a percentage; lower non-specificity rates generally indicate more reliable target binding.",
  },
  "quality.mismatchCount": {
    zh: "非特异性差异数",
    en: "Non-specific difference count",
  },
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
  "quality.endStabilityThreshold": {
    zh: "筛查阈值 +9 kcal/mol",
    en: "screening cutoff +9 kcal/mol",
  },
  "quality.endStabilityHint": {
    zh: "显示为正的解离能；Primer3Plus 筛查阈值为 9 kcal/mol。",
    en: "Shown as positive disruption energy; Primer3Plus screening cutoff is 9 kcal/mol.",
  },
  "quality.gcClampScreening": {
    zh: "3′端 GC 是筛查信号，不保证特异性；请结合全基因组复查。",
    en: "A 3′ GC clamp is a screening signal, not a specificity guarantee; verify genome-wide.",
  },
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
  "quality.fail": { zh: "失败", en: "Fail" },
  "quality.unknown": { zh: "未知", en: "Unknown" },
  "quality.weak": { zh: "弱", en: "Weak" },
  "quality.strong": { zh: "强", en: "Strong" },
  "quality.primerScore": {
    zh: "引物计算评分",
    en: "Primer computational score",
  },
  "quality.assayValidation": {
    zh: "实验验证证据",
    en: "Assay validation evidence",
  },
  "quality.assayValidationHint": {
    zh: "可选；未提供不会自动判定引物失败。",
    en: "Optional; missing evidence does not automatically fail the primers.",
  },
  "quality.assayType": { zh: "检测类型", en: "Assay type" },
  "quality.productSize": { zh: "产物长度 (bp)", en: "Product size (bp)" },
  "quality.efficiency": { zh: "qPCR 效率 (%)", en: "qPCR efficiency (%)" },
  "quality.r2": { zh: "标准曲线 R²", en: "Standard-curve R²" },
  "quality.ntc": { zh: "NTC 阴性", en: "NTC clean" },
  "quality.meltCurve": { zh: "熔解曲线单峰", en: "Single melt-curve peak" },
  "quality.noRt": { zh: "无 RT 对照", en: "No-RT control" },
  "quality.notProvided": { zh: "未提供", en: "Not provided" },
  "quality.validationScore": {
    zh: "验证证据评分",
    en: "Validation evidence score",
  },
  "quality.features": { zh: "序列特征", en: "Sequence features" },
  "quality.gc5p": { zh: "5′ GC", en: "5′ GC" },
  "quality.gc3p": { zh: "3′ GC", en: "3′ GC" },
  "quality.entropy": { zh: "复杂度", en: "Complexity" },
  "quality.terminal": { zh: "末端碱基", en: "Terminal base" },
  "quality.selectHint": {
    zh: "输入一对引物序列，点击“分析质量”查看详细的热力学与序列质量评估。",
    en: "Enter a primer pair and click Analyze to see detailed thermodynamic and sequence quality assessment.",
  },
  "quality.tmDiff": { zh: "Tm 差值", en: "Tm difference" },
  "quality.detailedQuality": {
    zh: "详细质量分析",
    en: "Detailed quality analysis",
  },
  "quality.colorLegend": { zh: "颜色说明", en: "Color legend" },
  "quality.legendExcellent": {
    zh: "绿色：优秀 / 通过",
    en: "Green: excellent / pass",
  },
  "quality.legendAcceptable": {
    zh: "黄色：可接受 / 注意",
    en: "Amber: acceptable / review",
  },
  "quality.legendWarning": {
    zh: "橙色：警告 / 边缘",
    en: "Orange: warning / borderline",
  },
  "quality.legendPoor": {
    zh: "红色：较差 / 高风险",
    en: "Red: poor / high risk",
  },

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
  "thermo.tempC": { zh: "结构温度 (°C)", en: "Structure temperature (°C)" },
  "thermo.annealingTempC": {
    zh: "退火温度 (°C)",
    en: "Annealing temperature (°C)",
  },
  "thermo.enterSequence": {
    zh: "输入引物序列以运行热力学检查。",
    en: "Enter a primer sequence to run thermodynamics.",
  },
  "thermo.meltingTemp": { zh: "熔解温度 Tm", en: "Melting temp Tm" },
  "thermo.hairpinTm": { zh: "发卡结构 Tm", en: "Hairpin Tm" },
  "thermo.heterodimerTm": { zh: "异源二聚体 Tm", en: "Heterodimer Tm" },
  "thermo.model": { zh: "Tm 模型", en: "Tm model" },
  "thermo.tmModel": { zh: "Tm 模型", en: "Tm model" },
  "thermo.saltModel": { zh: "盐校正模型", en: "Salt correction" },
  "thermo.structureCutoff": {
    zh: "结构 Tm 筛查阈值",
    en: "Structure-Tm screen",
  },
  "thermo.dmsoConc": { zh: "DMSO (%)", en: "DMSO (%)" },
  "thermo.dmsoFactor": { zh: "DMSO 因子", en: "DMSO factor" },
  "thermo.formamideConc": { zh: "甲酰胺 (M)", en: "Formamide (M)" },
  "thermo.maxNnLength": { zh: "最大 NN 长度", en: "Max NN length" },
  "thermo.maxLoop": { zh: "最大环长度", en: "Max loop" },
  "thermo.conditionsHint": {
    zh: "默认值遵循 Primer3 2.x；结构风险以热力学 Tm 为主，ΔG 仅作辅助证据。",
    en: "Defaults follow Primer3 2.x; structure risk is based on thermodynamic Tm, with ΔG as supporting evidence.",
  },

  // Presets page
  "presets.title": { zh: "参数模板", en: "Presets" },
  "presets.builtin": { zh: "内置模板", en: "Built-in presets" },
  "presets.custom": { zh: "自定义模板", en: "Custom presets" },
  "presets.applied": { zh: "已应用", en: "Applied" },
  "presets.createNew": { zh: "新建模板", en: "New preset" },
  "presets.nameZh": { zh: "中文名", en: "Name (中文)" },
  "presets.nameEn": { zh: "英文名", en: "Name (English)" },
  "presets.descZh": { zh: "中文描述", en: "Description (中文)" },
  "presets.descEn": { zh: "英文描述", en: "Description (English)" },
  "presets.create": { zh: "创建", en: "Create" },
  "presets.noCustom": {
    zh: "暂无自定义模板。点击“新建模板”创建第一个。",
    en: "No custom presets yet. Click New preset to create one.",
  },
  "presets.confirmDelete": {
    zh: "确定删除此模板？",
    en: "Delete this preset?",
  },
  "presets.templateType": { zh: "模板类型", en: "Template type" },
  "presets.count": { zh: "共 {count} 个模板", en: "{count} preset(s) total" },
  "presets.badgeBuiltin": { zh: "内置", en: "Built-in" },
  "presets.badgeCustom": { zh: "自定义", en: "Custom" },
  "presets.nameRequired": {
    zh: "请至少填写一个名称。",
    en: "Please provide at least one name.",
  },
  "presets.created": { zh: "模板已创建。", en: "Preset created." },
  "presets.deleted": { zh: "模板已删除。", en: "Preset deleted." },
  "presets.selected": {
    zh: "已选择模板：{name}",
    en: "Selected preset: {name}",
  },

  // Common labels
  "common.bp": { zh: "bp", en: "bp" },
  "common.nt": { zh: "nt", en: "nt" },

  // Genome workspace
  "genome.title": { zh: "模板库", en: "Template Library" },
  "genome.libraryInstalled": { zh: "已安装模板", en: "Installed templates" },
  "genome.librarySearch": {
    zh: "搜索模板名称或 ID",
    en: "Search template name or ID",
  },
  "genome.librarySource": { zh: "模板来源", en: "Template source" },
  "genome.libraryAllSources": { zh: "全部来源", en: "All sources" },
  "genome.librarySelected": { zh: "当前模板", en: "Selected" },
  "genome.libraryDelete": {
    zh: "删除模板 {name}",
    en: "Delete template {name}",
  },
  // Shown only when the library holds more than one entry under this name.
  "genome.libraryNameConflict": {
    zh: "同名 ×{count}",
    en: "Same name ×{count}",
  },
  "genome.libraryEntryId": { zh: "条目 {id}", en: "entry {id}" },
  "genome.libraryDeleteTitle": { zh: "删除模板", en: "Delete template" },
  "genome.libraryDeleteConfirm": {
    zh: "将删除「{name}」及其索引与注释，此操作不可撤销。",
    en: 'This deletes "{name}" together with its indexes and annotations. It cannot be undone.',
  },
  "genome.libraryDeleteBusy": {
    zh: "模板正在被任务使用（{jobs}），请等任务结束后再删除。",
    en: "A job is still reading this template ({jobs}). Delete it once the job finishes.",
  },
  "genome.libraryDeleteFailed": {
    zh: "删除失败，模板仍然保留。",
    en: "The delete failed; the template is still installed.",
  },
  "genome.libraryCount": {
    zh: "本页 {shown} 条 · 匹配 {matched} 条 · 库内共 {total} 条",
    en: "Showing {shown} · {matched} matches · {total} installed",
  },
  "genome.librarySequences": { zh: "{count} 条序列", en: "{count} sequences" },
  "genome.libraryEmpty": {
    zh: "暂无已安装模板，可上传 FASTA 或安装参考资源。",
    en: "No installed templates. Upload FASTA or install a reference resource.",
  },
  "genome.libraryNoMatches": {
    zh: "没有匹配的模板，请调整搜索或来源筛选。",
    en: "No matching templates. Adjust the search or source filter.",
  },
  "genome.libraryError": {
    zh: "模板列表读取失败；已有条目可能不是最新状态。",
    en: "Template list could not be refreshed; existing entries may be outdated.",
  },
  "genome.libraryRetry": { zh: "重新加载", en: "Reload" },
  "genome.libraryBusy": {
    zh: "当前上传或安装任务结束后可切换模板。",
    en: "Switch templates after the current upload or installation finishes.",
  },
  "genome.libraryPrevious": { zh: "上一页", en: "Previous page" },
  "genome.libraryNext": { zh: "下一页", en: "Next page" },
  "genome.libraryPage": {
    zh: "第 {page} / {pages} 页",
    en: "Page {page} of {pages}",
  },
  "genome.uploadFasta": {
    zh: "上传参考基因组与模板",
    en: "Reference genomes & templates",
  },
  "genome.uploadHint": {
    zh: "上传 FASTA 建立参考基因组索引；CDS/GFF/GTF/BED 注释和引物/探针模板可通过本地数据目录导入，.fai 可作为配套索引文件附加。支持 gzip（.gz）与 BGZF（.bgz/.bgzf）压缩；BGZF 可随机访问，索引时无需展开整份文件。",
    en: "Upload FASTA to build a reference index; import CDS/GFF/GTF/BED annotations and primer/probe templates through the local data directory, with an optional .fai index. gzip (.gz) and BGZF (.bgz/.bgzf) are supported; BGZF is randomly accessible, so indexing does not expand the whole file.",
  },
  "genome.uploadFormats": {
    zh: "FASTA：.fasta、.fa、.fna、.fnn、.ffn、.fas；CDS/注释和引物/探针模板请通过本地数据目录导入；支持 gzip（.gz）与 BGZF（.bgz/.bgzf）",
    en: "FASTA: .fasta, .fa, .fna, .fnn, .ffn, .fas; import CDS/annotations and primer/probe templates from the local data directory; gzip (.gz) and BGZF (.bgz/.bgzf) supported",
  },
  "genome.uploadLimitHint": {
    zh: "单个上传文件最大 8 GiB；上传前会检查大小和类型。",
    en: "Maximum 8 GiB per uploaded file; size and type are checked before upload.",
  },
  "genome.supportingFiles": {
    zh: "配套注释与索引（可同时选择）",
    en: "Supporting annotation & index files (select together)",
  },
  "genome.annotationFile": {
    zh: "基因注释 / CDS（GFF/GTF/BED）",
    en: "Gene annotation / CDS (GFF/GTF/BED)",
  },
  "genome.repeatAnnotationFile": {
    zh: "当前 TE / 重复序列叠加层（可选；上传会替换）",
    en: "Current TE / repeat overlay (optional; upload replaces it)",
  },
  "genome.repeatAnnotationShort": { zh: "TE / 重复序列", en: "TE / repeat" },
  "genome.faiFile": { zh: "FASTA 索引（.fai）", en: "FASTA index (.fai)" },
  "genome.chooseFile": { zh: "选择文件", en: "Choose file" },
  "genome.optionalFile": {
    zh: "未附加（可选）",
    en: "Not attached (optional)",
  },
  "genome.attachAfterIndex": {
    zh: "FASTA 建立索引后会自动附加已选文件。",
    en: "Selected files will be attached after FASTA indexing.",
  },
  "genome.supportingUploaded": {
    zh: "配套文件已上传",
    en: "Supporting files uploaded",
  },
  "genome.rename": { zh: "重命名", en: "Rename" },
  "genome.saveName": { zh: "保存名称", en: "Save name" },
  "genome.cancelRename": { zh: "取消重命名", en: "Cancel rename" },
  "genome.referenceGenome": { zh: "参考模板", en: "Reference template" },
  "genome.noReferenceGenome": {
    zh: "不指定（仅使用输入序列）",
    en: "Not specified (use input sequence only)",
  },
  "genome.referenceFiles": { zh: "参考模板", en: "Reference template" },
  "genome.referenceFilesHint": {
    zh: "上传 FASTA 后等待索引完成；可在此选择 GFF/GTF/BED/CDS 注释和 .fai。参考模板可绑定序列与注释，用于坐标设计。注释支持 gzip（.gz）与 BGZF（.bgz/.bgzf）压缩。",
    en: "Upload FASTA and wait for indexing; attach GFF/GTF/BED/CDS annotation or .fai here. A reference template binds sequence and annotation for coordinate design. Annotations may be gzip (.gz) or BGZF (.bgz/.bgzf) compressed.",
  },
  "genome.selectReference": {
    zh: "选择已索引的参考模板",
    en: "Select an indexed reference template",
  },
  "genome.searchReference": {
    zh: "搜索参考模板",
    en: "Search reference templates",
  },
  "genome.noReferenceMatch": {
    zh: "未找到匹配的参考模板",
    en: "No matching reference templates",
  },
  "genome.clearReferenceSearch": {
    zh: "清除参考模板搜索",
    en: "Clear reference template search",
  },
  "genome.uploadReference": { zh: "上传 FASTA", en: "Upload FASTA" },
  "genome.deleteReference": { zh: "删除参考", en: "Delete reference" },
  "genome.confirmDelete": {
    zh: "确定删除参考 {name}？此操作不可撤销。",
    en: "Delete reference {name}? This cannot be undone.",
  },
  "genome.deleted": { zh: "参考基因组已删除", en: "Reference genome deleted" },
  "genome.indexed": { zh: "已建立索引", en: "Indexed" },
  "genome.indexedReady": {
    zh: "参考索引已就绪",
    en: "Reference index is ready",
  },
  "genome.indexFailed": { zh: "参考索引失败", en: "Reference indexing failed" },
  "genome.attached": { zh: "已附加", en: "Attached" },
  "genome.chooseAnnotation": {
    zh: "选择基因 GFF/GTF/BED/CDS",
    en: "Choose gene GFF/GTF/BED/CDS",
  },
  "genome.chooseRepeatAnnotation": {
    zh: "选择当前 TE / 重复序列叠加层（上传会替换）",
    en: "Choose current TE / repeat overlay (upload replaces it)",
  },
  "genome.chooseFai": { zh: "选择 .fai（可选）", en: "Choose .fai (optional)" },
  "genome.attachSupporting": {
    zh: "附加配套文件",
    en: "Attach supporting files",
  },
  "genome.attaching": { zh: "附加中...", en: "Attaching..." },
  "genome.supportingFilesAttached": {
    zh: "配套参考文件已附加",
    en: "Supporting reference files attached",
  },
  "genome.coordinateDesign": {
    zh: "按染色体坐标设计",
    en: "Design by chromosome coordinate",
  },
  "genome.coordinateHint": {
    zh: "输入位置和上下游长度，或切换为自定义区间；提取结果会直接用于引物设计。边界会自动限制在染色体范围内。",
    en: "Enter a position and flank lengths, or switch to a custom interval; the extracted sequence is used directly for primer design. Chromosome boundaries are clamped automatically.",
  },
  "genome.customInterval": { zh: "自定义区间", en: "Custom interval" },
  "genome.customIntervalHint": {
    zh: "使用 1-based 闭区间；位置可留空，默认取区间中点（偶数长度取靠左位置）。",
    en: "Use a 1-based inclusive interval; leave position empty to use its midpoint (the left position for even lengths).",
  },
  "genome.coordinateRangeStart": {
    zh: "区间起点（1-based，含）",
    en: "Interval start (1-based, inclusive)",
  },
  "genome.coordinateRangeEnd": {
    zh: "区间终点（1-based，含）",
    en: "Interval end (1-based, inclusive)",
  },
  "genome.coordinateRangePositionHint": {
    zh: "可选目标位置；必须落在自定义区间内。",
    en: "Optional target position; it must fall inside the custom interval.",
  },
  "genome.coordinateResolvedRange": {
    zh: "当前提取区间：{start}–{end}（目标位置 {position}）",
    en: "Current extraction interval: {start}–{end} (target position {position})",
  },
  "genome.coordinateInvalidRange": {
    zh: "请填写有效的区间起点和终点；目标位置必须位于区间内。",
    en: "Enter a valid interval start and end; the target position must fall inside it.",
  },
  "genome.chromosome": {
    zh: "染色体 / 序列 ID",
    en: "Chromosome / sequence ID",
  },
  "genome.selectChromosome": {
    zh: "选择染色体或序列",
    en: "Select chromosome or sequence",
  },
  "genome.searchChromosome": {
    zh: "搜索染色体或序列 ID",
    en: "Search chromosomes or sequence IDs",
  },
  "genome.noChromosomeMatch": {
    zh: "未找到匹配的染色体或序列",
    en: "No matching chromosomes or sequences",
  },
  "genome.clearChromosomeSearch": { zh: "清除搜索", en: "Clear search" },
  "genome.coordinatePosition": {
    zh: "坐标（1-based）",
    en: "Position (1-based)",
  },
  "genome.coordinatePositionHint": {
    zh: "用户坐标从 1 开始；Primer3 内部使用 0-based 区域。",
    en: "User coordinates start at 1; Primer3 regions use 0-based offsets internally.",
  },
  "genome.upstream": { zh: "上游长度 (bp)", en: "Upstream length (bp)" },
  "genome.downstream": { zh: "下游长度 (bp)", en: "Downstream length (bp)" },
  "genome.extractRegion": { zh: "提取区域", en: "Extract region" },
  "genome.extracting": { zh: "提取中...", en: "Extracting..." },
  "genome.coordinateMissing": {
    zh: "请选择参考基因组和染色体，并填写有效坐标。",
    en: "Select a reference and chromosome, then enter a valid coordinate.",
  },
  "genome.coordinateExtracted": {
    zh: "已提取 {start}–{end} 区域",
    en: "Extracted region {start}–{end}",
  },
  "genome.bundledResources": {
    zh: "预制参考资源",
    en: "Bundled reference resources",
  },
  "genome.installResource": { zh: "安装并索引", en: "Install & index" },
  "genome.installingResource": {
    zh: "正在安装参考序列和注释...",
    en: "Installing reference and annotation...",
  },
  "genome.resourceInstallFailed": {
    zh: "预制参考资源安装失败。",
    en: "Bundled reference installation failed.",
  },
  "genome.dragDrop": {
    zh: "拖拽 FASTA 到此处，或点击选择",
    en: "Drop a FASTA here, or click to choose",
  },
  "genome.uploading": { zh: "上传中...", en: "Uploading..." },
  "genome.indexing": { zh: "正在建立索引…", en: "Building the genome index…" },
  "genome.finalizing": {
    zh: "正在校验并入库…",
    en: "Validating and storing the genome…",
  },
  // The finalize+index job runs in the backend scheduler, so a refresh no longer
  // discards the upload (the page resumes polling the same job id).
  "genome.jobBackgroundHint": {
    zh: "服务器正在后台处理，可安全刷新本页。",
    en: "The server is processing in the background; refreshing this page is safe.",
  },
  // Friendly copy for the ``<error_code>`` the upload job prefixes onto
  // ``job.error``; the server's own detail is appended in parentheses.
  "genome.finalizeInvalidFasta": {
    zh: "FASTA 内容校验失败。",
    en: "The FASTA content failed validation.",
  },
  "genome.finalizeChunksMissing": {
    zh: "上传的分片不完整，无法拼装参考序列。",
    en: "The uploaded chunks are incomplete, so the reference cannot be assembled.",
  },
  "genome.finalizeSizeExceeded": {
    zh: "收到的数据超过声明的文件大小。",
    en: "The received data exceeds the declared file size.",
  },
  "genome.finalizeSizeMismatch": {
    zh: "拼装后的文件大小与声明不符。",
    en: "The assembled file size does not match the declared size.",
  },
  "genome.finalizeHashMismatch": {
    zh: "文件内容在校验前后不一致，请重新上传。",
    en: "The file content changed while it was being verified; upload it again.",
  },
  "genome.finalizeUploadGone": {
    zh: "暂存的上传已不存在（可能已过期或被清理）。",
    en: "The staged upload no longer exists (it may have expired or been cleaned up).",
  },
  "genome.indexingStarted": {
    zh: "已上传，正在准备 FASTA 索引…",
    en: "Uploaded; preparing FASTA index…",
  },
  "genome.overviewTitle": {
    zh: "参考基因组信息",
    en: "Reference genome information",
  },
  "genome.referenceAssets": { zh: "参考资源", en: "Reference assets" },
  "genome.analysisReadiness": { zh: "分析就绪状态", en: "Analysis readiness" },
  "genome.currentReference": { zh: "当前参考", en: "Current reference" },
  "genome.averageSequenceLength": {
    zh: "平均序列长度",
    en: "Mean sequence length",
  },
  "genome.perSequence": { zh: "每条序列平均值", en: "Mean per sequence" },
  "genome.sequenceComposition": { zh: "碱基组成", en: "Base composition" },
  "genome.chromosomeLikeCount": {
    zh: "chr 类 ID {count} 条",
    en: "{count} chr-like IDs",
  },
  "genome.otherSequenceCount": {
    zh: "其他序列 {count} 条",
    en: "{count} other sequences",
  },
  "genome.annotationFeatureCount": {
    zh: "{count} 个特征",
    en: "{count} features",
  },
  "genome.indexEngine": { zh: "索引引擎", en: "Index engine" },
  "genome.coordinateLookup": { zh: "坐标提取", en: "Coordinate retrieval" },
  "genome.annotationLayer": { zh: "注释图层", en: "Annotation layer" },
  "genome.indexVersion": { zh: "版本 {version}", en: "Version {version}" },
  "genome.sequenceCatalog": {
    zh: "序列目录预览",
    en: "Sequence catalog preview",
  },
  "genome.sequenceCatalogHint": {
    zh: "已显示前 {visible} 条；其余 {remaining} 条可在坐标设计中搜索。",
    en: "Showing the first {visible}; search the remaining {remaining} in coordinate design.",
  },
  "genome.noSequenceIds": {
    zh: "尚无可显示的序列 ID",
    en: "No sequence IDs are available to display",
  },
  "genome.uploadTypeFasta": { zh: "FASTA 基因组", en: "FASTA genome" },
  "genome.uploadTypeFastaGzip": { zh: "FASTA · gzip 压缩", en: "FASTA · gzip" },
  "genome.uploadTypeFastaBgzf": { zh: "FASTA · BGZF 压缩", en: "FASTA · BGZF" },
  "genome.sourceUpload": { zh: "本地上传", en: "Local upload" },
  "genome.sourceBundled": { zh: "预制参考资源", en: "Bundled reference" },
  "genome.noAttachedFiles": { zh: "未附加", en: "None attached" },
  "genome.specificityIndexes": { zh: "特异性索引", en: "Specificity indexes" },
  "genome.bowtieIndex": { zh: "Bowtie", en: "Bowtie" },
  "genome.blastIndex": { zh: "BLAST+", en: "BLAST+" },
  "genome.indexReady": { zh: "已就绪", en: "Ready" },
  "genome.indexUnavailable": { zh: "不可用", en: "Unavailable" },
  "genome.indexError": { zh: "构建失败", en: "Build failed" },
  "genome.indexNotPrepared": { zh: "未准备", en: "Not prepared" },
  "genome.versionUnknown": { zh: "版本未知", en: "version unknown" },
  "genome.referenceId": { zh: "参考 ID", en: "Reference ID" },
  "genome.loading": {
    zh: "正在读取基因组信息…",
    en: "Loading genome information…",
  },
  "genome.sequences": { zh: "序列数", en: "Sequences" },
  "genome.totalBases": { zh: "总碱基数", en: "Total bases" },
  "genome.gcPercent": { zh: "GC 含量", en: "GC content" },
  "genome.fileSize": { zh: "文件大小", en: "File size" },
  "genome.featuresCount": { zh: "注释特征", en: "Annotated features" },
  "genome.noGenome": {
    zh: "请先上传 FASTA 参考基因组。",
    en: "Please upload a FASTA reference genome first.",
  },

  // Specificity page
  "spec.localCheck": { zh: "局部特异性检查", en: "Local Specificity Check" },
  "spec.localHint": {
    zh: "在给定模板序列中扫描引物结合位点（允许 0-N 个序列差异），用于快速评估引物在局部区域的非特异性。",
    en: "Scan primer binding sites within a template sequence (allowing 0-N sequence differences) to quickly assess local non-specificity.",
  },
  "spec.localMode": { zh: "检查模式", en: "Check mode" },
  "spec.localSingle": { zh: "单条引物", en: "Single primer" },
  "spec.localPair": { zh: "引物对 / 扩增子", en: "Primer pair / amplicon" },
  "spec.rightPrimerSeq": { zh: "反向引物序列", en: "Reverse primer sequence" },
  "spec.localPairCount": { zh: "引物对", en: "Pairs" },
  "spec.localPairPass": { zh: "通过", en: "Pass" },
  "spec.localPairWarnings": { zh: "警告", en: "Warnings" },
  "spec.leftMatches": { zh: "正向命中", en: "Left matches" },
  "spec.rightMatches": { zh: "反向命中", en: "Right matches" },
  "spec.productEvidence": { zh: "成对扩增子", en: "Paired amplicons" },
  "spec.primerSeq": { zh: "引物序列", en: "Primer sequence" },
  "spec.templateSeq": { zh: "模板序列", en: "Template sequence" },
  "spec.saveAsTemplate": { zh: "保存为模板", en: "Save as template" },
  "spec.bringFromDesign": { zh: "从设计页带入", en: "Bring from design" },
  "spec.maxMismatches": {
    zh: "最大非特异性差异数",
    en: "Max non-specific differences",
  },
  "spec.runCheck": { zh: "运行检查", en: "Run Check" },
  "spec.checking": { zh: "检查中...", en: "Checking..." },
  "spec.enterSeq": {
    zh: "输入引物和模板序列以开始检查。",
    en: "Enter primer and template sequences to run the check.",
  },
  "spec.totalSites": { zh: "结合位点总数", en: "Total binding sites" },
  "spec.forwardSites": { zh: "正链位点", en: "Forward sites" },
  "spec.reverseSites": { zh: "负链位点", en: "Reverse sites" },
  "spec.primerTm": { zh: "引物 Tm", en: "Primer Tm" },
  "spec.primerTmSource": { zh: "Tm 来源", en: "Tm source" },
  "spec.iupacModel": {
    zh: "匹配模型：IUPAC / N 通配",
    en: "Match model: IUPAC / N wildcard",
  },
  "spec.invalidBases": { zh: "被排除的字符", en: "Excluded characters" },
  "spec.bindingSites": { zh: "结合位点列表", en: "Binding sites" },
  "spec.colPosition": { zh: "位置", en: "Position" },
  "spec.colStrand": { zh: "链", en: "Strand" },
  "spec.colMismatches": { zh: "非特异性差异", en: "Non-specific differences" },
  "spec.colSeed": {
    zh: "3′ seed 非特异性差异",
    en: "3′ seed non-specific differences",
  },
  "spec.colMismatchPositions": {
    zh: "非特异性差异位置",
    en: "Non-specific difference positions",
  },
  "spec.colSeq": { zh: "匹配序列", en: "Matched seq" },
  "spec.uniqueSite": {
    zh: "唯一结合位点 — 特异性良好。",
    en: "Unique binding site — good specificity.",
  },
  "spec.multipleSites": {
    zh: "发现多个结合位点，存在非特异扩增风险。",
    en: "Multiple binding sites detected — risk of non-specific amplification.",
  },
  "spec.templateLen": { zh: "模板长度", en: "Template length" },
  "spec.blastTitle": {
    zh: "全基因组特异性检查",
    en: "Genome-wide specificity",
  },
  "spec.blastHint": {
    zh: "使用本地 NCBI BLAST+ blastn-short 扫描模板库，按正反向引物组合报告潜在扩增子。",
    en: "Use local NCBI BLAST+ blastn-short against a Template Library reference and report potential amplicons from primer pairs.",
  },
  "spec.blastUnavailable": {
    zh: "NCBI BLAST+ 不可用",
    en: "NCBI BLAST+ is unavailable",
  },
  "spec.blastGenome": { zh: "参考模板", en: "Reference template" },
  "spec.blastSelectGenome": {
    zh: "选择模板库中的基因组",
    en: "Select a Template Library genome",
  },
  "spec.blastChooseGenome": {
    zh: "请选择一个模板库基因组。",
    en: "Select a Template Library genome first.",
  },
  "spec.blastLeftPrimer": { zh: "正向引物", en: "Forward primer" },
  "spec.blastRightPrimer": { zh: "反向引物", en: "Reverse primer" },
  "spec.blastPrimerRequired": {
    zh: "请输入至少 8 bp 的正向和反向引物。",
    en: "Enter forward and reverse primers with at least 8 bp each.",
  },
  "spec.blastAmpliconBounds": {
    zh: "最小扩增子长度不能大于最大长度。",
    en: "Minimum amplicon length cannot exceed maximum.",
  },
  "spec.blastWordSizeTooLarge": {
    zh: "word size 不能大于较短引物长度。",
    en: "Word size cannot exceed the shorter primer length.",
  },
  "spec.blastWordSize": { zh: "BLAST word size", en: "BLAST word size" },
  "spec.blastMaxMismatches": {
    zh: "最大非特异性差异数",
    en: "Max non-specific differences",
  },
  "spec.blastSiteLimit": {
    zh: "每条引物最大命中数",
    en: "Max hits per primer",
  },
  "spec.blastEvalue": { zh: "E-value", en: "E-value" },
  "spec.blastMinAmplicon": { zh: "最小扩增子长度", en: "Min amplicon length" },
  "spec.blastMaxAmplicon": { zh: "最大扩增子长度", en: "Max amplicon length" },
  "spec.blastThreads": { zh: "线程数", en: "Threads" },
  "spec.blastMaxHsps": { zh: "每个命中的最大 HSP", en: "Max HSPs per hit" },
  "spec.blastQueryCoverage": {
    zh: "最低 query 覆盖率 (%)",
    en: "Min query coverage (%)",
  },
  "spec.blastDust": { zh: "低复杂度过滤", en: "Low-complexity filter" },
  "spec.blastStrand": { zh: "搜索链方向", en: "Search strand" },
  "spec.blastMoreOptions": { zh: "更多 BLAST 参数", en: "More BLAST options" },
  "spec.blastRun": { zh: "运行 NCBI BLAST+", en: "Run NCBI BLAST+" },
  "spec.blastRunning": { zh: "BLAST+ 运行中...", en: "BLAST+ running..." },
  "spec.blastJobStatus": { zh: "任务状态", en: "Job status" },
  "spec.blastResults": { zh: "NCBI BLAST+ 结果", en: "NCBI BLAST+ results" },
  "spec.blastPairs": { zh: "引物对", en: "Pairs" },
  "spec.blastSpecific": { zh: "特异", en: "Specific" },
  "spec.blastOffTarget": { zh: "潜在非特异", en: "Potential off-target" },
  "spec.blastLeftHits": { zh: "正向命中", en: "forward hits" },
  "spec.blastRightHits": { zh: "反向命中", en: "reverse hits" },
  "spec.blastAmplicons": { zh: "扩增子", en: "amplicons" },
  "spec.blastJobFailed": { zh: "BLAST 任务失败", en: "BLAST job failed" },
  "spec.blastBindingSites": {
    zh: "非特异性结合位点",
    en: "Non-specific binding sites",
  },
  "spec.blastNoAmplicon": {
    zh: "未形成成对扩增子，但仍存在单引物命中。",
    en: "No paired amplicon was formed, but single-primer hits were found.",
  },
  "spec.blastStatus": { zh: "配对状态", en: "Pair status" },
  "spec.blastSeed": {
    zh: "3′ seed 非特异性证据",
    en: "3′ seed non-specificity evidence",
  },
  "spec.blastScope": {
    zh: "范围：全基因组；仅统计同序列正/负链成对扩增子",
    en: "Scope: whole genome; only same-sequence forward/reverse amplicons",
  },
  "spec.localTemplateResults": {
    zh: "当前序列特异性检查",
    en: "Current-template specificity check",
  },
  "spec.localTemplatePass": { zh: "检查完成", en: "Check complete" },
  "spec.localTemplateReview": { zh: "需复核", en: "Review needed" },
  "spec.localTemplateOnly": {
    zh: "范围仅限当前输入序列，不代表全基因组验证。",
    en: "This check covers only the current input sequence; it is not a genome-wide verification.",
  },
  "spec.blastIncomplete": { zh: "不完整配对", en: "Incomplete pairs" },
  "spec.blastEvidenceSummary": { zh: "证据摘要", en: "Evidence summary" },
  "spec.blastExactHits": { zh: "精确", en: "exact" },
  "spec.blastStatusSingleAmplicon": { zh: "单一扩增子", en: "Single amplicon" },
  "spec.blastStatusMultipleAmplicons": {
    zh: "多个扩增子",
    en: "Multiple amplicons",
  },
  "spec.blastStatusIncompletePair": {
    zh: "引物对不完整",
    en: "Incomplete pair",
  },
  "spec.blastStatusMultipleBindingSites": {
    zh: "多个结合位点",
    en: "Multiple binding sites",
  },
  "spec.blastStatusNoOrientedAmplicon": {
    zh: "无方向匹配扩增子",
    en: "No oriented amplicon",
  },
  "spec.blastOffTargetHits": { zh: "非特异命中", en: "non-specific hits" },
  "spec.blastMultipleBinding": { zh: "多位点", en: "multiple-site pairs" },
  "spec.blastTruncated": { zh: "可能截断", en: "possibly truncated" },
  "spec.blastOnTargetPairs": {
    zh: "期望目标产物",
    en: "Expected-target amplicons",
  },
  "spec.blastCoverage": { zh: "覆盖率", en: "coverage" },
  "spec.blastExpectedTarget": {
    zh: "期望目标证据",
    en: "Expected-target evidence",
  },
  "spec.bowtieTitle": {
    zh: "Bowtie 引物非特异性评分",
    en: "Bowtie primer non-specificity scoring",
  },
  "spec.bowtieHint": {
    zh: "每条引物单独匹配；0/1/2/3 个序列差异得分为 100/80/55/25，3′端最后 3 bp 出现差异额外扣 10 分。引物对按 10KB 产物距离执行 ÷2/÷4 修正。",
    en: "Match each primer independently: 0/1/2/3 sequence differences score 100/80/55/25; a difference in the final 3′ bases subtracts 10. Primer pairs use the ÷2/÷4 correction at the 10KB product-distance threshold.",
  },
  "spec.bowtieUnavailable": {
    zh: "Bowtie 1 不可用",
    en: "Bowtie 1 is unavailable",
  },
  "spec.bowtieScope": { zh: "范围", en: "Scope" },
  "spec.bowtieWindow": { zh: "10KB 窗口", en: "10KB window" },
  "spec.bowtieWholeGenome": { zh: "全基因组", en: "Whole genome" },
  "spec.bowtiePosition": {
    zh: "中心坐标（1-based）",
    en: "Center coordinate (1-based)",
  },
  "spec.bowtieExpectedProductSize": {
    zh: "预期产物大小（可选）",
    en: "Expected product size (optional)",
  },
  "spec.bowtieRun": { zh: "运行 Bowtie", en: "Run Bowtie" },
  "spec.bowtieAnalyze": { zh: "Bowtie 1 分析", en: "Bowtie 1 analysis" },
  "spec.bowtieRunning": { zh: "Bowtie 运行中...", en: "Bowtie running..." },
  "spec.dgExtendable": { zh: "可延伸", en: "extendable" },
  "spec.dgNotExtendable": { zh: "不可延伸", en: "not extendable" },
  "spec.dgUncalibrated": {
    zh: "启发式，未经湿实验校准",
    en: "heuristic; not wet-lab calibrated",
  },
  "spec.bowtieResults": { zh: "Bowtie 评分结果", en: "Bowtie scoring results" },
  "spec.bowtieLeftPrimer": { zh: "正向引物", en: "Forward primer" },
  "spec.bowtieRightPrimer": { zh: "反向引物", en: "Reverse primer" },
  "spec.bowtieMaxMismatches": {
    zh: "最大非特异性差异数（0-3）",
    en: "Max non-specific differences (0-3)",
  },
  "spec.bowtieSeqid": {
    zh: "染色体/序列 ID（可选）",
    en: "Chromosome/sequence ID (optional)",
  },
  "spec.bowtieDivisor": { zh: "距离修正 ÷", en: "Distance divisor" },
  "spec.bowtieScored": { zh: "已评分", en: "Scored" },
  "spec.bowtieWarning": { zh: "需要关注", en: "Review" },
  "spec.bowtieScoredPairs": { zh: "已评分配对", en: "Scored pairs" },
  "spec.bowtieWarningPairs": { zh: "需关注配对", en: "Pairs needing review" },
  "spec.bowtieJobFailed": { zh: "Bowtie 任务失败", en: "Bowtie job failed" },
  "spec.bowtiePairScore": { zh: "引物对评分", en: "Pair score" },
  "spec.bowtieLeftScore": { zh: "正向引物评分", en: "Forward score" },
  "spec.bowtieRightScore": { zh: "反向引物评分", en: "Reverse score" },
  "spec.bowtieMismatchRate": { zh: "非特异性率", en: "Non-specificity rate" },
  "spec.bowtieDistance": { zh: "产物距离", en: "Product distance" },
  "spec.bowtieHits": { zh: "命中位点", en: "hits" },
  "spec.bowtieFormula": {
    zh: "≤10KB：两条引物得分之和 ÷2；>10KB：得分之和 ÷4。",
    en: "≤10KB: sum of both primer scores ÷2; >10KB: sum ÷4.",
  },
  "spec.bowtieChooseGenome": {
    zh: "请选择一个已索引基因组。",
    en: "Select an indexed genome first.",
  },
  "spec.bowtiePrimerRequired": {
    zh: "请输入至少 8 bp 的正向和反向引物。",
    en: "Enter forward and reverse primers with at least 8 bp each.",
  },

  // Sequence template save ("save as template" journey)
  "template.saveTitle": { zh: "保存为模板", en: "Save as template" },
  "template.nameLabel": { zh: "模板名称", en: "Template name" },
  "template.namePlaceholder": {
    zh: "Template YYYYMMDD-HHmm",
    en: "Template YYYYMMDD-HHmm",
  },
  "template.save": { zh: "保存", en: "Save" },
  "template.cancel": { zh: "取消", en: "Cancel" },
  "template.saved": { zh: "模板已保存。", en: "Template saved." },
  "template.saveFailed": {
    zh: "保存模板失败。",
    en: "Failed to save template.",
  },
  "template.nameRequired": {
    zh: "请输入模板名称。",
    en: "Enter a template name.",
  },
};

const LanguageContext = createContext({
  language: "zh",
  setLanguage: () => {},
  t: (key) => key,
});

function readStoredLanguage() {
  if (typeof window === "undefined") return "zh";
  try {
    const stored = window.localStorage.getItem("primer3-language");
    if (stored === "zh" || stored === "en") return stored;
  } catch {
    /* ignore */
  }
  // Auto-detect from navigator
  const nav = typeof navigator !== "undefined" ? navigator.language || "" : "";
  return nav.toLowerCase().startsWith("zh") ? "zh" : "en";
}

export function LanguageProvider({ children, initialLang }) {
  const [language, setLanguageState] = useState(
    () => initialLang || readStoredLanguage(),
  );

  useEffect(() => {
    try {
      window.localStorage.setItem("primer3-language", language);
    } catch {
      /* ignore */
    }
    document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
  }, [language]);

  const setLanguage = useCallback((lang) => {
    if (lang !== "zh" && lang !== "en") return;
    setLanguageState(lang);
  }, []);

  const t = useCallback(
    (key, vars) => {
      const entry = STRINGS[key];
      let text = entry ? (entry[language] ?? entry.en ?? entry.zh ?? key) : key;
      if (vars && typeof vars === "object") {
        Object.entries(vars).forEach(([k, v]) => {
          // A replacer function, not a string: `$&`, ``$` `` and `$'` inside a
          // substituted value are replacement patterns for String.replace and
          // would corrupt the rendered message with template fragments.
          text = text.replace(new RegExp(`\\{${k}\\}`, "g"), () => String(v));
        });
      }
      return text;
    },
    [language],
  );

  const value = useMemo(
    () => ({ language, setLanguage, t }),
    [language, setLanguage, t],
  );

  return (
    <LanguageContext.Provider value={value}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useI18n() {
  return useContext(LanguageContext);
}

/** Shortcut hook for the translate function. */
export function useT() {
  return useContext(LanguageContext).t;
}

export const t = (key, lang = "zh") => {
  const entry = STRINGS[key];
  return entry ? (entry[lang] ?? entry.en ?? key) : key;
};

export { STRINGS };
export default LanguageContext;
