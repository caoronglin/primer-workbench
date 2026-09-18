import axe from "axe-core"

/**
 * Run axe-core against a rendered container and return human-readable
 * violations. jsdom has no layout engine, so `color-contrast` is disabled;
 * contrast and visual checks stay in the manual browser pass.
 */
export async function findA11yViolations(container) {
  const results = await axe.run(container, {
    rules: {
      "color-contrast": { enabled: false },
    },
  })
  return results.violations.map((violation) => ({
    id: violation.id,
    impact: violation.impact ?? "unknown",
    help: violation.help,
    nodes: violation.nodes.length,
    targets: violation.nodes.map((node) => node.target.join(" ")),
    sample: violation.nodes[0]?.html?.slice(0, 240),
  }))
}
