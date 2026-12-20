const p = (names, type) => names.map((name) => [name, type])

export const DESIGN_PARAM_SECTIONS = [
  {
    id: "sequence",
    title: { zh: "SEQUENCE 输入参数", en: "SEQUENCE input args" },
    target: "seq_args",
    params: [
      ...p(["SEQUENCE_ID"], "text"),
      ...p(["SEQUENCE_TEMPLATE"], "sequence"),
      ...p(["SEQUENCE_INCLUDED_REGION", "SEQUENCE_TARGET"], "interval"),
      ...p(["SEQUENCE_EXCLUDED_REGION", "SEQUENCE_INTERNAL_EXCLUDED_REGION"], "interval-list"),
      ...p(["SEQUENCE_PRIMER_PAIR_OK_REGION_LIST"], "quad-list"),
      ...p(["SEQUENCE_OVERLAP_JUNCTION_LIST", "SEQUENCE_INTERNAL_OVERLAP_JUNCTION_LIST"], "int-list"),
      ...p(["SEQUENCE_PRIMER", "SEQUENCE_PRIMER_REVCOMP", "SEQUENCE_INTERNAL_OLIGO"], "sequence"),
      ...p(["SEQUENCE_OVERHANG_LEFT", "SEQUENCE_OVERHANG_RIGHT"], "text"),
      ...p(["SEQUENCE_QUALITY"], "int-list"),
      ...p([
        "SEQUENCE_FORCE_LEFT_START",
        "SEQUENCE_FORCE_LEFT_END",
        "SEQUENCE_FORCE_RIGHT_START",
        "SEQUENCE_FORCE_RIGHT_END",
        "SEQUENCE_START_CODON_POSITION",
      ], "integer"),
      ...p(["SEQUENCE_START_CODON_SEQUENCE"], "text"),
    ],
  },
  {
    id: "task",
    title: { zh: "任务与返回", en: "Task and return" },
    target: "global_args",
    params: [
      ...p(["PRIMER_TASK"], "text"),
      ...p([
        "PRIMER_PICK_LEFT_PRIMER",
        "PRIMER_PICK_RIGHT_PRIMER",
        "PRIMER_PICK_INTERNAL_OLIGO",
        "PRIMER_PICK_ANYWAY",
        "PRIMER_EXPLAIN_FLAG",
        "PRIMER_SHOW_OLIGO_PROBLEMS",
        "PRIMER_LIBERAL_BASE",
        "PRIMER_LIB_AMBIGUITY_CODES_CONSENSUS",
        "PRIMER_LOWERCASE_MASKING",
        "PRIMER_SECONDARY_STRUCTURE_ALIGNMENT",
      ], "boolean"),
      ...p(["PRIMER_NUM_RETURN", "PRIMER_FIRST_BASE_INDEX"], "integer"),
      ...p(["PRIMER_LEFT_INPUT", "PRIMER_RIGHT_INPUT", "PRIMER_INTERNAL_OLIGO_INPUT"], "sequence"),
      ...p([
        "PRIMER_MUST_MATCH_FIVE_PRIME",
        "PRIMER_MUST_MATCH_THREE_PRIME",
        "PRIMER_INTERNAL_MUST_MATCH_FIVE_PRIME",
        "PRIMER_INTERNAL_MUST_MATCH_THREE_PRIME",
      ], "text"),
    ],
  },
  {
    id: "primer",
    title: { zh: "外侧引物约束", en: "Primer constraints" },
    target: "global_args",
    params: [
      ...p(["PRIMER_MIN_SIZE", "PRIMER_OPT_SIZE", "PRIMER_MAX_SIZE"], "integer"),
      ...p(["PRIMER_MIN_TM", "PRIMER_OPT_TM", "PRIMER_MAX_TM"], "number"),
      ...p(["PRIMER_MIN_GC", "PRIMER_OPT_GC_PERCENT", "PRIMER_MAX_GC"], "number"),
      ...p([
        "PRIMER_GC_CLAMP",
        "PRIMER_MAX_END_GC",
        "PRIMER_MAX_NS_ACCEPTED",
        "PRIMER_MAX_POLY_X",
        "PRIMER_MIN_THREE_PRIME_DISTANCE",
        "PRIMER_MIN_LEFT_THREE_PRIME_DISTANCE",
        "PRIMER_MIN_RIGHT_THREE_PRIME_DISTANCE",
      ], "integer"),
      ...p(["PRIMER_PAIR_MAX_DIFF_TM", "PRIMER_MAX_END_STABILITY"], "number"),
      ...p(["PRIMER_MIN_BOUND", "PRIMER_OPT_BOUND", "PRIMER_MAX_BOUND"], "number"),
    ],
  },
  {
    id: "product",
    title: { zh: "产物与 junction", en: "Product and junctions" },
    target: "global_args",
    params: [
      ...p(["PRIMER_PRODUCT_SIZE_RANGE"], "range-list"),
      ...p(["PRIMER_PRODUCT_OPT_SIZE"], "integer"),
      ...p(["PRIMER_PRODUCT_MIN_TM", "PRIMER_PRODUCT_OPT_TM", "PRIMER_PRODUCT_MAX_TM"], "number"),
      ...p(["PRIMER_MIN_5_PRIME_OVERLAP_OF_JUNCTION", "PRIMER_MIN_3_PRIME_OVERLAP_OF_JUNCTION"], "integer"),
      ...p(["PRIMER_INSIDE_PENALTY", "PRIMER_OUTSIDE_PENALTY"], "number"),
    ],
  },
  {
    id: "chemistry",
    title: { zh: "Tm 公式与反应体系", en: "Tm model and chemistry" },
    target: "global_args",
    params: [
      ...p(["PRIMER_TM_FORMULA", "PRIMER_SALT_CORRECTIONS"], "integer"),
      ...p([
        "PRIMER_SALT_MONOVALENT",
        "PRIMER_SALT_DIVALENT",
        "PRIMER_DNTP_CONC",
        "PRIMER_DNA_CONC",
        "PRIMER_DMSO_CONC",
        "PRIMER_DMSO_FACTOR",
        "PRIMER_FORMAMIDE_CONC",
        "PRIMER_ANNEALING_TEMP",
      ], "number"),
      ...p(["PRIMER_THERMODYNAMIC_OLIGO_ALIGNMENT", "PRIMER_THERMODYNAMIC_TEMPLATE_ALIGNMENT"], "boolean"),
      ...p(["PRIMER_THERMODYNAMIC_PARAMETERS_PATH"], "text"),
    ],
  },
  {
    id: "structure",
    title: { zh: "二级结构与非特异性引发限制", en: "Structure and mispriming limits" },
    target: "global_args",
    params: [
      ...p([
        "PRIMER_MAX_SELF_ANY",
        "PRIMER_MAX_SELF_END",
        "PRIMER_PAIR_MAX_COMPL_ANY",
        "PRIMER_PAIR_MAX_COMPL_END",
        "PRIMER_MAX_SELF_ANY_TH",
        "PRIMER_MAX_SELF_END_TH",
        "PRIMER_PAIR_MAX_COMPL_ANY_TH",
        "PRIMER_PAIR_MAX_COMPL_END_TH",
        "PRIMER_MAX_HAIRPIN_TH",
        "PRIMER_MAX_TEMPLATE_MISPRIMING",
        "PRIMER_PAIR_MAX_TEMPLATE_MISPRIMING",
        "PRIMER_MAX_TEMPLATE_MISPRIMING_TH",
        "PRIMER_PAIR_MAX_TEMPLATE_MISPRIMING_TH",
        "PRIMER_MAX_LIBRARY_MISPRIMING",
        "PRIMER_PAIR_MAX_LIBRARY_MISPRIMING",
      ], "number"),
      ...p(["PRIMER_MISPRIMING_LIBRARY"], "text"),
    ],
  },
  {
    id: "masking",
    title: { zh: "模板 masking", en: "Template masking" },
    target: "global_args",
    params: [
      ...p(["PRIMER_MASK_TEMPLATE", "PRIMER_MASK_5P_DIRECTION", "PRIMER_MASK_3P_DIRECTION"], "boolean"),
      ...p(["PRIMER_MASK_KMERLIST_PATH", "PRIMER_MASK_KMERLIST_PREFIX"], "text"),
      ...p(["PRIMER_MASK_FAILURE_RATE"], "number"),
    ],
  },
  {
    id: "quality",
    title: { zh: "测序质量", en: "Sequence quality" },
    target: "global_args",
    params: [
      ...p(["PRIMER_MIN_QUALITY", "PRIMER_MIN_END_QUALITY", "PRIMER_QUALITY_RANGE_MIN", "PRIMER_QUALITY_RANGE_MAX"], "integer"),
    ],
  },
  {
    id: "internal",
    title: { zh: "Internal oligo", en: "Internal oligo" },
    target: "global_args",
    params: [
      ...p(["PRIMER_INTERNAL_MIN_SIZE", "PRIMER_INTERNAL_OPT_SIZE", "PRIMER_INTERNAL_MAX_SIZE"], "integer"),
      ...p(["PRIMER_INTERNAL_MIN_TM", "PRIMER_INTERNAL_OPT_TM", "PRIMER_INTERNAL_MAX_TM"], "number"),
      ...p(["PRIMER_INTERNAL_MIN_GC", "PRIMER_INTERNAL_OPT_GC_PERCENT", "PRIMER_INTERNAL_MAX_GC"], "number"),
      ...p([
        "PRIMER_INTERNAL_MAX_NS_ACCEPTED",
        "PRIMER_INTERNAL_MAX_POLY_X",
        "PRIMER_INTERNAL_OLIGO_MAX_POLY_X",
        "PRIMER_INTERNAL_MIN_THREE_PRIME_DISTANCE",
        "PRIMER_INTERNAL_MIN_QUALITY",
      ], "integer"),
      ...p([
        "PRIMER_INTERNAL_MAX_SELF_ANY",
        "PRIMER_INTERNAL_MAX_SELF_END",
        "PRIMER_INTERNAL_MAX_SELF_ANY_TH",
        "PRIMER_INTERNAL_MAX_SELF_END_TH",
        "PRIMER_INTERNAL_MAX_HAIRPIN_TH",
        "PRIMER_INTERNAL_MAX_LIBRARY_MISHYB",
        "PRIMER_INTERNAL_MIN_BOUND",
        "PRIMER_INTERNAL_OPT_BOUND",
        "PRIMER_INTERNAL_MAX_BOUND",
      ], "number"),
      ...p([
        "PRIMER_INTERNAL_SALT_MONOVALENT",
        "PRIMER_INTERNAL_SALT_DIVALENT",
        "PRIMER_INTERNAL_DNTP_CONC",
        "PRIMER_INTERNAL_DNA_CONC",
        "PRIMER_INTERNAL_DMSO_CONC",
        "PRIMER_INTERNAL_DMSO_FACTOR",
        "PRIMER_INTERNAL_FORMAMIDE_CONC",
      ], "number"),
      ...p(["PRIMER_INTERNAL_MISHYB_LIBRARY"], "text"),
    ],
  },
  {
    id: "weights",
    title: { zh: "Penalty 权重", en: "Penalty weights" },
    target: "global_args",
    params: [
      ...p([
        "PRIMER_WT_SIZE_LT",
        "PRIMER_WT_SIZE_GT",
        "PRIMER_WT_TM_LT",
        "PRIMER_WT_TM_GT",
        "PRIMER_WT_GC_PERCENT_LT",
        "PRIMER_WT_GC_PERCENT_GT",
        "PRIMER_WT_SELF_ANY",
        "PRIMER_WT_SELF_END",
        "PRIMER_WT_SELF_ANY_TH",
        "PRIMER_WT_SELF_END_TH",
        "PRIMER_WT_HAIRPIN_TH",
        "PRIMER_WT_NUM_NS",
        "PRIMER_WT_LIBRARY_MISPRIMING",
        "PRIMER_WT_TEMPLATE_MISPRIMING",
        "PRIMER_WT_TEMPLATE_MISPRIMING_TH",
        "PRIMER_WT_SEQ_QUAL",
        "PRIMER_WT_END_QUAL",
        "PRIMER_WT_POS_PENALTY",
        "PRIMER_WT_END_STABILITY",
        "PRIMER_WT_BOUND_LT",
        "PRIMER_WT_BOUND_GT",
        "PRIMER_WT_MASK_FAILURE_RATE",
      ], "number"),
      ...p([
        "PRIMER_PAIR_WT_PRODUCT_SIZE_LT",
        "PRIMER_PAIR_WT_PRODUCT_SIZE_GT",
        "PRIMER_PAIR_WT_PRODUCT_TM_LT",
        "PRIMER_PAIR_WT_PRODUCT_TM_GT",
        "PRIMER_PAIR_WT_DIFF_TM",
        "PRIMER_PAIR_WT_COMPL_ANY",
        "PRIMER_PAIR_WT_COMPL_END",
        "PRIMER_PAIR_WT_COMPL_ANY_TH",
        "PRIMER_PAIR_WT_COMPL_END_TH",
        "PRIMER_PAIR_WT_TEMPLATE_MISPRIMING",
        "PRIMER_PAIR_WT_TEMPLATE_MISPRIMING_TH",
        "PRIMER_PAIR_WT_LIBRARY_MISPRIMING",
        "PRIMER_PAIR_WT_IO_PENALTY",
        "PRIMER_PAIR_WT_PR_PENALTY",
      ], "number"),
      ...p([
        "PRIMER_INTERNAL_WT_SIZE_LT",
        "PRIMER_INTERNAL_WT_SIZE_GT",
        "PRIMER_INTERNAL_WT_TM_LT",
        "PRIMER_INTERNAL_WT_TM_GT",
        "PRIMER_INTERNAL_WT_GC_PERCENT_LT",
        "PRIMER_INTERNAL_WT_GC_PERCENT_GT",
        "PRIMER_INTERNAL_WT_SELF_ANY",
        "PRIMER_INTERNAL_WT_SELF_END",
        "PRIMER_INTERNAL_WT_SELF_ANY_TH",
        "PRIMER_INTERNAL_WT_SELF_END_TH",
        "PRIMER_INTERNAL_WT_HAIRPIN_TH",
        "PRIMER_INTERNAL_WT_NUM_NS",
        "PRIMER_INTERNAL_WT_LIBRARY_MISHYB",
        "PRIMER_INTERNAL_WT_SEQ_QUAL",
        "PRIMER_INTERNAL_WT_END_QUAL",
        "PRIMER_INTERNAL_WT_BOUND_LT",
        "PRIMER_INTERNAL_WT_BOUND_GT",
      ], "number"),
    ],
  },
]

