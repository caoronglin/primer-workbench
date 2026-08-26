import { useT } from "@/shared/lib/i18n"

function number(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function endOf(pair) {
  const leftEnd = number(pair.left_start) + number(pair.left_length)
  const rightEnd = number(pair.right_start) + 1
  return Math.max(leftEnd, rightEnd, number(pair.left_start) + number(pair.product_size))
}

function featureLabel(feature) {
  return feature.label || feature.name || feature.feature_id || feature.attributes?.Name || feature.attributes?.gene || feature.type || "CDS"
}

export default function PrimerPositionMap({ pairs = [], sequenceLength = 0, regions = {}, features = [] }) {
  const t = useT()
  const plottedPairs = pairs.filter((pair) => pair.left_start != null && pair.right_start != null).slice(0, 8)
  if (plottedPairs.length === 0) return null

  const normalizedFeatures = features
    .map((feature, index) => {
      const start = number(feature.start)
      const end = number(feature.end, start + number(feature.length, 1))
      return { ...feature, start: Math.min(start, end), end: Math.max(start + 1, end), label: featureLabel(feature), key: feature.feature_id || feature.id || index }
    })
    .filter((feature) => feature.end > feature.start)
    .slice(0, 80)
  const regionValues = [...(regions.included || []), ...(regions.target || []), ...(regions.excluded || [])]
  const maxCoordinate = Math.max(number(sequenceLength), ...plottedPairs.map(endOf), ...regionValues.map((region) => number(region.start) + number(region.length)), ...normalizedFeatures.map((feature) => feature.end), 1)
  const width = 920
  const left = 62
  const right = 20
  const plotWidth = width - left - right
  const rowHeight = 28
  const featureY = 18
  const regionY = 42
  const top = 76
  const height = top + plottedPairs.length * rowHeight + 42
  const x = (position) => left + (number(position) / maxCoordinate) * plotWidth
  const ticks = Array.from({ length: 5 }, (_, index) => Math.round((maxCoordinate * index) / 4))
  const drawRegions = (items, className, y, label) => items.map((region, index) => {
    const start = number(region.start)
    const end = start + number(region.length)
    return (
      <g key={label + index}>
        <rect x={x(start)} y={y} width={Math.max(2, x(end) - x(start))} height="10" rx="2" className={className} />
        {index === 0 && <text x="4" y={y + 8} className="fill-muted-foreground" fontSize="9">{label}</text>}
      </g>
    )
  })

  return (
    <div className="ui-motion-enter space-y-2 rounded-lg border bg-background/70 p-3" aria-label={t("design.positionMap")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-sm font-semibold">{t("design.positionMap")}</div>
          <div className="text-[11px] text-muted-foreground">{t("design.positionMapHint")}</div>
        </div>
        <div className="flex flex-wrap gap-2 text-[10px] text-muted-foreground">
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-success" />{t("design.mapCds")}</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-primary" />{t("design.mapPrimer")}</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-warning" />{t("design.mapTarget")}</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-destructive" />{t("design.mapExcluded")}</span>
        </div>
      </div>
      <div className="overflow-x-auto rounded border bg-muted/10 px-1">
        <svg className="min-w-[620px]" viewBox={"0 0 " + width + " " + height} role="img" aria-label={t("design.positionMap")}>
          <defs>
            <marker id="primer-arrow" markerWidth="5" markerHeight="5" markerUnits="userSpaceOnUse" refX="4" refY="2.5" orient="auto"><path d="M0,0 L5,2.5 L0,5 z" className="fill-primary" /></marker>
            <marker id="primer-arrow-reverse" markerWidth="5" markerHeight="5" markerUnits="userSpaceOnUse" refX="1" refY="2.5" orient="auto"><path d="M5,0 L0,2.5 L5,5 z" className="fill-primary" /></marker>
          </defs>
          <text x="4" y={featureY + 9} className="fill-muted-foreground" fontSize="9">{t("design.mapCds")}</text>
          {normalizedFeatures.length === 0 && <text x={left} y={featureY + 9} className="fill-muted-foreground" fontSize="9">{t("design.mapNoCds")}</text>}
          {normalizedFeatures.map((feature) => {
            const start = x(feature.start)
            const end = x(feature.end)
            const widthPx = Math.max(3, end - start)
            const reverse = feature.strand === "-"
            return (
              <g key={feature.key}>
                <rect x={start} y={featureY} width={widthPx} height="12" rx="2" className="fill-success/35 stroke-success" strokeWidth="1" />
                <line x1={reverse ? end : start} y1={featureY + 6} x2={reverse ? start : end} y2={featureY + 6} className="stroke-success" strokeWidth="3" strokeLinecap="round" />
                {widthPx > 42 && <text x={start + 4} y={featureY + 9} className="fill-foreground" fontSize="8">{feature.label.slice(0, 24)}</text>}
              </g>
            )
          })}
          {drawRegions(regions.included || [], "fill-primary/10", regionY, t("design.mapIncluded"))}
          {drawRegions(regions.target || [], "fill-warning/30", regionY, t("design.mapTarget"))}
          {drawRegions(regions.excluded || [], "fill-destructive/25", regionY + 13, t("design.mapExcluded"))}
          <line x1={left} y1={top - 8} x2={width - right} y2={top - 8} className="stroke-border" strokeWidth="2" />
          {plottedPairs.map((pair, index) => {
            const y = top + index * rowHeight
            const leftStart = number(pair.left_start)
            const rightThreePrime = number(pair.right_start)
            const rightStart = rightThreePrime - number(pair.right_length) + 1
            const leftEnd = leftStart + number(pair.left_length)
            const rightEnd = rightThreePrime + 1
            const productEnd = Math.max(leftStart + number(pair.product_size), rightEnd)
            return (
              <g key={pair.pair_id ?? index}>
                <line x1={x(leftStart)} y1={y} x2={x(productEnd)} y2={y} className="stroke-primary/20" strokeWidth="4" strokeLinecap="round" />
                <line x1={x(leftStart)} y1={y - 7} x2={x(leftEnd)} y2={y - 7} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" markerEnd="url(#primer-arrow)" />
                <line x1={x(rightStart)} y1={y + 7} x2={x(rightEnd)} y2={y + 7} className="stroke-primary" strokeWidth="3.5" strokeLinecap="round" markerStart="url(#primer-arrow-reverse)" />
                <circle cx={x(leftStart)} cy={y} r="2.5" className="fill-primary" />
                <circle cx={x(productEnd)} cy={y} r="2.5" className="fill-primary" />
                <text x="6" y={y + 4} className="fill-muted-foreground" fontSize="10">#{index + 1}</text>
                <text x={x(leftStart)} y={y - 12} className="fill-muted-foreground" fontSize="8">{leftStart}</text>
                <text x={x(rightStart)} y={y + 19} className="fill-muted-foreground" fontSize="8">{rightStart}</text>
                <text x={x(rightEnd)} y={y + 19} textAnchor="end" className="fill-muted-foreground" fontSize="8">{rightEnd}</text>
              </g>
            )
          })}
          {ticks.map((tick) => <g key={tick}><line x1={x(tick)} y1={height - 29} x2={x(tick)} y2={height - 23} className="stroke-border" /><text x={x(tick)} y={height - 10} textAnchor="middle" className="fill-muted-foreground" fontSize="10">{tick}</text></g>)}
        </svg>
      </div>
    </div>
  )
}
