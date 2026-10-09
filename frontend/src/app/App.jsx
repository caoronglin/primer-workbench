import { Suspense, lazy, useCallback, useEffect, useState } from "react"
import Sidebar from "@/shared/components/layout/Sidebar"
import Header from "@/shared/components/layout/Header"
import LoadingShell from "@/shared/components/layout/LoadingShell"
import SoftwareStatus from "@/shared/components/feedback/SoftwareStatus"
import { NAV_ITEMS, DEFAULT_VIEW } from "@/app/navigation"
import { useBlastAvailability, useBowtieAvailability, useEngineInfo } from "@/shared/api/hooks"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"
import { usePersistentSequence } from "@/shared/hooks/usePersistentSequence"
import { useI18n } from "@/shared/lib/i18n"

// Lazy-load feature pages so each ships in its own chunk
const PrimerDesignPage = lazy(() => import("@/features/primer-design/PrimerDesignPage"))
const QualityReviewPage = lazy(() => import("@/features/results/QualityReviewPage"))
const ThermoPage = lazy(() => import("@/features/thermo/ThermoPage"))
const SpecificityPage = lazy(() => import("@/features/specificity/SpecificityPage"))
const GenomeWorkspace = lazy(() => import("@/features/genome/GenomeWorkspace"))
const BatchPage = lazy(() => import("@/features/batch/BatchPage"))
const MethylationDesignPage = lazy(() => import("@/features/methylation/MethylationDesignPage"))
const UsagePage = lazy(() => import("@/features/results/UsagePage"))
const JobHistoryPage = lazy(() => import("@/features/jobs/JobHistoryPage"))
const PresetsPage = lazy(() => import("@/features/presets/PresetsPage"))

const HASH_VIEW_ALIASES = {
  "methylation-design": "methylation",
}

const PAGE_MAP = {
  "primer-design": PrimerDesignPage,
  "quality-review": QualityReviewPage,
  thermo: ThermoPage,
  specificity: SpecificityPage,
  genome: GenomeWorkspace,
  batch: BatchPage,
  methylation: MethylationDesignPage,
  usage: UsagePage,
  jobs: JobHistoryPage,
  presets: PresetsPage,
}

