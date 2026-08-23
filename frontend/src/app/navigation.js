import {
  Activity,
  History,
  BadgeCheck,
  BookOpen,
  Database,
  Dna,
  Map,
  Search,
  Settings2,
  SlidersHorizontal,
} from "lucide-react"

/**
 * Navigation items for the app shell.
 * id:        unique route key (used for state-based routing)
 * labelZh/En: display labels
 * icon:      lucide-react component
 * path:      URL hash (simple hash-based routing)
 */
export const NAV_ITEMS = [
  {
    id: "sequence-prep",
    labelZh: "序列准备",
    labelEn: "Sequence Prep",
    icon: Dna,
    path: "#/sequence-prep",
  },
  {
    id: "primer-design",
    labelZh: "引物设计",
    labelEn: "Primer Design",
    icon: SlidersHorizontal,
    path: "#/primer-design",
  },
  {
    id: "quality-review",
    labelZh: "质量复核",
    labelEn: "Quality Review",
    icon: BadgeCheck,
    path: "#/quality-review",
  },
  {
    id: "thermo",
    labelZh: "热力学检查",
    labelEn: "Thermo Check",
    icon: Activity,
    path: "#/thermo",
  },
  {
    id: "specificity",
    labelZh: "特异性检查",
    labelEn: "Specificity",
    icon: Search,
    path: "#/specificity",
  },
  {
    id: "genome",
    labelZh: "基因组工作区",
    labelEn: "Genome Workspace",
    icon: Map,
    path: "#/genome",
  },
  {
    id: "batch",
    labelZh: "批量设计",
    labelEn: "Batch Design",
    icon: Database,
    path: "#/batch",
  },
  {
    id: "presets",
    labelZh: "参数模板",
    labelEn: "Presets",
    icon: Settings2,
    path: "#/presets",
  },
  {
    id: "jobs",
    labelZh: "任务历史",
    labelEn: "Job History",
    icon: History,
    path: "#/jobs",
  },
  {
    id: "usage",
    labelZh: "使用说明",
    labelEn: "Guide",
    icon: BookOpen,
    path: "#/usage",
  },
]

/** Map id -> item for quick lookups. */
export const NAV_BY_ID = Object.fromEntries(NAV_ITEMS.map((item) => [item.id, item]))

/** Default view on load. */
export const DEFAULT_VIEW = "sequence-prep"