export const DESIGN_PARAM_DEFS = Object.fromEntries(
  DESIGN_PARAM_SECTIONS.flatMap((section) => (
    section.params.map(([name, type]) => [name, { ...section, name, type }])
  )),
)

const EXACT_HELP = {
  SEQUENCE_ID: {
    zh: "样本/模板编号，只用于标识输出结果和批量记录，不影响引物计算。旧版 tag PRIMER_SEQUENCE_ID 在这里等价于本字段。",
    en: "Sample/template identifier used to label output and batch records; it does not affect primer picking. Legacy PRIMER_SEQUENCE_ID maps to this field.",
    example: "geneA_exon2",
  },
  SEQUENCE_TEMPLATE: {
    zh: "用于设计的模板 DNA。留空时网页会使用上方主序列；填写后会覆盖主序列提交给 Primer3。",
    en: "Template DNA used for design. If empty, the main sequence above is used; if filled, it overrides the main sequence.",
    example: "ATGCGT...",
  },
  PRIMER_SEQUENCE_ID: {
    zh: "旧版兼容名，不是新版 global 参数。请使用 SEQUENCE_ID；网页会把旧值转成 SEQUENCE_ID。",
    en: "Legacy compatibility name, not a modern global arg. Use SEQUENCE_ID; the web app maps old values to SEQUENCE_ID.",
    example: "geneA_exon2",
  },
  SEQUENCE_INCLUDED_REGION: {
    zh: "限定 Primer3 只在模板的这一段内选引物。格式是 start,length，坐标从 0 开始。",
    en: "Restricts Primer3 to pick primers inside this template interval. Format: start,length; 0-based.",
    example: "100,600",
  },
  SEQUENCE_TARGET: {
    zh: "必须被扩增产物覆盖的目标区域，例如突变位点、外显子或插入片段。格式 start,length。",
    en: "Region that must be included in the amplicon, such as a mutation, exon, or insert. Format: start,length.",
    example: "240,30",
  },
  SEQUENCE_EXCLUDED_REGION: {
    zh: "禁止引物落入的模板区段，可填多个，用分号分隔。常用于避开低复杂度、SNP 或重复区域。",
    en: "Template intervals where primers must not bind; separate multiple intervals with semicolons. Useful for low-complexity, SNP, or repeat regions.",
    example: "50,20; 410,35",
  },
  SEQUENCE_INTERNAL_EXCLUDED_REGION: {
    zh: "禁止 internal oligo/probe 落入的区段；只在启用 internal oligo 时生效。",
    en: "Intervals where internal oligos/probes cannot bind; only applies when internal oligo picking is enabled.",
    example: "120,25",
  },
  SEQUENCE_PRIMER_PAIR_OK_REGION_LIST: {
    zh: "限制左右引物各自允许的窗口。每组为 left_start,left_len,right_start,right_len；多组用分号分隔。",
    en: "Allowed windows for left and right primers. Each tuple is left_start,left_len,right_start,right_len; separate tuples with semicolons.",
    example: "80,120,420,160",
  },
  SEQUENCE_OVERLAP_JUNCTION_LIST: {
    zh: "要求外侧引物跨越指定 junction 坐标，适合剪接、融合或拼接验证。",
    en: "Requires outer primers to overlap listed junction coordinates; useful for splice, fusion, or assembly checks.",
    example: "150 320",
  },
  SEQUENCE_INTERNAL_OVERLAP_JUNCTION_LIST: {
    zh: "要求 internal oligo/probe 跨越指定 junction 坐标。",
    en: "Requires internal oligo/probe to overlap listed junction coordinates.",
    example: "150 320",
  },
  SEQUENCE_PRIMER: {
    zh: "固定左侧/正向引物序列；Primer3 只检查或搭配该引物，不再重新挑选左引物。",
    en: "Fixed left/forward primer sequence; Primer3 checks or pairs this primer instead of picking a new left primer.",
    example: "GTAAAACGACGGCCAGT",
  },
  SEQUENCE_PRIMER_REVCOMP: {
    zh: "固定右侧/反向引物序列，按 5'→3' 填写；Primer3 只检查或搭配该右引物。",
    en: "Fixed right/reverse primer sequence, entered 5' to 3'; Primer3 checks or pairs this primer instead of picking a new right primer.",
    example: "CAGGAAACAGCTATGAC",
  },
  SEQUENCE_INTERNAL_OLIGO: {
    zh: "固定 internal oligo/probe 序列；用于 qPCR 探针或杂交探针检查。",
    en: "Fixed internal oligo/probe sequence for qPCR probe or hybridization-probe checking.",
    example: "ACGTACGTACGT",
  },
  SEQUENCE_QUALITY: {
    zh: "每个模板碱基的质量值列表；配合质量阈值参数让低质量区域不容易被选为引物。",
    en: "Per-base template quality list; works with quality thresholds so low-quality regions are avoided.",
    example: "40 40 35 20",
  },
  SEQUENCE_START_CODON_POSITION: {
    zh: "起始密码子位置，用于必须围绕 CDS 起点设计的任务。",
    en: "Start-codon position for tasks that design around the CDS start.",
    example: "123",
  },
  SEQUENCE_START_CODON_SEQUENCE: {
    zh: "起始密码子序列，通常保持 ATG；仅在相关 CDS 任务中使用。",
    en: "Start-codon sequence, usually ATG; used only by related CDS tasks.",
    example: "ATG",
  },
  PRIMER_TASK: {
    zh: "设计任务模式，决定是挑选新引物、检查固定引物、挑选测序引物还是挑选列表。",
    en: "Design task mode: pick new primers, check fixed primers, pick sequencing primers, or produce primer lists.",
    example: "generic",
  },
  PRIMER_PICK_LEFT_PRIMER: {
    zh: "是否设计/返回左引物。设为 0 时不会挑选新的左引物。",
    en: "Whether to design/return a left primer. Set 0 to disable left-primer picking.",
    example: "1",
  },
  PRIMER_PICK_RIGHT_PRIMER: {
    zh: "是否设计/返回右引物。设为 0 时不会挑选新的右引物。",
    en: "Whether to design/return a right primer. Set 0 to disable right-primer picking.",
    example: "1",
  },
  PRIMER_PICK_INTERNAL_OLIGO: {
    zh: "是否同时设计 internal oligo/probe；qPCR 探针设计需要打开。",
    en: "Whether to also design an internal oligo/probe; enable for qPCR probe design.",
    example: "0",
  },
  PRIMER_NUM_RETURN: {
    zh: "返回候选引物对数量。数值越大，计算和结果列表越多。",
    en: "Number of primer pairs to return. Larger values produce more candidates and more work.",
    example: "5",
  },
  PRIMER_FIRST_BASE_INDEX: {
    zh: "输出坐标的起始编号。0 表示程序坐标，1 表示更接近人工读序列的坐标。",
    en: "First coordinate index in output. 0 is program-style; 1 is human sequence-style.",
    example: "0",
  },
  PRIMER_PRODUCT_SIZE_RANGE: {
    zh: "允许扩增产物长度范围。可填多个区间，Primer3 会优先在这些范围内找组合。",
    en: "Allowed amplicon size range. Multiple intervals are supported; Primer3 searches within them.",
    example: "80-200 300-500",
  },
  PRIMER_THERMODYNAMIC_PARAMETERS_PATH: {
    zh: "Primer3 热力学参数文件目录。通常不用改；只有自定义 thermodynamic config 时填写。",
    en: "Primer3 thermodynamic parameter directory. Usually unchanged; set only for custom thermodynamic config.",
    example: "/path/to/primer3_config",
  },
  PRIMER_MISPRIMING_LIBRARY: {
    zh: "误引发库名称/路径。当前网页推荐在 misprime_lib JSON 中直接上传字典式序列库。",
    en: "Mispriming-library name/path. In this web app, prefer the misprime_lib JSON dictionary.",
    example: "HUMAN",
  },
  PRIMER_INTERNAL_MISHYB_LIBRARY: {
    zh: "internal oligo 错误杂交库名称/路径。当前网页推荐在 mishyb_lib JSON 中直接上传字典式序列库。",
    en: "Internal-oligo mishybridization library name/path. In this web app, prefer the mishyb_lib JSON dictionary.",
    example: "probe_repeats",
  },
}

