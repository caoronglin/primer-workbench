// Shared parser for the included / target / excluded region inputs.
//
// Two pages accept these fields and each used to carry its own implementation:
// Primer Design parsed `start-end` as a half-open range, while Batch split on
// `[-,，\s]+` and returned the second number as a *length* either way. The same
// text therefore meant different intervals:
//
//   "100-250"  Primer Design -> [100, 250)      Batch -> [100, 350)
//
// `batch_service` forwards those numbers to Primer3 unchanged as
// `SEQUENCE_INCLUDED_REGION=start,length`, so the Batch reading silently moved
// the region end by the start offset. A batch run and a single design over the
// same interval did not design the same interval, and nothing reported it.
//
// The parser lives here so both pages share one implementation and one set of
// accepted forms. Coordinates are Primer3-native: 0-based, and `length` is what
// Primer3 receives. Both syntaxes stay supported, with `start-end` the
// documented primary one; see the i18n placeholder.

/**
 * Parse a region input string into `{start, length}` objects.
 *
 * Accepted forms, in any mixture, separated by `;` / `；`:
 *   - `start-end`      e.g. `100-250`  -> `{start: 100, length: 150}` (half-open)
 *   - `start,length`   e.g. `100,150`  -> `{start: 100, length: 150}` (legacy)
 *   - `start length`   e.g. `100 150`  -> legacy whitespace form
 *
 * `invalid` is true when any non-empty entry could not be parsed, and
 * `outOfBounds` when a region runs past `templateLength` when one is known.
 * Malformed entries are dropped rather than coerced — a half-understood
 * interval is worse than none, because it looks valid on screen.
 */
export function parseRegions(str, templateLength = null) {
  if (!str || !String(str).trim()) {
    return { regions: [], invalid: false, outOfBounds: false, templateLength }
  }
  let invalid = false
  const regions = String(str)
    .split(/[;；]/)
    .map((entry) => entry.trim())
    .filter(Boolean)
    .flatMap((entry) => {
      const lengthPair =
        entry.match(/^(\d+)\s*(?:,|，)\s*(\d+)$/) || entry.match(/^(\d+)\s+(\d+)$/)
      const rangePair = entry.match(/^(\d+)\s*[-–—]\s*(\d+)$/)
      if (lengthPair) {
        const start = Number(lengthPair[1])
        const length = Number(lengthPair[2])
        if (Number.isSafeInteger(start) && Number.isSafeInteger(length) && length > 0) {
          return [{ start, length }]
        }
      } else if (rangePair) {
        const start = Number(rangePair[1])
        const end = Number(rangePair[2])
        if (Number.isSafeInteger(start) && Number.isSafeInteger(end) && end > start) {
          return [{ start, length: end - start }]
        }
      }
      invalid = true
      return []
    })
  const outOfBounds =
    Number.isSafeInteger(templateLength) &&
    regions.some(({ start, length }) => start + length > templateLength)
  return { regions, invalid, outOfBounds, templateLength }
}

/** Render regions as the half-open `[start,end)` ranges a user expects to read. */
export function regionsToPreview(regions) {
  return regions.map(({ start, length }) => `[${start},${start + length})`).join(" · ")
}

/** Convert to the `[start, length]` pair shape the batch API accepts. */
export function regionsToPairs(regions) {
  return regions.map(({ start, length }) => [start, length])
}
