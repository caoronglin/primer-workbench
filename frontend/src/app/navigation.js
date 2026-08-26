import {
  Activity,
  BadgeCheck,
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
    path: "#/methylation",
  },
  {
    id: "genome",
    labelZh: "模板库",
    labelEn: "Template Library",
    icon: Map,
    path: "#/genome",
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
]

/** Map id -> item for quick lookups. */
export const NAV_BY_ID = Object.fromEntries(NAV_ITEMS.map((item) => [item.id, item]))

/** Default view on load. */
export const DEFAULT_VIEW = "primer-design"
