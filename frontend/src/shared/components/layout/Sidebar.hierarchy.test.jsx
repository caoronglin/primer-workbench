// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { NAV_ITEMS } from "@/app/navigation"
import Sidebar from "@/shared/components/layout/Sidebar"

function renderSidebar(props = {}) {
  return render(<Sidebar activeView="primer-design" onNavigate={() => {}} {...props} />)
}

describe("Sidebar information hierarchy", () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it("shows the version with the same V prefix in both expanded and collapsed states", () => {
    const { unmount } = renderSidebar()
    expect(screen.getByText(`Primer3 引物设计平台 · V${__APP_VERSION__}`)).toBeTruthy()
    unmount()

    renderSidebar({ collapsed: true })
    expect(screen.getByText(`V${__APP_VERSION__}`)).toBeTruthy()
  })

  it("keeps the help guide out of the sidebar entirely", () => {
    renderSidebar()
    // The route stays reachable; what goes away is a nav slot for a document
    // that costs a full row on every screen to say something the app already
    // shows inline.
    expect(screen.queryByText("使用帮助")).toBeNull()
    expect(screen.queryByText("Help & Guide")).toBeNull()
    // Removing the entry must not remove the route.
    expect(NAV_ITEMS.some((item) => item.id === "usage")).toBe(true)
  })

  it("lists the workspaces in the primary list and folds only the archived page away", () => {
    renderSidebar()

    const group = screen.getByTestId("nav-other")
    expect(group).toBeTruthy()
    // Collapsed by default: the archived page is reachable, not advertised.
    expect(group.querySelector("details")?.open ?? false).toBe(false)
    expect(group.textContent).toContain("甲基化引物（实验）")
    // The real workspaces are rows of the primary list, not entries of the
    // folded section.
    expect(group.textContent).not.toContain("克隆检查")
    expect(group.textContent).not.toContain("合成优化")
    // The primary workflow stays where it is, with the two workspaces beside it.
    expect(screen.getByText("引物设计（单）")).toBeTruthy()
    expect(screen.getByText("特异性检查")).toBeTruthy()
    expect(screen.getByText("克隆检查")).toBeTruthy()
    expect(screen.getByText("合成优化")).toBeTruthy()
  })

  it("names the feature on hover once the sidebar is collapsed", () => {
    renderSidebar({ collapsed: true })

    const entry = screen.getByRole("button", { name: "特异性检查" })
    // A collapsed rail shows only an icon, so the label has to arrive on
    // hover. `title` alone answers this after a beat with no visual styling;
    // the project already has a hover tooltip, and it must be the one used.
    expect(entry.getAttribute("data-tooltip")).toBe("特异性检查")
  })

  it("shows that name while the pointer is on the entry", () => {
    renderSidebar({ collapsed: true })
    const entry = screen.getByRole("button", { name: "特异性检查" })

    expect(screen.queryByRole("tooltip")).toBeNull()

    fireEvent.mouseEnter(entry)
    // Tailwind compiles `group-hover:` inside `@media (hover:hover)`, which a
    // touch-primary or headless client reports as not matching — a CSS-only
    // tooltip would simply never appear there. React state has no such gate.
    expect(screen.getByRole("tooltip").textContent).toBe("特异性检查")

    fireEvent.mouseLeave(entry)
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("shows the name on keyboard focus too", () => {
    renderSidebar({ collapsed: true })
    fireEvent.focus(screen.getByRole("button", { name: "特异性检查" }))
    expect(screen.getByRole("tooltip").textContent).toBe("特异性检查")
  })

  it("marks the active feature strongly enough to find at a glance", () => {
    renderSidebar({ activeView: "cloning" })

    const active = screen.getByRole("button", { name: "克隆检查" })
    expect(active.getAttribute("aria-current")).toBe("page")
    expect(String(active.className)).toMatch(/bg-\[var\(--sidebar-active\)\]/)
    // `text-primary` resolved to nothing — `--primary` is not defined in this
    // theme — and the button variant's colour won the cascade anyway, so the
    // active row rendered body text dark beside a teal bar. The colour comes
    // from the `.nav-item[data-nav-active]` rule in theme.css, which only sets
    // the token that does exist.
    expect(active.getAttribute("data-nav-active")).toBe("true")
    // The accent marker is a sibling that slides between rows rather than a
    // border on the active row: a border would shift the row by 2px every time
    // the selection moved.
    const marker = active.closest("ul")?.querySelector('[data-nav-indicator="visible"]')
    expect(marker).toBeTruthy()
    expect(String(active.className)).not.toMatch(/border-l-2/)
    const list = active.closest("ul")
    const rowIndex = [...list.querySelectorAll(":scope > li > button")].indexOf(active)
    expect(marker.style.top).toBe(`${rowIndex * 38 + 18}px`)
    expect(marker.style.inset).toBe("")
  })
})
