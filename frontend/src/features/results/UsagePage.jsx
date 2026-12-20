import { useMemo, useState } from "react"
import {
  Activity,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ClipboardCheck,
  Clock3,
  Database,
  Dna,
  FileDown,
  FlaskConical,
  Layers3,
  Search,
  ShieldAlert,
  SlidersHorizontal,
} from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { NAV_BY_ID } from "@/app/navigation"
import { useI18n } from "@/shared/lib/i18n"
import { Reveal } from "@/shared/components/motion/Reveal"
import { GUIDE_COPY, filterGuideEntries } from "./usageGuideContent"

const TOPIC_ICONS = {
  single: Dna,
  genome: Database,
  specificity: Search,
  batch: Layers3,
  quality: Activity,
  presets: SlidersHorizontal,
  jobs: Clock3,
  exports: FileDown,
}

const EVIDENCE_ICONS = {
  designed: SlidersHorizontal,
  screened: ClipboardCheck,
  wetlab: FlaskConical,
}

function GuideLink({ routeId, children, subtle = false }) {
  const path = NAV_BY_ID[routeId]?.path
  if (!path) return null
  return (
    <a
      href={path}
      className={subtle
        ? "inline-flex items-center gap-1.5 rounded-md px-1 py-1 text-xs font-medium text-primary underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
        : "inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-primary/25 bg-primary/5 px-3 py-2 text-sm font-medium text-primary transition-colors hover:bg-primary/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"}
    >
      {children}
      <ArrowRight aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
    </a>
  )
}

function TopicCard({ topic, index = 0 }) {
  const Icon = TOPIC_ICONS[topic.id] || BookOpen
  return (
    <Reveal
      as="article"
      index={index}
      className="flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-4 transition-colors hover:border-primary/30"
    >
      <div className="flex items-start gap-3">
        <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <Icon className="h-4.5 w-4.5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h3 className="font-semibold leading-6 text-foreground">{topic.title}</h3>
          <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{topic.summary}</p>
        </div>
      </div>
      <ul className="flex-1 list-disc space-y-1.5 pl-5 text-xs leading-relaxed text-muted-foreground marker:text-primary/60">
        {topic.points.map((point) => <li key={point}>{point}</li>)}
      </ul>
      <div className="pt-1">
        <GuideLink routeId={topic.routeId} subtle>{topic.action}</GuideLink>
      </div>
    </Reveal>
  )
}

function EvidenceCard({ item, index = 0 }) {
  const Icon = EVIDENCE_ICONS[item.id] || BookOpen
  return (
    <Reveal as="article" index={index} className="flex min-w-0 flex-col rounded-xl border bg-card p-4">
      <span className="inline-flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <Icon aria-hidden="true" className="h-4 w-4 text-primary" />
        {item.tag}
      </span>
      <h3 className="mt-2 text-base font-semibold">{item.title}</h3>
      <p className="mt-2 flex-1 text-sm leading-relaxed text-muted-foreground">{item.description}</p>
      <div className="mt-3 border-t pt-3 text-xs font-medium text-foreground">{item.note}</div>
    </Reveal>
  )
}

