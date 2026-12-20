/**
 * Light/Dark theme-adaptive inline SVG brand components for Primer3 Workbench.
 * Uses Tailwind dark: classes + CSS variables so icons respond immediately to BOTH
 * the in-app theme toggle (html.dark) and system prefers-color-scheme.
 */

export function BrandAppIcon({ className = "h-8 w-8", ...props }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      className={className}
      role="img"
      aria-label="Primer3 Workbench"
      {...props}
    >
      <rect
        x="2"
        y="2"
        width="60"
        height="60"
        rx="14"
        className="fill-teal-50 stroke-slate-300 dark:fill-slate-900 dark:stroke-teal-800/80"
        strokeWidth="1.5"
      />
      <g strokeWidth="2.2" strokeLinecap="round">
        <line x1="21" y1="21" x2="31" y2="21" className="stroke-teal-500 dark:stroke-teal-400" />
        <line x1="31" y1="21" x2="43" y2="21" className="stroke-amber-500 dark:stroke-amber-400" />
        <line x1="25" y1="27" x2="32" y2="27" className="stroke-teal-500 dark:stroke-teal-400" />
        <line x1="32" y1="27" x2="39" y2="27" className="stroke-amber-500 dark:stroke-amber-400" />
        <line x1="25" y1="37" x2="32" y2="37" className="stroke-amber-500 dark:stroke-amber-400" />
        <line x1="32" y1="37" x2="39" y2="37" className="stroke-teal-500 dark:stroke-teal-400" />
        <line x1="21" y1="43" x2="31" y2="43" className="stroke-amber-500 dark:stroke-amber-400" />
        <line x1="31" y1="43" x2="43" y2="43" className="stroke-teal-500 dark:stroke-teal-400" />
      </g>
      <path
        d="M18 14 C18 26, 46 28, 46 40 C46 45, 43 49, 39 51"
        fill="none"
        className="stroke-teal-700 dark:stroke-teal-400"
        strokeWidth="3.4"
        strokeLinecap="round"
      />
      <path
        d="M46 14 C46 26, 18 28, 18 40 C18 45, 21 49, 25 51"
        fill="none"
        className="stroke-amber-600 dark:stroke-amber-400"
        strokeWidth="3.4"
        strokeLinecap="round"
      />
      <path
        d="M35 12 L47 12"
        fill="none"
        className="stroke-amber-600 dark:stroke-amber-400"
        strokeWidth="2.8"
        strokeLinecap="round"
      />
      <polygon points="46,8.2 53,12 46,15.8" className="fill-amber-600 dark:fill-amber-400" />
      <path
        d="M29 52 L17 52"
        fill="none"
        className="stroke-teal-700 dark:stroke-teal-400"
        strokeWidth="2.8"
        strokeLinecap="round"
      />
      <polygon points="18,48.2 11,52 18,55.8" className="fill-teal-700 dark:fill-teal-400" />
      <line
        x1="24"
        y1="12"
        x2="31"
        y2="12"
        className="stroke-slate-500 dark:stroke-slate-400"
        strokeWidth="1.6"
        strokeDasharray="2.5 2.5"
        strokeLinecap="round"
      />
      <line
        x1="33"
        y1="52"
        x2="40"
        y2="52"
        className="stroke-slate-500 dark:stroke-slate-400"
        strokeWidth="1.6"
        strokeDasharray="2.5 2.5"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function BrandPlasmidEmblem({ className = "h-12 w-12", ...props }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 128 128"
      className={className}
      role="img"
      aria-label="Plasmid & Genome Emblem"
      {...props}
    >
      <circle
        cx="64"
        cy="64"
        r="46"
        fill="none"
        className="stroke-slate-300 dark:stroke-slate-700"
        strokeWidth="2"
        strokeDasharray="3 3"
      />
      <path
        d="M 22 50 A 46 46 0 0 1 58 18"
        fill="none"
        className="stroke-teal-700 dark:stroke-teal-400"
        strokeWidth="8"
      />
      <polygon points="56,11 68,18 56,25" className="fill-teal-700 dark:fill-teal-400" />
      <path
        d="M 76 20 A 46 46 0 0 1 108 58"
        fill="none"
        className="stroke-amber-600 dark:stroke-amber-400"
        strokeWidth="8"
      />
      <polygon points="101,56 108,68 115,56" className="fill-amber-600 dark:fill-amber-400" />
      <path
        d="M 106 76 A 46 46 0 0 1 70 110"
        fill="none"
        className="stroke-emerald-700 dark:stroke-emerald-400"
        strokeWidth="8"
      />
      <polygon points="72,103 60,110 72,117" className="fill-emerald-700 dark:fill-emerald-400" />
      <path
        d="M 52 108 A 46 46 0 0 1 20 70"
        fill="none"
        className="stroke-slate-700 dark:stroke-slate-400"
        strokeWidth="8"
      />
      <polygon points="13,72 20,60 27,72" className="fill-slate-700 dark:fill-slate-400" />
      <g className="stroke-slate-500" strokeWidth="2" strokeLinecap="round">
        <line x1="56" y1="44" x2="72" y2="44" />
        <line x1="59" y1="51" x2="69" y2="51" />
        <line x1="59" y1="64" x2="69" y2="64" />
        <line x1="59" y1="77" x2="69" y2="77" />
        <line x1="56" y1="84" x2="72" y2="84" />
      </g>
      <path
        d="M54 38 C54 50, 74 52, 74 64 C74 76, 54 78, 54 90"
        fill="none"
        className="stroke-teal-700 dark:stroke-teal-400"
        strokeWidth="3"
        strokeLinecap="round"
      />
      <path
        d="M74 38 C74 50, 54 52, 54 64 C54 76, 74 78, 74 90"
        fill="none"
        className="stroke-amber-600 dark:stroke-amber-400"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  )
}
