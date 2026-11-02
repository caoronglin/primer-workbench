import { describe, expect, it } from "vitest"
import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"

const FEATURE_DIR = join(process.cwd(), "src", "features")

function jsxFiles(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) return jsxFiles(full)
    return entry.name.endsWith(".jsx") && !entry.name.includes(".test.") ? [full] : []
  })
}

// A busy indicator next to a text label is decoration: the label already
// announces "uploading" / "indexing". Without aria-hidden the SVG is also
// walked by assistive tech, which is why five of the eighteen call sites had
// it and thirteen did not — the same widget read two different ways.
describe("decorative busy indicators", () => {
  it("hides every Loader2 that sits beside a text label", () => {
    const offenders = []
    for (const file of jsxFiles(FEATURE_DIR)) {
      const text = readFileSync(file, "utf8")
      const lines = text.split("\n")
      lines.forEach((line, i) => {
        if (!line.includes("<Loader2")) return
        if (line.includes("aria-hidden")) return
        // The indicator is decorative only when the same element renders a
        // label next to it. A standalone spinner is the only content and must
        // stay in the accessibility tree.
        if (!line.includes("</span>") && !line.includes("</div>")) return
        offenders.push(`${file}:${i + 1}`)
      })
    }
    expect(offenders).toEqual([])
  })
})
