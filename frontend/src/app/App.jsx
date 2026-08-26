import { Suspense, lazy, useCallback, useEffect, useState } from "react"
import Sidebar from "@/shared/components/layout/Sidebar"
import Header from "@/shared/components/layout/Header"
import LoadingShell from "@/shared/components/layout/LoadingShell"
import { NAV_ITEMS, DEFAULT_VIEW } from "@/app/navigation"
import { useEngineInfo } from "@/shared/api/hooks"
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage"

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
}

export function readHashView() {
  if (typeof window === "undefined") return null
  const hash = window.location.hash.replace(/^#\/?/, "")
  const view = HASH_VIEW_ALIASES[hash] || hash
  return view && PAGE_MAP[view] ? view : null
}

export function resolveInitialView(storedView) {
  return readHashView() || (PAGE_MAP[storedView] ? storedView : DEFAULT_VIEW)
}

export default function App() {
  const [storedState, setStoredState] = useDebouncedStorage("primer3-app-shell-v1", { activeView: DEFAULT_VIEW, sequence: "" })
  const [activeView, setActiveView] = useState(() => resolveInitialView(storedState.activeView))
  const [sequence, setSequence] = useState(storedState.sequence || "")
  const [sidebarOpen, setSidebarOpen] = useState(() => typeof window === "undefined" || window.innerWidth >= 768)
  const [sidebarCollapsed, setSidebarCollapsed] = useDebouncedStorage("primer3-sidebar-collapsed-v1", false)
  const { data: engineInfo } = useEngineInfo()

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
    setStoredState({ activeView, sequence })
  }, [activeView, sequence, setStoredState])

  const handleNavigate = useCallback((id) => {
    setActiveView(id)
    if (typeof window !== "undefined" && window.innerWidth < 768) setSidebarOpen(false)
  }, [])

  const PageComponent = PAGE_MAP[activeView] || PrimerDesignPage

  return (
    <div className="flex h-screen flex-col bg-background text-foreground">
      <div className="brand-strip" />
      <div className="relative flex flex-1 overflow-hidden">
        <div className={`${sidebarOpen ? "block" : "hidden"} absolute inset-y-0 left-0 z-30 h-full md:relative md:inset-auto md:z-auto md:block`}>
          <Sidebar activeView={activeView} onNavigate={handleNavigate} collapsed={sidebarCollapsed} />
        </div>
        {sidebarOpen && (
          <button
            type="button"
            className="fixed inset-0 z-20 bg-slate-950/20 backdrop-blur-[1px] md:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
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
          />
          <main className="flex-1 overflow-y-auto">
            <Suspense fallback={<LoadingShell />}>
              <PageComponent
                initialSequence={sequence}
                onSequenceChange={setSequence}
              />
            </Suspense>
          </main>
          <StatusBar engineInfo={engineInfo} />
        </div>
      </div>
    </div>
  )
}

function StatusBar({ engineInfo }) {
  return (
    <footer className="flex h-7 items-center gap-3 border-t bg-surface px-4 text-[11px] text-muted-foreground">
      {engineInfo ? (
        <>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-success" />
            {engineInfo.version || "Primer3"} ready
          </span>
          {engineInfo.thermodynamic_params && (
            <span className="text-muted-foreground/70">
              thermo params: {engineInfo.thermodynamic_params}
            </span>
          )}
        </>
      ) : (
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-muted-foreground/50" />
          Engine disconnected
        </span>
      )}
      <span className="ml-auto">Primer3 Workbench V2.3 · HarmonyOS Sans</span>
    </footer>
  )
}
