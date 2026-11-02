import {
  Activity,
  BadgeCheck,
  BookOpen,
  Bookmark,
  Clock3,
  Database,
  FlaskConical,
  Map,
  Scissors,
  RotateCw,
  Search,
  SlidersHorizontal,
  Snowflake,
} from "lucide-react"

/**
 * Navigation items for the app shell.
 * id:        unique route key (used for state-based routing)
 * labelZh/En: display labels
 * icon:      lucide-react component
 * path:      URL hash (simple hash-based routing)
 * priority:  emphasised in the rail (the workflows the app is built around)
 * group:     "other" folds the entry into the collapsed section at the bottom
 *            of the rail instead of the primary list
 * hidden:    omitted from the main list (the archived methylation entry
 *            remains in the collapsed section; routes stay reachable)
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
    id: "outward",
    labelZh: "环状扩增",
    labelEn: "Circular Amplification",
    icon: RotateCw,
    path: "#/outward",
    priority: true,
  },
  {
    id: "genome",
    labelZh: "模板库",
    labelEn: "Template Library",
    icon: Map,
    path: "#/genome",
  },
  {
    id: "presets",
    labelZh: "参数模板",
    labelEn: "Presets",
    icon: Bookmark,
    path: "#/presets",
  },
  {
    id: "specificity",
    labelZh: "特异性检查",
    labelEn: "Specificity",
    icon: Search,
    path: "#/specificity",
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
    id: "cloning",
    labelZh: "克隆检查",
    labelEn: "Cloning Check",
    icon: Scissors,
    path: "#/cloning",
  },
  {
    id: "synthesis",
    labelZh: "合成优化",
    labelEn: "Synthesis",
    icon: FlaskConical,
    path: "#/synthesis",
  },
  {
    id: "jobs",
    labelZh: "任务历史",
    labelEn: "Job History",
    icon: Clock3,
    path: "#/jobs",
  },
  {
    // Reachable at #/usage and from the header, but not a sidebar row: it is a
    // document, not a workspace, and it cost a full row on every screen.
    id: "usage",
    labelZh: "使用帮助",
    labelEn: "Help & Guide",
    icon: BookOpen,
    path: "#/usage",
    hidden: true,
  },
  {
    // Archived experimental feature. Not part of the primary workflow, so the
    // sidebar renders it inside the collapsed history section instead of the
    // main list. The hash route (#/methylation) and the legacy
    // #/methylation-design bookmark keep working.
    id: "methylation",
    labelZh: "甲基化引物（实验）",
    labelEn: "Methylation Primers (Experimental)",
    icon: Snowflake,
    path: "#/methylation",
    hidden: true,
  },
]

/** Map id -> item for quick lookups. */
export const NAV_BY_ID = Object.fromEntries(NAV_ITEMS.map((item) => [item.id, item]))

/** Default view on load. */
export const DEFAULT_VIEW = "primer-design"