export function readHashView() {
  if (typeof window === "undefined") return null
  const hash = window.location.hash.replace(/^#\/?/, "")
  const view = HASH_VIEW_ALIASES[hash] || hash
  return view && PAGE_MAP[view] ? view : null
}

export function resolveInitialView(storedView) {
  const storedIsVisible = NAV_ITEMS.some((item) => item.id === storedView && !item.hidden)
  return readHashView() || (storedIsVisible ? storedView : DEFAULT_VIEW)
}

export default function App() {
  const { t } = useI18n()
  const [storedState, , { persist: persistShellState }] = useDebouncedStorage("primer3-app-shell-v1", { activeView: DEFAULT_VIEW, sequence: "", sequenceName: "" })
  const [activeView, setActiveView] = useState(() => resolveInitialView(storedState.activeView))
  const [sequence, setSequence, sequenceCache] = usePersistentSequence(storedState.sequence || "", storedState.sequenceName || "")
  const [sidebarOpen, setSidebarOpen] = useState(() => typeof window === "undefined" || window.innerWidth >= 768)
  // Sidebar starts collapsed: the workbench is form-heavy and the nav is used
  // less often than the panels. The key is versioned so the new default applies
  // to browsers that stored the previous expanded state; an explicit toggle is
  // still remembered afterwards.
  const [sidebarCollapsed, setSidebarCollapsed] = useDebouncedStorage("primer3-sidebar-collapsed-v2", true)
  const { data: engineInfo } = useEngineInfo()
  const bowtieAvailability = useBowtieAvailability()
  const blastAvailability = useBlastAvailability()

  // Keep hash in sync
  useEffect(() => {
    const navItem = NAV_ITEMS.find((n) => n.id === activeView)
    if (navItem) {
      if (window.location.hash !== navItem.path) {
        window.location.hash = navItem.path
      }
    }
  }, [activeView])

  useEffect(() => {
    const onHashChange = () => {
      const view = readHashView()
      setActiveView(view || DEFAULT_VIEW)
    }
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [])

  // Persist shell state
  useEffect(() => {
    // The sequence is persisted in IndexedDB by usePersistentSequence; keep
    // only navigation metadata in localStorage to avoid serializing large FASTA
    // text on every edit.
    persistShellState({ activeView })
  }, [activeView, persistShellState])

  const handleNavigate = useCallback((id) => {
    setActiveView(id)
    if (typeof window !== "undefined" && window.innerWidth < 768) setSidebarOpen(false)
  }, [])

  const PageComponent = PAGE_MAP[activeView] || PrimerDesignPage

  return (
    <div className="flex h-screen flex-col bg-background text-foreground">
      <a href="#workbench-main" onClick={(event) => {
        event.preventDefault()
        document.getElementById("workbench-main")?.focus()
      }} className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:border focus:bg-background focus:px-3 focus:py-2 focus:text-sm focus:font-semibold focus:text-foreground focus:shadow-md">
        {t("nav.skipToContent")}
      </a>
      <div className="brand-strip" />
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <div className={`${sidebarOpen ? "block" : "hidden"} absolute inset-y-0 left-0 z-30 h-full md:relative md:inset-auto md:z-auto md:block`}>
          <Sidebar activeView={activeView} onNavigate={handleNavigate} collapsed={sidebarCollapsed} />
        </div>
        {sidebarOpen && (
          <button
            type="button"
            className="fixed inset-0 z-20 bg-[var(--overlay)] backdrop-blur-[1px] md:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label={t("nav.close")}
          />
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <Header
            onToggleSidebar={() => {
              if (typeof window !== "undefined" && window.innerWidth < 768) setSidebarOpen((v) => !v)
              else setSidebarCollapsed((v) => !v)
            }}
            sidebarCollapsed={sidebarCollapsed}
            engineInfo={engineInfo}
            sequenceName={sequenceCache.name}
            onSequenceUpload={(value, name) => setSequence(value, { name })}
          />
          <main id="workbench-main" tabIndex={-1} className="min-h-0 min-w-0 flex-1 overflow-y-auto">
            <Suspense fallback={<LoadingShell />}>
              <PageComponent
                initialSequence={sequence}
                onSequenceChange={setSequence}
              />
            </Suspense>
          </main>
          <StatusBar engineInfo={engineInfo} bowtieAvailability={bowtieAvailability} blastAvailability={blastAvailability} />
        </div>
      </div>
    </div>
  )
}

function StatusBar({ engineInfo, bowtieAvailability, blastAvailability }) {
  const { t } = useI18n()
  const coreVersion = engineInfo?.primer3_version || "2.6.1"
  const pyVersion = engineInfo?.primer3_py_version || "2.3.0"
  const coreAvailable = engineInfo ? engineInfo.subprocess_available !== false : null
  const pyAvailable = engineInfo ? engineInfo.bindings_available !== false : null
  const bowtieReady = bowtieAvailability?.data?.available === true
  const blastReady = blastAvailability?.data?.available === true
  const bowtieState = bowtieAvailability?.isLoading ? null : bowtieReady
  const blastState = blastAvailability?.isLoading ? null : blastReady
  const coreStatus = engineInfo ? (coreAvailable ? t("software.available") : t("software.unavailable")) : t("software.checking")
  const pyStatus = engineInfo ? (pyAvailable ? t("software.available") : t("software.unavailable")) : t("software.checking")
  const bowtieStatus = bowtieAvailability?.isLoading ? t("software.checking") : (bowtieReady ? t("software.available") : t("software.unavailable"))
  const blastStatus = blastAvailability?.isLoading ? t("software.checking") : (blastReady ? t("software.available") : t("software.unavailable"))
  /* eslint-disable jsx-a11y/no-noninteractive-tabindex -- Keep the horizontally scrollable status rail keyboard reachable on mobile. */
  return (
    <footer className="flex min-h-10 shrink-0 items-center gap-2 overflow-hidden border-t bg-surface px-3 py-1.5 text-xs text-foreground/80 md:flex-wrap md:gap-x-3 md:gap-y-1 md:overflow-visible md:px-4">
      <span className="inline-flex shrink-0 items-center gap-1.5">
        <span className={engineInfo ? "h-1.5 w-1.5 rounded-full bg-success" : "h-1.5 w-1.5 rounded-full bg-muted-foreground/50"} />
        {engineInfo ? t("status.ready") : t("status.disconnected")}
      </span>
      <div
        className="status-chip-rail flex min-w-0 flex-1 items-center gap-2 overflow-x-auto py-0.5 md:flex-wrap md:gap-x-2 md:gap-y-1 md:overflow-visible"
        role="group"
        aria-label={t("software.statusRail")}
        tabIndex={0}
      >
        <SoftwareStatus compact className="shrink-0 whitespace-nowrap" name="Primer3 Core" version={coreVersion} status={coreStatus} available={coreAvailable} />
        <SoftwareStatus compact className="shrink-0 whitespace-nowrap" name="primer3-py" version={pyVersion} status={pyStatus} available={pyAvailable} />
        <SoftwareStatus compact className="shrink-0 whitespace-nowrap" name="Bowtie 1" version={bowtieAvailability?.data?.version || "1.3.1"} status={bowtieStatus} available={bowtieState} />
        <SoftwareStatus compact className="shrink-0 whitespace-nowrap" name="NCBI BLAST+" version={blastAvailability?.data?.version || "2.17.0+"} status={blastStatus} available={blastState} />
        <SoftwareStatus compact className="shrink-0 whitespace-nowrap" name="D509引物设计平台" version={__APP_VERSION__} status={t("software.available")} available />
      </div>
      <div className="ml-auto flex shrink-0 items-center">
        <a className="inline-flex items-center gap-1 rounded px-2 py-1 font-semibold text-primary underline-offset-2 hover:bg-accent hover:text-accent-foreground hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary" href="#/jobs" aria-label={t("nav.jobs")} title={t("nav.jobs")}>
          <span className="sm:hidden">{t("nav.jobsShort")}</span>
          <span className="hidden sm:inline">{t("nav.jobs")}</span>
        </a>
      </div>
    </footer>
  )
  /* eslint-enable jsx-a11y/no-noninteractive-tabindex */
}