export function designParamHelp(name, type, language) {
  const exact = EXACT_HELP[name]
  if (exact) return {
    text: exact[language] || exact.zh,
    example: exact.example,
  }
  return fallbackHelp(name, type, language)
}

export function parsePrimer3Value(type, rawValue) {
  const value = String(rawValue ?? "").trim()
  if (!value) return undefined
  if (type === "boolean") return ["1", "true", "yes", "on"].includes(value.toLowerCase()) ? 1 : 0
  if (type === "integer") return numberOrUndefined(Number.parseInt(value, 10))
  if (type === "number") return numberOrUndefined(Number.parseFloat(value))
  if (type === "interval") return parseNumberPair(value, /[-,，\s]+/)
  if (type === "interval-list") return value.split(";").map((item) => parseNumberPair(item, /[-,，\s]+/)).filter(Boolean)
  if (type === "range-list") return value.split(/[; ]+/).map((item) => parseNumberPair(item, /[-,，\s]+/)).filter(Boolean)
  if (type === "quad-list") return value.split(";").map((item) => item.split(/[-,，\s]+/).filter(Boolean).map(Number)).filter((item) => item.length === 4 && item.every((n) => !Number.isNaN(n)))
  if (type === "int-list") return value.split(/[-,，\s]+/).filter(Boolean).map(Number).filter((n) => !Number.isNaN(n))
  if (type === "json-object") {
    const parsed = JSON.parse(value)
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : undefined
  }
  return value
}

