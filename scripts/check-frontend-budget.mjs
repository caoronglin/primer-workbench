#!/usr/bin/env node
/**
 * Frontend bundle budget gate.
 *
 * Measures the gzip(-9) total of the built SPA (`frontend/dist`: JavaScript,
 * CSS and index.html; fonts and images are excluded) and compares it with
 * `frontend/bundle-baseline.json`.
 *
 * Two numbers are reported:
 *   - increment: current total minus the recorded baseline, failed when it
 *     exceeds the per-change limit (15 KiB by default).
 *   - absolute total: printed for release reporting; only failed when the
 *     baseline sets `max_total_gzip_bytes`.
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
const COUNTED_EXTENSIONS = new Set([".js", ".css", ".html"])

function walk(dir) {
  const out = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) out.push(...walk(full))
    else if (COUNTED_EXTENSIONS.has(path.extname(entry.name))) out.push(full)
  }
  return out
}

function measure() {
  if (!existsSync(DIST)) {
    console.error(`ERROR: ${path.relative(ROOT, DIST)} does not exist. Run "npm run build" in frontend/ first.`)
    process.exit(1)
  }
  const files = walk(DIST).sort()
  const entries = files.map((file) => ({
    path: path.relative(DIST, file).split(path.sep).join("/"),
    gzip_bytes: gzipSync(readFileSync(file), { level: 9 }).length,
  }))
  const total = entries.reduce((sum, entry) => sum + entry.gzip_bytes, 0)
  return { total, entries }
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
const { total, entries } = measure()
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
  total_gzip_bytes: total,
  total_kib: Number((total / 1024).toFixed(3)),
  files: entries,
}

if (mode === "update") {
  const limit = baseline?.increment_limit_bytes ?? DEFAULT_INCREMENT_LIMIT
  const dirty = report.dirty
  const next = {
    note: "Frontend gzip budget baseline. Rebaseline intentionally with: node scripts/check-frontend-budget.mjs --update",
    baseline_commit: head ? (dirty ? `${head}-dirty` : head) : null,
    total_gzip_bytes: total,
    increment_limit_bytes: limit,
    ...(baseline?.max_total_gzip_bytes != null ? { max_total_gzip_bytes: baseline.max_total_gzip_bytes } : {}),
    updated_at: report.measured_at,
    tools,
    files: entries,
  }
  writeFileSync(BASELINE_PATH, `${JSON.stringify(next, null, 2)}\n`)
  console.log(`Baseline updated: ${total} B / ${report.total_kib} KiB at ${head ?? "unknown commit"}`)
  process.exit(0)
}

console.log("Frontend bundle budget")
console.log(`  measured total : ${total} B / ${report.total_kib} KiB (${entries.length} files)`)
console.log(`  build tools    : node ${tools.node}, vite ${tools.vite}, vitest ${tools.vitest}`)
if (!baseline) {
  console.log("  baseline       : missing")
  if (mode === "report") process.exit(0)
  console.error(`ERROR: ${path.relative(ROOT, BASELINE_PATH)} is missing; create it with --update (intentional rebaseline).`)
  process.exit(1)
}

const limit = baseline.increment_limit_bytes ?? DEFAULT_INCREMENT_LIMIT
const delta = total - baseline.total_gzip_bytes
console.log(`  baseline       : ${baseline.total_gzip_bytes} B at ${baseline.baseline_commit ?? "unknown commit"}`)
console.log(`  increment      : ${delta >= 0 ? "+" : ""}${delta} B (limit ${limit} B)`)
if (baseline.max_total_gzip_bytes != null) {
  console.log(`  absolute limit : ${baseline.max_total_gzip_bytes} B (${total - baseline.max_total_gzip_bytes >= 0 ? "+" : ""}${total - baseline.max_total_gzip_bytes} B)`)
}

if (mode === "report") process.exit(0)

let failed = false
if (delta > limit) {
  console.error(`ERROR: bundle grew by ${delta} B, over the ${limit} B per-change budget.`)
  failed = true
}
if (baseline.max_total_gzip_bytes != null && total > baseline.max_total_gzip_bytes) {
  console.error(`ERROR: bundle total ${total} B exceeds the ${baseline.max_total_gzip_bytes} B absolute limit.`)
  failed = true
}
if (delta < -limit) {
  console.error(`ERROR: bundle shrank by ${-delta} B, far below the baseline. Rebaseline intentionally with --update.`)
  failed = true
}
if (failed) process.exit(1)

console.log("Bundle budget OK.")
if (statSync(BASELINE_PATH).size === 0) process.exit(1)
