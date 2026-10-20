#!/usr/bin/env node
/**
 * Frontend bundle budget gate.
 *
 * Measures the built SPA (`frontend/dist`) and compares it with
 * `frontend/bundle-baseline.json`:
 *   - JavaScript, CSS and HTML: gzip(-9) bytes, used for the code budget.
 *   - Fonts: raw bytes served by the static host, used for the font budget.
 *   - Other files: raw static asset bytes (images, maps, and other assets).
 *
 * Two numbers are reported:
 *   - increment: current total minus the recorded baseline, failed when it
 *     exceeds the per-change limit (15 KiB by default).
 *   - absolute code total: printed for release reporting; only failed when the
 *     baseline sets `max_total_gzip_bytes`.
 *   - font total and largest font: failed when they exceed their configured
 *     limits in the baseline.
 *
 * Usage:
 *   node scripts/check-frontend-budget.mjs            # compare, fail on excess
 *   node scripts/check-frontend-budget.mjs --report   # print only
 *   node scripts/check-frontend-budget.mjs --update   # rebaseline intentionally
 */
import { execFileSync } from "node:child_process"
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { gzipSync } from "node:zlib"

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const DIST = path.join(ROOT, "frontend", "dist")
const BASELINE_PATH = path.join(ROOT, "frontend", "bundle-baseline.json")
const DEFAULT_INCREMENT_LIMIT = 15 * 1024
const CODE_EXTENSIONS = new Set([".js", ".css", ".html"])
const FONT_EXTENSIONS = new Set([".woff", ".woff2", ".ttf", ".otf", ".eot"])
const DEFAULT_MAX_FONT_BYTES = 14 * 1024 * 1024
const DEFAULT_MAX_SINGLE_FONT_BYTES = 4.5 * 1024 * 1024

function walk(dir) {
  const out = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) out.push(...walk(full))
    else out.push(full)
  }
  return out
}

function measure() {
  if (!existsSync(DIST)) {
    console.error(`ERROR: ${path.relative(ROOT, DIST)} does not exist. Run "pnpm --dir frontend run build" first.`)
    process.exit(1)
  }
  const files = walk(DIST).sort()
  const entries = files.map((file) => {
    const extension = path.extname(file).toLowerCase()
    const rawBytes = statSync(file).size
    const category = CODE_EXTENSIONS.has(extension)
      ? "code"
      : FONT_EXTENSIONS.has(extension)
        ? "font"
        : "other_static"
    return {
      path: path.relative(DIST, file).split(path.sep).join("/"),
      category,
      raw_bytes: rawBytes,
      ...(category === "code" ? { gzip_bytes: gzipSync(readFileSync(file), { level: 9 }).length } : {}),
    }
  })
  const sum = (predicate, key) => entries.reduce((total, entry) => (
    predicate(entry) ? total + entry[key] : total
  ), 0)
  const codeGzipByType = Object.fromEntries([".js", ".css", ".html"].map((extension) => {
    const key = { ".js": "javascript", ".css": "css", ".html": "html" }[extension]
    return [key, sum((entry) => entry.category === "code" && path.extname(entry.path).toLowerCase() === extension, "gzip_bytes")]
  }))
  const fonts = entries.filter((entry) => entry.category === "font")
  const largestFontBytes = fonts.reduce((largest, entry) => Math.max(largest, entry.raw_bytes), 0)
  return {
    entries,
    codeGzipByType,
    codeGzipTotalBytes: Object.values(codeGzipByType).reduce((total, bytes) => total + bytes, 0),
    fontTransferredBytes: sum((entry) => entry.category === "font", "raw_bytes"),
    fontCount: fonts.length,
    largestFontBytes,
    otherStaticAssetBytes: sum((entry) => entry.category === "other_static", "raw_bytes"),
    totalStaticAssetBytes: sum(() => true, "raw_bytes"),
  }
}

function readBaseline() {
  if (!existsSync(BASELINE_PATH)) return null
  return JSON.parse(readFileSync(BASELINE_PATH, "utf8"))
}

function gitHead() {
  try {
    return execFileSync("git", ["rev-parse", "HEAD"], { cwd: ROOT, encoding: "utf8" }).trim()
  } catch {
    return null
  }
}

function toolVersions() {
  const version = (pkg) => {
    try {
      return JSON.parse(readFileSync(path.join(ROOT, "frontend", "node_modules", pkg, "package.json"), "utf8")).version
    } catch {
      return "unknown"
    }
  }
  return { node: process.version, vite: version("vite"), vitest: version("vitest") }
}

const mode = process.argv.includes("--update") ? "update" : process.argv.includes("--report") ? "report" : "check"
const measured = measure()
const baseline = readBaseline()
const head = gitHead()
const tools = toolVersions()

const report = {
  measured_at: new Date().toISOString(),
  commit: head,
  dirty: (() => {
    try {
      return execFileSync("git", ["status", "--porcelain"], { cwd: ROOT, encoding: "utf8" }).trim().length > 0
    } catch {
      return null
    }
  })(),
  tools,
  code_gzip_total_bytes: measured.codeGzipTotalBytes,
  code_gzip_by_type: measured.codeGzipByType,
  font_transferred_bytes: measured.fontTransferredBytes,
  font_count: measured.fontCount,
  largest_font_bytes: measured.largestFontBytes,
  other_static_asset_bytes: measured.otherStaticAssetBytes,
  total_static_asset_bytes: measured.totalStaticAssetBytes,
  files: measured.entries,
}

