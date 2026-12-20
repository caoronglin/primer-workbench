/**
 * Primer3 value parsing and formatting utilities.
 * Handles interval strings ("18-20-24"), range lists, region lists,
 * sequence formatting, and Boulder-IO serialisation.
 */

/**
 * Parse a Primer3 interval string like "18-20-24" or "59,60,61" or "80-200".
 * @param {string} s
 * @returns {number[]|null} Array of numbers, or null if unparseable.
 */
export function parseInterval(s) {
  if (s == null) return null
  const text = String(s).trim()
  if (!text) return null
  const parts = text.split(/[-,，\s]+/).filter(Boolean).map(Number)
  if (parts.length === 0 || parts.some(Number.isNaN)) return null
  return parts
}

/**
 * Format min/opt/max (or any length-2/3 numeric tuple) as a Primer3 interval string.
 * @param {number} min
 * @param {number} [opt]
 * @param {number} [max]
 * @returns {string}
 */
export function formatInterval(min, opt, max) {
  const parts = [min, opt, max].filter((v) => v != null && !Number.isNaN(v))
  return parts.join("-")
}

/**
 * Parse a space/semicolon/comma separated list of numeric ranges, e.g. "80-200 300-400".
 * @param {string} s
 * @returns {Array<[number,number]>}
 */
export function parseRangeList(s) {
  if (!s) return []
  const segments = String(s).split(/[;；]+/).map((seg) => seg.trim()).filter(Boolean)
  const result = []
  for (const seg of segments) {
    const parts = seg.split(/[-,，\s]+/).filter(Boolean).map(Number)
    if (parts.length >= 2 && parts.every(Number.isFinite)) {
      result.push([parts[0], parts[1]])
    }
  }
  return result
}

/**
 * Parse a Primer3 region list of the form "start,length start,length ..."
 * Accepts comma, hyphen, or whitespace separators; returns array of [start, length].
 * @param {string} s
 * @returns {Array<[number,number]>}
 */
export function parseRegionList(s) {
  if (!s) return []
  return String(s)
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((tok) => {
      const parts = tok.split(/[,\-，、]+/).filter(Boolean).map(Number)
      if (parts.length === 2 && parts.every(Number.isFinite)) return [parts[0], parts[1]]
      return null
    })
    .filter(Boolean)
}

/**
 * Pretty-print a raw primer/probe sequence: uppercase, grouped every 10 bases with a space,
 * in chunks of 60 per line (FASTA-style wrapping).
 * @param {string} seq
 * @param {number} [groupSize=10]
 * @param {number} [lineWidth=60]
 * @returns {string}
 */
export function formatPrimerSequence(seq, groupSize = 10, lineWidth = 60) {
  if (!seq) return ""
  const cleaned = String(seq).toUpperCase().replace(/[^ACGTN]/g, "")
  const grouped = []
  for (let i = 0; i < cleaned.length; i += groupSize) {
    grouped.push(cleaned.slice(i, i + groupSize))
  }
  const lines = []
  for (let i = 0; i < grouped.length; i += Math.ceil(lineWidth / groupSize)) {
    lines.push(grouped.slice(i, i + Math.ceil(lineWidth / groupSize)).join(" "))
  }
  return lines.join("\n")
}

/**
 * Validate a DNA sequence, returning { ok, cleaned, issues }.
 * @param {string} seq
 * @param {object} [opts]
 * @param {boolean} [opts.allowN=true]
 * @param {boolean} [opts.allowLower=true]
 * @param {boolean} [opts.strict=false] - ACGT only
 * @returns {{ok: boolean, cleaned: string, issues: string[]}}
 */