function fallbackHelp(name, type, language) {
  const zh = fallbackZh(name, type)
  const en = fallbackEn(name, type)
  return {
    text: language === "en" ? en : zh,
    example: exampleForType(type),
  }
}

function fallbackZh(name, type) {
  if (name.startsWith("SEQUENCE_FORCE_LEFT")) return "强制左引物起点或终点到指定坐标，用于必须使用固定位置的设计。"
  if (name.startsWith("SEQUENCE_FORCE_RIGHT")) return "强制右引物起点或终点到指定坐标，用于必须使用固定位置的设计。"
  if (name.includes("_MIN_SIZE")) return "最小长度限制，Primer3 不会返回短于该值的寡核苷酸。"
  if (name.includes("_OPT_SIZE")) return "理想长度，偏离该值会增加 penalty。"
  if (name.includes("_MAX_SIZE")) return "最大长度限制，Primer3 不会返回长于该值的寡核苷酸。"
  if (name.includes("_MIN_TM")) return "最低 Tm 限制，低于该值会被过滤或显著扣分。"
  if (name.includes("_OPT_TM")) return "理想 Tm，越接近该值 penalty 越低。"
  if (name.includes("_MAX_TM")) return "最高 Tm 限制，高于该值会被过滤或显著扣分。"
  if (name.includes("_MIN_GC")) return "最低 GC 百分比限制。"
  if (name.includes("_OPT_GC_PERCENT")) return "理想 GC 百分比，用于 penalty 评分。"
  if (name.includes("_MAX_GC")) return "最高 GC 百分比限制。"
  if (name.includes("_SALT_") || name.includes("_DNTP_") || name.includes("_DNA_CONC") || name.includes("_DMSO") || name.includes("_FORMAMIDE")) return "反应体系浓度参数，会影响 Tm 和热力学计算。"
  if (name.includes("_SELF_ANY")) return "限制寡核苷酸任意位置自互补，数值越小越严格。"
  if (name.includes("_SELF_END")) return "限制 3' 端自互补，直接影响二聚体风险，数值越小越严格。"
  if (name.includes("_HAIRPIN")) return "限制发卡结构稳定性，数值越小越严格。"
  if (name.includes("_TEMPLATE_MISPRIMING")) return "限制与模板或误引发库的非目标结合风险。"
  if (name.includes("_LIBRARY_MISPRIMING") || name.includes("_LIBRARY_MISHYB")) return "限制与外部库序列的误引发或错误杂交风险。"
  if (name.includes("_WT_")) return "penalty 权重；值越大，Primer3 越不愿意接受对应偏差。"
  if (name.includes("_QUALITY")) return "测序质量相关阈值，用于避开低质量模板区域。"
  if (name.includes("_MASK")) return "模板 masking 参数，用于忽略或惩罚被屏蔽的重复/低复杂度区域。"
  if (name.includes("_MUST_MATCH")) return "要求引物 5' 或 3' 端匹配指定碱基模式。"
  if (type === "boolean") return "开关参数：1/true 启用，0/false 关闭。"
  if (type === "interval") return "区间参数，格式 start,length，坐标从 0 开始。"
  if (type === "interval-list") return "多区间参数，每个区间为 start,length，多个区间用分号分隔。"
  return "Primer3 可选参数；填写后会随 design_primers 一起提交，空值不提交。"
}