if (mode === "update") {
  const limit = baseline?.increment_limit_bytes ?? DEFAULT_INCREMENT_LIMIT
  const maxFontBytes = baseline?.max_font_bytes ?? DEFAULT_MAX_FONT_BYTES
  const maxSingleFontBytes = baseline?.max_single_font_bytes ?? DEFAULT_MAX_SINGLE_FONT_BYTES
  const dirty = report.dirty
  const next = {
    note: "Frontend asset budget baseline. Code is gzip(-9); font and other static sizes are raw bytes. Rebaseline intentionally with: node scripts/check-frontend-budget.mjs --update",
    baseline_commit: head ? (dirty ? `${head}-dirty` : head) : null,
    code_gzip_total_bytes: measured.codeGzipTotalBytes,
    code_gzip_by_type: measured.codeGzipByType,
    font_transferred_bytes: measured.fontTransferredBytes,
    font_count: measured.fontCount,
    largest_font_bytes: measured.largestFontBytes,
    other_static_asset_bytes: measured.otherStaticAssetBytes,
    total_static_asset_bytes: measured.totalStaticAssetBytes,
    increment_limit_bytes: limit,
    max_font_bytes: maxFontBytes,
    max_single_font_bytes: maxSingleFontBytes,
    ...(baseline?.max_total_gzip_bytes != null ? { max_total_gzip_bytes: baseline.max_total_gzip_bytes } : {}),
    updated_at: report.measured_at,
    tools,
    files: measured.entries,
  }
  writeFileSync(BASELINE_PATH, `${JSON.stringify(next, null, 2)}\n`)
  console.log(`Baseline updated: ${measured.codeGzipTotalBytes} B code gzip, ${measured.fontTransferredBytes} B fonts, ${measured.totalStaticAssetBytes} B static assets at ${head ?? "unknown commit"}`)
  process.exit(0)
}

console.log("Frontend bundle budget")
console.log(`  code gzip total: ${measured.codeGzipTotalBytes} B (${measured.entries.filter((entry) => entry.category === "code").length} files)`)
console.log(`    JavaScript   : ${measured.codeGzipByType.javascript} B gzip`)
console.log(`    CSS          : ${measured.codeGzipByType.css} B gzip`)
console.log(`    HTML         : ${measured.codeGzipByType.html} B gzip`)
console.log(`  font bytes     : ${measured.fontTransferredBytes} B (${measured.fontCount} files; largest ${measured.largestFontBytes} B)`)
console.log(`  other static   : ${measured.otherStaticAssetBytes} B`)
console.log(`  total static   : ${measured.totalStaticAssetBytes} B raw`)
console.log(`  build tools    : node ${tools.node}, vite ${tools.vite}, vitest ${tools.vitest}`)
if (!baseline) {
  console.log("  baseline       : missing")
  if (mode === "report") process.exit(0)
  console.error(`ERROR: ${path.relative(ROOT, BASELINE_PATH)} is missing; create it with --update (intentional rebaseline).`)
  process.exit(1)
}

const limit = baseline.increment_limit_bytes ?? DEFAULT_INCREMENT_LIMIT
const baselineCodeTotal = baseline.code_gzip_total_bytes ?? baseline.total_gzip_bytes
const delta = measured.codeGzipTotalBytes - baselineCodeTotal
console.log(`  code baseline  : ${baselineCodeTotal} B at ${baseline.baseline_commit ?? "unknown commit"}`)
console.log(`  increment      : ${delta >= 0 ? "+" : ""}${delta} B (limit ${limit} B)`)
if (baseline.max_total_gzip_bytes != null) {
  console.log(`  code limit     : ${baseline.max_total_gzip_bytes} B (${measured.codeGzipTotalBytes - baseline.max_total_gzip_bytes >= 0 ? "+" : ""}${measured.codeGzipTotalBytes - baseline.max_total_gzip_bytes} B)`)
}
if (baseline.max_font_bytes != null) {
  console.log(`  font limit     : ${baseline.max_font_bytes} B (${measured.fontTransferredBytes - baseline.max_font_bytes >= 0 ? "+" : ""}${measured.fontTransferredBytes - baseline.max_font_bytes} B)`)
}
if (baseline.max_single_font_bytes != null) {
  console.log(`  single font max: ${baseline.max_single_font_bytes} B (${measured.largestFontBytes - baseline.max_single_font_bytes >= 0 ? "+" : ""}${measured.largestFontBytes - baseline.max_single_font_bytes} B)`)
}

if (mode === "report") process.exit(0)

let failed = false
if (delta > limit) {
  console.error(`ERROR: bundle grew by ${delta} B, over the ${limit} B per-change budget.`)
  failed = true
}
if (baseline.max_total_gzip_bytes != null && measured.codeGzipTotalBytes > baseline.max_total_gzip_bytes) {
  console.error(`ERROR: code gzip total ${measured.codeGzipTotalBytes} B exceeds the ${baseline.max_total_gzip_bytes} B absolute limit.`)
  failed = true
}
if (delta < -limit) {
  console.error(`ERROR: bundle shrank by ${-delta} B, far below the baseline. Rebaseline intentionally with --update.`)
  failed = true
}
if (baseline.max_font_bytes != null && measured.fontTransferredBytes > baseline.max_font_bytes) {
  console.error(`ERROR: font bytes ${measured.fontTransferredBytes} B exceed the ${baseline.max_font_bytes} B limit.`)
  failed = true
}
if (baseline.max_single_font_bytes != null && measured.largestFontBytes > baseline.max_single_font_bytes) {
  console.error(`ERROR: largest font ${measured.largestFontBytes} B exceeds the ${baseline.max_single_font_bytes} B limit.`)
  failed = true
}
if (failed) process.exit(1)

console.log("Bundle budget OK.")
if (statSync(BASELINE_PATH).size === 0) process.exit(1)