export function validateSequence(seq, opts = {}) {
  const { allowN = true, allowLower = true, strict = false } = opts
  const issues = []
  if (!seq || typeof seq !== "string") {
    return { ok: false, cleaned: "", issues: ["Sequence is empty"] }
  }
  const raw = String(seq)
  // Strip FASTA headers / whitespace
  const lines = raw.split(/\r?\n/).filter((line) => {
    const t = line.trim()
    return !t.startsWith(">") && !t.startsWith("@") && t !== "+"
  })
  const joined = lines.join("").replace(/\s+/g, "")
  const upper = joined.toUpperCase()
  const validChars = strict ? "ACGT" : allowN ? "ACGTN" : "ACGT"
  let cleaned = ""
  let invalidCount = 0
  const invalidSet = new Set()
  for (const ch of upper) {
    if (validChars.includes(ch)) {
      cleaned += ch
    } else {
      invalidCount += 1
      invalidSet.add(ch)
    }
  }
  if (invalidCount > 0) {
    issues.push(`Removed ${invalidCount} invalid character(s): ${Array.from(invalidSet).join(", ")}`)
  }
  if (!allowLower && /[a-z]/.test(joined)) {
    issues.push("Lowercase characters were converted to uppercase")
  }
  if (cleaned.length === 0) {
    issues.push("Sequence contains no valid bases")
  }
  return { ok: issues.length === 0, cleaned, issues }
}

/**
 * Convert a flat parameter object to Boulder-IO format (key=value lines).
 * Arrays are serialised as space-separated values (Primer3 convention).
 * Nested objects/arrays-of-arrays are JSON-stringified.
 * @param {object} params
 * @returns {string}
 */
export function toBoulderIO(params) {
  if (!params || typeof params !== "object") return ""
  const lines = []
  for (const [key, value] of Object.entries(params)) {
    if (value == null) continue
    if (Array.isArray(value)) {
      if (value.length === 0) {
        lines.push(`${key}=`)
      } else if (Array.isArray(value[0])) {
        // List of intervals/ranges: separate ranges with spaces, pairs with "-"
        lines.push(`${key}=${value.map((pair) => pair.join("-")).join(" ")}`)
      } else if (typeof value[0] === "number" || typeof value[0] === "string") {
        lines.push(`${key}=${value.join(" ")}`)
      } else {
        lines.push(`${key}=${JSON.stringify(value)}`)
      }
    } else if (typeof value === "object") {
      lines.push(`${key}=${JSON.stringify(value)}`)
    } else if (typeof value === "boolean") {
      lines.push(`${key}=${value ? "1" : "0"}`)
    } else {
      lines.push(`${key}=${value}`)
    }
  }
  lines.push("=")
  return lines.join("\n")
}

/**
 * Parse Boulder-IO text into a parameter object.
 * Handles multi-record input split by "=" lines.
 * @param {string} text
 * @returns {object[]} Array of record objects.
 */
export function fromBoulderIO(text) {
  if (!text) return []
  const records = []
  let current = {}
  for (const rawLine of String(text).split(/\r?\n/)) {
    const line = rawLine.trim()
    if (line === "=") {
      if (Object.keys(current).length > 0) records.push(current)
      current = {}
      continue
    }
    const eq = line.indexOf("=")
    if (eq === -1) continue
    const key = line.slice(0, eq).trim()
    const value = line.slice(eq + 1).trim()
    if (!key) continue
    // Try to coerce: number, numeric range, JSON, or string
    if (value === "") {
      current[key] = ""
    } else if (/^-?\d+(\.\d+)?$/.test(value)) {
      current[key] = Number(value)
    } else if (/^-?\d+(\.\d+)?([\s,-，、]-?\d+(\.\d+)?)+$/.test(value)) {
      // Numeric list / range list
      const nums = value.split(/[\s,，、]+/).map((p) => {
        const [a, b] = p.split("-")
        if (b != null) return [Number(a), Number(b)]
        return Number(a)
      })
      current[key] = nums
    } else if (value.startsWith("{") || value.startsWith("[")) {
      try { current[key] = JSON.parse(value) } catch { current[key] = value }
    } else if (value === "1" || value === "0") {
      current[key] = value === "1"
    } else {
      current[key] = value
    }
  }
  if (Object.keys(current).length > 0) records.push(current)
  return records
}
