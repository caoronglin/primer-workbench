const p = (names, type) => names.map((name) => [name, type])

export const THERMO_API_PARAM_SECTIONS = [
  {
    id: "tm",
    title: { zh: "Tm 参数", en: "Tm arguments" },
    operations: ["calc_tm"],
    params: [
      ...p(["mv_conc", "dv_conc", "dntp_conc", "dna_conc", "dmso_conc", "dmso_fact", "formamide_conc", "annealing_temp_c"], "number"),
      ...p(["max_nn_length"], "integer"),
      ...p(["tm_method", "salt_corrections_method"], "text"),
    ],
  },
  {
    id: "structure",
    title: { zh: "结构参数", en: "Structure arguments" },
    operations: ["calc_hairpin", "calc_hairpin_tm", "calc_homodimer", "calc_homodimer_tm", "calc_heterodimer", "calc_heterodimer_tm"],
    params: [
      ...p(["mv_conc", "dv_conc", "dntp_conc", "dna_conc", "temp_c"], "number"),
      ...p(["max_loop"], "integer"),
      ...p(["output_structure"], "boolean"),
    ],
  },
  {
    id: "end-stability",
    title: { zh: "3' 稳定性参数", en: "3' stability arguments" },
    operations: ["calc_end_stability"],
    params: [
      ...p(["mv_conc", "dv_conc", "dntp_conc", "dna_conc", "temp_c"], "number"),
      ...p(["max_loop"], "integer"),
    ],
  },
]

export const HELPER_API_PARAM_SECTIONS = [
  {
    id: "reverse-complement",
    title: { zh: "反向互补参数", en: "Reverse-complement arguments" },
    operations: ["reverse_complement"],
    params: [["do_sanitize", "boolean"]],
  },
]

export function paramsForOperation(sections, operation) {
  return sections.filter((section) => section.operations.includes(operation))
}

export function collectOperationParams(sections, values, operation) {
  const args = {}
  paramsForOperation(sections, operation).forEach((section) => {
    section.params.forEach(([name, type]) => {
      const value = parseApiParamValue(type, values[name])
      if (value !== undefined) args[name] = value
    })
  })
  return args
}

const PARAM_HELP = {
  do_sanitize: {
    zh: "反向互补前先清洗输入序列。启用后会按 primer3-py helper 规则处理空白和非法字符。",
    en: "Cleans the input before reverse-complementing it, following primer3-py helper rules for whitespace and invalid characters.",
    example: "1",
  },
  mv_conc: {
    zh: "一价离子浓度，单位 mM；影响盐校正和 Tm / 二级结构计算。",
    en: "Monovalent ion concentration in mM; affects salt correction, Tm, and structure calculations.",
    example: "50",
  },
  dv_conc: {
    zh: "二价离子浓度，通常对应 Mg2+，单位 mM；会改变有效盐浓度。",
    en: "Divalent ion concentration, typically Mg2+, in mM; changes effective salt concentration.",
    example: "1.5",
  },
  dntp_conc: {
    zh: "dNTP 总浓度，单位 mM；会螯合 Mg2+，因此影响 Tm。",
    en: "Total dNTP concentration in mM; chelates Mg2+ and affects Tm.",
    example: "0.8",
  },
  dna_conc: {
    zh: "寡核苷酸浓度，单位 nM；用于 Tm 与二聚体稳定性估算。",
    en: "Oligo concentration in nM; used for Tm and dimer-stability estimates.",
    example: "50",
  },
  dmso_conc: {
    zh: "DMSO 百分比；用于修正高 GC 或含 DMSO 反应体系的 Tm。",
    en: "DMSO percentage; adjusts Tm for high-GC or DMSO-containing reactions.",
    example: "0",
  },
  dmso_fact: {
    zh: "DMSO Tm 修正系数；通常保持默认，只有自定义体系时调整。",
    en: "DMSO Tm correction factor; usually left as default unless the chemistry is customized.",
    example: "0.6",
  },
  formamide_conc: {
    zh: "甲酰胺浓度；用于修正含甲酰胺体系的退火温度。",
    en: "Formamide concentration; adjusts annealing temperature for formamide-containing reactions.",
    example: "0",
  },
  annealing_temp_c: {
    zh: "实际退火温度，单位 °C；提供后用于更贴近实验条件的 Tm 评估。",
    en: "Actual annealing temperature in °C; helps evaluate Tm closer to experimental conditions.",
    example: "60",
  },
  max_nn_length: {
    zh: "最近邻模型直接计算的最长序列长度；更长序列会使用近似策略。",
    en: "Maximum sequence length calculated directly by the nearest-neighbor model; longer sequences use approximations.",
    example: "60",
  },
  tm_method: {
    zh: "Tm 计算模型。常用值包括 santalucia；不了解时保持空值。",
    en: "Tm calculation model. Common value: santalucia; leave empty if unsure.",
    example: "santalucia",
  },
  salt_corrections_method: {
    zh: "盐校正方法。常用值包括 santalucia、owczarzy；需和实验体系一致。",
    en: "Salt-correction method. Common values include santalucia and owczarzy; match the assay chemistry.",
    example: "santalucia",
  },
  temp_c: {
    zh: "结构稳定性计算温度，单位 °C；通常填 PCR 退火温度。",
    en: "Temperature in °C for structure-stability calculations; usually the PCR annealing temperature.",
    example: "60",
  },
  max_loop: {
    zh: "发卡/二聚体结构搜索的最大 loop 长度；越大搜索越宽，计算也更重。",
    en: "Maximum loop length searched for hairpin/dimer structures; larger values broaden the search and cost more.",
    example: "30",
  },
  output_structure: {
    zh: "是否返回结构示意信息。打开后结果更详细，返回体积也更大。",
    en: "Whether to return structure details. Enabling it gives richer output and larger responses.",
    example: "1",
  },
}

export function apiParamHelp(name, type, language) {
  const exact = PARAM_HELP[name]
  if (exact) return {
    text: exact[language] || exact.zh,
    example: exact.example,
  }
  return {
    text: language === "en"
      ? `Optional calculation argument of type ${type}; empty values are not submitted.`
      : `${type} 类型的可选计算参数；空值不会提交。`,
    example: exampleForType(type),
  }
}

export function parseApiParamValue(type, rawValue) {
  const value = String(rawValue ?? "").trim()
  if (!value) return undefined
  if (type === "boolean") return ["1", "true", "yes", "on"].includes(value.toLowerCase())
  if (type === "integer") return numberOrUndefined(Number.parseInt(value, 10))
  if (type === "number") return numberOrUndefined(Number.parseFloat(value))
  return value
}

function numberOrUndefined(value) {
  return Number.isNaN(value) ? undefined : value
}

function exampleForType(type) {
  const examples = {
    boolean: "1",
    integer: "30",
    number: "60.0",
    text: "santalucia",
  }
  return examples[type] || ""
}
