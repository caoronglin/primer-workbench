import { useT } from "@/shared/lib/i18n"

function number(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function endOf(pair) {
  const leftEnd = number(pair.left_start) + number(pair.left_length)
  const rightEnd = number(pair.right_start) + number(pair.right_length)
  return Math.max(leftEnd, rightEnd, number(pair.left_start) + number(pair.product_size))
}

export default function PrimerPositionMap({ pairs = [], sequenceLength = 0, regions = {} }) {
  const t = useT()
  const plottedPairs = pairs.filter((pair) => pair.left_start != null && pair.right_start != null).slice(0, 8)
  if (plottedPairs.length === 0) return null

  const regionValues = [...(regions.included || []), ...(regions.target || []), ...(regions.excluded || [])]
  const maxCoordinate = Math.max(number(sequenceLength), ...plottedPairs.map(endOf), ...regionValues.map((region) => number(region.start) + number(region.length)), 1)
  const width = 920
  const left = 46
  const right = 20
  const plotWidth = width - left - right
  const rowHeight = 28
  const top = 34
  const height = top + plottedPairs.length * rowHeight + 36
  const x = (position) => left + (number(position) / maxCoordinate) * plotWidth
  const tickCount = 5
  const ticks = Array.from({ length: tickCount }, (_, index) => Math.round((maxCoordinate * index) / (tickCount - 1)))
  const drawRegions = (items, className, y, regionHeight = 8) => items.map((region, index) => (
    <rect key={className + index} x={x(region.start)} y={y} width={Math.max(2, x(region.start + region.length) - x(region.start))} height={regionHeight} rx="2" className={className} />
  ))

  return (
    <div className="ui-motion-enter space-y-2 rounded-lg border bg-background/70 p-3" aria-label={t("design.positionMap")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-sm font-semibold">{t("design.positionMap")}</div>
          <div className="text-[11px] text-muted-foreground">{t("design.positionMapHint")}</div>
        </div>
        <div className="flex flex-wrap gap-2 text-[10px] text-muted-foreground">
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-primary" />{t("design.mapPrimer")}</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-warning" />{t("design.mapTarget")}</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-destructive" />{t("design.mapExcluded")}</span>
        </div>
      </div>
      <div className="overflow-x-auto rounded border bg-muted/10 px-1">
        <svg className="min-w-[620px]" viewBox={"0 0 " + width + " " + height} role="img" aria-label={t("design.positionMap")}>
          {drawRegions(regions.included || [], "fill-primary/10", 14, 10)}
          {drawRegions(regions.target || [], "fill-warning/30", 14, 10)}
          {drawRegions(regions.excluded || [], "fill-destructive/25", 14, 10)}
          <line x1={left} y1={top - 8} x2={width - right} y2={top - 8} className="stroke-border" strokeWidth="2" />
          {plottedPairs.map((pair, index) => {
            const y = top + index * rowHeight
            const leftStart = number(pair.left_start)
            const rightStart = number(pair.right_start)
            const productEnd = Math.max(leftStart + number(pair.product_size), rightStart + number(pair.right_length))
            return (
              <g key={pair.pair_id ?? index}>
                <line x1={x(leftStart)} y1={y} x2={x(productEnd)} y2={y} className="stroke-primary/30" strokeWidth="6" strokeLinecap="round" />
                <line x1={x(leftStart)} y1={y - 7} x2={x(leftStart + number(pair.left_length))} y2={y - 7} className="stroke-primary" strokeWidth="4" strokeLinecap="round" />
                <line x1={x(rightStart)} y1={y + 7} x2={x(rightStart + number(pair.right_length))} y2={y + 7} className="stroke-primary" strokeWidth="4" strokeLinecap="round" />
                <text x="6" y={y + 4} className="fill-muted-foreground" fontSize="10">#{index + 1}</text>
              </g>
            )
          })}
          {ticks.map((tick) => <g key={tick}><line x1={x(tick)} y1={height - 26} x2={x(tick)} y2={height - 20} className="stroke-border" /><text x={x(tick)} y={height - 8} textAnchor="middle" className="fill-muted-foreground" fontSize="10">{tick}</text></g>)}
        </svg>
      </div>
    </div>
  )
}
