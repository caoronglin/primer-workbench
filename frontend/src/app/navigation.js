import {
  Activity,
  History,
  BadgeCheck,
  BookOpen,
  Database,
  Map,
  Search,
  SlidersHorizontal,
  FlaskConical,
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
    id: "primer-design",
    labelZh: "引物设计（单）",
    labelEn: "Primer Design (Single)",
    icon: SlidersHorizontal,
    path: "#/primer-design",
    priority: true,
  },
  {
    id: "batch",
    labelZh: "引物设计（多）",
    labelEn: "Primer Design (Multiple)",
    icon: Database,
    path: "#/batch",
    priority: true,
  },
  {
    id: "methylation",
    labelZh: "甲基化引物（试验）",
    labelEn: "Methylation Primers (Experimental)",
    icon: FlaskConical,
    path: "#/methylation-design",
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
export const DEFAULT_VIEW = "primer-design"
