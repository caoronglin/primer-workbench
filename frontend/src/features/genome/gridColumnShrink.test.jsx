// @vitest-environment jsdom
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { parse } from "@babel/parser"
import { describe, expect, it } from "vitest"

/**
 * A CSS grid item defaults to `min-width: auto`, so a column keeps its content's
 * intrinsic minimum instead of shrinking to the track. `minmax(0, …)` in the
 * track definition only caps the *track*; without `min-w-0` on the item, long
 * FASTA names, IDs and BED rows pushed the first column past the viewport at
 * 375px, and the resulting scrollbar landed inside <main> rather than on the
 * document, so a page-level `scrollWidth` assertion stayed green.
 *
 * jsdom performs no layout, so this asserts the class contract that produces
 * the behaviour. The 375px measurement itself is recorded in
 * docs/optimization/viewport-keyboard-zoom-verification-2026-10-08.md.
 *
 * The source is parsed as JSX rather than scanned with a regex: a column may be
 * a component (`<Card className="min-w-0">`), and JSX attributes contain `>`
 * inside expressions (`onChange={(e) => setX(e.target.value > 0)}`), which a
 * tag scanner truncates on and then mistakes nested markup for grid columns.
 */
const FRONTEND_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..")

const PAGES = [
  { file: "src/features/genome/GenomeWorkspace.jsx", columns: "lg:grid-cols-[minmax(0,440px)_1fr]" },
  { file: "src/features/methylation/MethylationDesignPage.jsx", columns: "lg:grid-cols-[minmax(0,460px)_1fr]" },
  { file: "src/features/jobs/JobHistoryPage.jsx", columns: "lg:grid-cols-[minmax(0,1fr)_minmax(16rem,0.7fr)]" },
]

/** Static className of a JSX opening element, or "" when it carries none. */
function staticClassName(openingElement) {
  for (const attribute of openingElement.attributes ?? []) {
    if (attribute.type !== "JSXAttribute" || attribute.name?.name !== "className") continue
    const value = attribute.value
    if (value?.type === "StringLiteral") return value.value
    if (value?.type === "JSXExpressionContainer" && value.expression?.type === "StringLiteral") {
      return value.expression.value
    }
  }
  return ""
}

/** The element a `{…}` child renders, unwrapping the common guard expressions. */
function elementFromExpression(expression) {
  if (!expression) return null
  switch (expression.type) {
    case "JSXElement":
    case "JSXFragment":
      return expression
    case "ConditionalExpression":
      return elementFromExpression(expression.consequent) ?? elementFromExpression(expression.alternate)
    case "LogicalExpression":
      return elementFromExpression(expression.right)
    default:
      return null
  }
}

/** Direct element children of the JSX element carrying `columns` in its className. */
function directGridChildren(source, columns) {
  const ast = parse(source, { sourceType: "module", plugins: ["jsx"] })
  let found = null

  const walk = (node) => {
    if (found || !node || typeof node !== "object") return
    if (Array.isArray(node)) {
      for (const child of node) walk(child)
      return
    }
    if (node.type === "JSXElement" && staticClassName(node.openingElement).includes(columns)) {
      found = node.children
        .map((child) => (child.type === "JSXElement" ? child : elementFromExpression(child.expression)))
        .filter((child) => child?.type === "JSXElement")
      return
    }
    for (const [key, value] of Object.entries(node)) {
      if (key === "loc" || key === "leadingComments" || key === "trailingComments") continue
      walk(value)
    }
  }

  walk(ast.program)
  return found
}

describe("two-column annotation grids", () => {
  for (const { file, columns } of PAGES) {
    it(`${file} lets each column shrink instead of forcing horizontal overflow`, () => {
      const source = readFileSync(join(FRONTEND_ROOT, file), "utf8")
      const children = directGridChildren(source, columns)
      expect(children, `${file} no longer renders ${columns}`).not.toBeNull()
      expect(children.length, `${file} grid columns not found`).toBeGreaterThanOrEqual(2)
      for (const child of children) {
        const className = staticClassName(child.openingElement)
        expect(
          className.split(/\s+/).includes("min-w-0"),
          `${file} grid column <${child.openingElement.name.name}> class "${className}" needs min-w-0 to shrink below its content width`,
        ).toBe(true)
      }
    })
  }
})