export default function UsagePage() {
  const { language } = useI18n()
  const copy = GUIDE_COPY[language] || GUIDE_COPY.en
  const [searchTerm, setSearchTerm] = useState("")
  const topics = useMemo(() => filterGuideEntries(copy.topics, searchTerm), [copy, searchTerm])
  const faqs = useMemo(() => filterGuideEntries(copy.faqs, searchTerm), [copy, searchTerm])
  const searching = searchTerm.trim().length > 0
  const hasMatches = topics.length + faqs.length > 0

  return (
    <div className="page-shell space-y-6">
      <header className="space-y-4">
        <div className="inline-flex items-center gap-2 text-xs font-semibold tracking-wide text-primary">
          <BookOpen aria-hidden="true" className="h-4 w-4" />
          {copy.eyebrow}
        </div>
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
          <div className="max-w-3xl space-y-2">
            <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">{copy.title}</h1>
            <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">{copy.subtitle}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <GuideLink routeId="primer-design">{copy.primary}</GuideLink>
            <GuideLink routeId="genome">{copy.secondary}</GuideLink>
          </div>
        </div>
      </header>

      <section aria-labelledby="guide-quickstart" className="space-y-3">
        <div>
          <h2 id="guide-quickstart" className="text-lg font-semibold">{copy.startTitle}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{copy.startLead}</p>
        </div>
        <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {copy.steps.map((step, index) => (
            <Reveal as="li" key={step.title} index={index} className="flex min-w-0 flex-col gap-2 rounded-xl border bg-muted/20 p-4">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-primary/10 text-xs font-bold tabular-nums text-primary">{index + 1}</span>
              <h3 className="font-semibold">{step.title}</h3>
              <p className="flex-1 text-sm leading-relaxed text-muted-foreground">{step.description}</p>
              <GuideLink routeId={step.routeId} subtle>{step.action}</GuideLink>
            </Reveal>
          ))}
        </ol>
      </section>

      <section aria-labelledby="guide-topics" className="space-y-4">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
          <div>
            <h2 id="guide-topics" className="text-lg font-semibold">{copy.topicsTitle}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{copy.topicsLead}</p>
          </div>
          <label htmlFor="guide-search" className="relative block w-full sm:max-w-80">
            <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <span className="sr-only">{copy.search}</span>
            <input
              id="guide-search"
              type="search"
              value={searchTerm}
              onChange={(event) => setSearchTerm(event.target.value)}
              placeholder={copy.search}
              className="h-10 w-full rounded-lg border bg-background py-2 pl-9 pr-3 text-sm outline-none transition-colors focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-primary/20"
            />
          </label>
        </div>
        {searching && <p role="status" className="text-xs text-muted-foreground">{topics.length + faqs.length} {copy.count}</p>}
        {topics.length > 0 && (
          <div className="grid gap-3 md:grid-cols-2">
            {topics.map((topic, index) => <TopicCard key={topic.id} topic={topic} index={index} />)}
          </div>
        )}
        {searching && !hasMatches && (
          <p role="status" className="rounded-lg border border-dashed bg-muted/20 p-6 text-center text-sm text-muted-foreground">{copy.empty}</p>
        )}
      </section>

      {!searching && (
        <>
          <section aria-labelledby="guide-evidence" className="space-y-3">
            <div>
              <h2 id="guide-evidence" className="text-lg font-semibold">{copy.evidenceTitle}</h2>
              <p className="mt-1 text-sm text-muted-foreground">{copy.evidenceLead}</p>
            </div>
            <div className="grid gap-3 md:grid-cols-3">
              {copy.evidence.map((item, index) => <EvidenceCard key={item.id} item={item} index={index} />)}
            </div>
          </section>

          <section aria-labelledby="guide-coordinates">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle id="guide-coordinates" className="text-lg">{copy.coordTitle}</CardTitle>
                <p className="text-sm text-muted-foreground">{copy.coordLead}</p>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="grid gap-2 md:grid-cols-3">
                  {copy.coords.map((item) => (
                    <div key={item.label} className="min-w-0 rounded-lg border bg-muted/15 p-3">
                      <div className="text-xs font-semibold text-muted-foreground">{item.label}</div>
                      <code className="mt-2 block text-sm font-semibold text-foreground">{item.value}</code>
                      <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{item.description}</p>
                    </div>
                  ))}
                </div>
                <p className="rounded-lg border-l-2 border-primary bg-primary/5 px-3 py-2.5 text-xs leading-relaxed text-foreground">{copy.coordNotice}</p>
              </CardContent>
            </Card>
          </section>
        </>
      )}

      {faqs.length > 0 && (
        <section aria-labelledby="guide-faq" className="space-y-3">
          <div>
            <h2 id="guide-faq" className="text-lg font-semibold">{copy.faqTitle}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{copy.faqLead}</p>
          </div>
          <div className="divide-y overflow-hidden rounded-xl border bg-card">
            {faqs.map((faq) => (
              <details key={faq.question} className="group px-4 py-1 open:bg-muted/10">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-3 py-3 text-sm font-medium marker:hidden focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
                  <span>{faq.question}</span>
                  <ChevronDown aria-hidden="true" className="h-4 w-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" />
                </summary>
                <div className="space-y-2 pb-4">
                  <p className="text-sm leading-relaxed text-muted-foreground">{faq.answer}</p>
                  <GuideLink routeId={faq.routeId} subtle>{copy.open}</GuideLink>
                </div>
              </details>
            ))}
          </div>
        </section>
      )}

      {!searching && (
        <footer className="flex gap-3 rounded-xl border border-warning/30 bg-warning/5 p-4">
          <ShieldAlert aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-warning" />
          <div>
            <h2 className="text-sm font-semibold">{copy.noteTitle}</h2>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{copy.note}</p>
          </div>
        </footer>
      )}
    </div>
  )
}
