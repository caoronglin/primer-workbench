// @vitest-environment jsdom
import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"

import { Tabs, TabsList, TabsTrigger, TabsContent } from "./tabs"

function DemoTabs({ onKeyDown } = {}) {
  const [value, setValue] = useState("a")
  return (
    <Tabs value={value} onValueChange={setValue}>
      <TabsList>
        <TabsTrigger value="a">Tab A</TabsTrigger>
        <TabsTrigger value="b" onKeyDown={onKeyDown}>Tab B</TabsTrigger>
        <TabsTrigger value="c">Tab C</TabsTrigger>
      </TabsList>
      <TabsContent value="a"><div>Panel A</div></TabsContent>
      <TabsContent value="b"><div>Panel B</div></TabsContent>
      <TabsContent value="c"><div>Panel C</div></TabsContent>
    </Tabs>
  )
}

function TwoGroups() {
  return (
    <>
      <Tabs value="a" onValueChange={() => {}}>
        <TabsList>
          <TabsTrigger value="a">Group 1 A</TabsTrigger>
        </TabsList>
        <TabsContent value="a"><div>Group 1 panel</div></TabsContent>
      </Tabs>
      <Tabs value="a" onValueChange={() => {}}>
        <TabsList>
          <TabsTrigger value="a">Group 2 A</TabsTrigger>
        </TabsList>
        <TabsContent value="a"><div>Group 2 panel</div></TabsContent>
      </Tabs>
    </>
  )
}

afterEach(() => {
  cleanup()
})

describe("Tabs (WAI-ARIA)", () => {
  it("renders a tablist, a tabpanel, and links them via aria-controls / aria-labelledby", () => {
    render(<DemoTabs />)

    expect(screen.getByRole("tablist").hasAttribute("data-tabs-list")).toBe(true)
    const tabs = screen.getAllByRole("tab")
    expect(tabs).toHaveLength(3)

    const panel = screen.getByRole("tabpanel")
    expect(panel.textContent).toContain("Panel A")

    const activeTab = tabs[0]
    expect(activeTab.getAttribute("aria-selected")).toBe("true")
    expect(tabs[1].getAttribute("aria-selected")).toBe("false")
    expect(tabs[2].getAttribute("aria-selected")).toBe("false")

    const activePanel = screen.queryAllByRole("tabpanel")
    expect(activePanel).toHaveLength(1)
    expect(panel.getAttribute("aria-labelledby")).toBe(activeTab.id)
    expect(activeTab.getAttribute("aria-controls")).toBe(panel.id)
  })

  it("keeps inactive panels mounted but hidden so aria-controls never dangles", () => {
    render(<DemoTabs />)

    const panels = screen.getAllByRole("tabpanel", { hidden: true })
    expect(panels).toHaveLength(3)
    expect(panels.map((p) => p.hasAttribute("hidden"))).toEqual([false, true, true])

    for (const tab of screen.getAllByRole("tab")) {
      const controlled = document.getElementById(tab.getAttribute("aria-controls"))
      expect(controlled).not.toBeNull()
      expect(controlled.getAttribute("role")).toBe("tabpanel")
    }
  })

  it("keeps a roving tabIndex: active trigger is 0, inactive triggers are -1", () => {
    render(<DemoTabs />)

    const tabs = screen.getAllByRole("tab")
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1, -1])
  })

  it("moves focus and auto-activates on ArrowRight / ArrowLeft / Home / End, wrapping at the edges", () => {
    render(<DemoTabs />)

    const tabs = screen.getAllByRole("tab")
    const [first, second, third] = tabs

    first.focus()
    fireEvent.keyDown(first, { key: "ArrowRight" })
    expect(document.activeElement).toBe(second)
    expect(second.getAttribute("aria-selected")).toBe("true")
    expect(screen.getByRole("tabpanel").textContent).toContain("Panel B")

    fireEvent.keyDown(second, { key: "ArrowLeft" })
    expect(document.activeElement).toBe(first)
    expect(first.getAttribute("aria-selected")).toBe("true")

    second.focus()
    fireEvent.keyDown(second, { key: "Home" })
    expect(document.activeElement).toBe(first)

    fireEvent.keyDown(second, { key: "End" })
    expect(document.activeElement).toBe(third)
    expect(third.getAttribute("aria-selected")).toBe("true")

    fireEvent.keyDown(first, { key: "ArrowLeft" })
    expect(document.activeElement).toBe(third)
  })

  it("generates unique trigger/panel ids for two groups that reuse the same value", () => {
    render(<TwoGroups />)

    const tabs = screen.getAllByRole("tab")
    expect(tabs).toHaveLength(2)
    const ids = tabs.map((tab) => tab.id)
    expect(new Set(ids).size).toBe(2)

    const panelIds = tabs.map((tab) => tab.getAttribute("aria-controls"))
    expect(new Set(panelIds).size).toBe(2)
    for (const panelId of panelIds) {
      expect(document.getElementById(panelId)).not.toBeNull()
    }
  })

  it("calls a consumer onKeyDown before running tab navigation", () => {
    const onKeyDown = vi.fn()
    render(<DemoTabs onKeyDown={onKeyDown} />)

    const second = screen.getByRole("tab", { name: "Tab B" })
    second.focus()
    fireEvent.keyDown(second, { key: "ArrowRight" })

    expect(onKeyDown).toHaveBeenCalledTimes(1)
    expect(onKeyDown.mock.calls[0][0].key).toBe("ArrowRight")
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Tab C" }))
  })

  it("only clones TabsTrigger children, leaving other children untouched", () => {
    render(
      <Tabs value="a" onValueChange={() => {}}>
        <TabsList>
          <span data-testid="list-label">Group label</span>
          <TabsTrigger value="a">A</TabsTrigger>
        </TabsList>
        <TabsContent value="a"><div>Panel A</div></TabsContent>
      </Tabs>,
    )

    const label = screen.getByTestId("list-label")
    expect(label.textContent).toBe("Group label")
    expect(label.hasAttribute("data-tabs-trigger")).toBe(false)
    expect(screen.getAllByRole("tab")).toHaveLength(1)
  })
})