function fallbackEn(name, type) {
  if (name.startsWith("SEQUENCE_FORCE_LEFT")) return "Forces the left primer start or end to a coordinate for fixed-position designs."
  if (name.startsWith("SEQUENCE_FORCE_RIGHT")) return "Forces the right primer start or end to a coordinate for fixed-position designs."
  if (name.includes("_MIN_SIZE")) return "Minimum oligo length; Primer3 will not return oligos shorter than this."
  if (name.includes("_OPT_SIZE")) return "Optimum oligo length; deviation increases penalty."
  if (name.includes("_MAX_SIZE")) return "Maximum oligo length; Primer3 will not return oligos longer than this."
  if (name.includes("_MIN_TM")) return "Minimum Tm threshold; lower candidates are filtered or penalized."
  if (name.includes("_OPT_TM")) return "Optimum Tm; candidates closer to this value score better."
  if (name.includes("_MAX_TM")) return "Maximum Tm threshold; higher candidates are filtered or penalized."
  if (name.includes("_MIN_GC")) return "Minimum GC percentage threshold."
  if (name.includes("_OPT_GC_PERCENT")) return "Optimum GC percentage used for penalty scoring."
  if (name.includes("_MAX_GC")) return "Maximum GC percentage threshold."
  if (name.includes("_SALT_") || name.includes("_DNTP_") || name.includes("_DNA_CONC") || name.includes("_DMSO") || name.includes("_FORMAMIDE")) return "Reaction chemistry parameter that affects Tm and thermodynamic calculations."
  if (name.includes("_SELF_ANY")) return "Limits self-complementarity anywhere in the oligo; smaller is stricter."
  if (name.includes("_SELF_END")) return "Limits 3' self-complementarity and dimer risk; smaller is stricter."
  if (name.includes("_HAIRPIN")) return "Limits hairpin stability; smaller is stricter."
  if (name.includes("_TEMPLATE_MISPRIMING")) return "Limits non-target binding against the template or mispriming library."
  if (name.includes("_LIBRARY_MISPRIMING") || name.includes("_LIBRARY_MISHYB")) return "Limits mispriming or mishybridization against external library sequences."
  if (name.includes("_WT_")) return "Penalty weight; larger values make Primer3 less willing to accept that deviation."
  if (name.includes("_QUALITY")) return "Sequence-quality threshold used to avoid low-quality template regions."
  if (name.includes("_MASK")) return "Template masking parameter for repeated or low-complexity regions."
  if (name.includes("_MUST_MATCH")) return "Requires the 5' or 3' primer end to match a specified base pattern."
  if (type === "boolean") return "Switch argument: 1/true enables it, 0/false disables it."
  if (type === "interval") return "Interval argument, formatted as start,length with 0-based coordinates."
  if (type === "interval-list") return "Multi-interval argument; use start,length and separate intervals with semicolons."
  return "Optional Primer3 argument; filled values are submitted with design_primers and empty fields are omitted."
}

function exampleForType(type) {
  const examples = {
    text: "generic",
    integer: "1",
    number: "60.0",
    interval: "120,80",
    "interval-list": "120,80; 340,25",
    "range-list": "80-200 300-500",
    "quad-list": "80,120,420,160",
    "int-list": "150 320",
    sequence: "ATGC...",
  }
  return examples[type] || ""
}

function numberOrUndefined(value) {
  return Number.isNaN(value) ? undefined : value
}

function parseNumberPair(value, separator) {
  const parts = String(value || "").trim().split(separator).filter(Boolean).map(Number)
  return parts.length >= 2 && parts.every((item) => !Number.isNaN(item)) ? [parts[0], parts[1]] : undefined
}
