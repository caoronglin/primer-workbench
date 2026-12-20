// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import Header, { MAX_HEADER_SEQUENCE_FILE_BYTES } from "./Header"

vi.mock("@/shared/api/hooks", () => ({
  useEngineHealth: () => ({ data: null, isLoading: false }),
}))

function renderHeader(props = {}) {
  return render(
    <LanguageProvider initialLang="en">
      <Header {...props} />
    </LanguageProvider>,
  )
}

function fileWithText(name, text, size = new TextEncoder().encode(text).length) {
  const file = new File([text], name, { type: "text/plain" })
  Object.defineProperty(file, "size", { configurable: true, value: size })
  Object.defineProperty(file, "text", { value: vi.fn().mockResolvedValue(text) })
  return file
}

function selectFile(file) {
  const input = document.querySelector('input[type="file"]')
  fireEvent.change(input, { target: { files: [file] } })
  return input
}

describe("Header sequence upload", () => {
  afterEach(() => cleanup())

  it("loads a small sequence file and resets the file input", async () => {
    const onSequenceUpload = vi.fn()
    const file = fileWithText("target.fa", ">target\nACGTACGTACGT\n")
    renderHeader({ onSequenceUpload })

    const input = selectFile(file)

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(">target\nACGTACGTACGT\n", "target.fa"))
    expect(file.text).toHaveBeenCalledTimes(1)
    expect(input.value).toBe("")
  })

  it("rejects an over-limit file before reading it and resets the input", () => {
    const file = fileWithText("large.fa", "A", MAX_HEADER_SEQUENCE_FILE_BYTES + 1)
    renderHeader({ onSequenceUpload: vi.fn() })

    const input = selectFile(file)

    expect(file.text).not.toHaveBeenCalled()
    expect(screen.getByRole("alert").textContent).toContain("64 MiB")
    expect(input.value).toBe("")
  })

  it("shows a visible alert when reading the file fails", async () => {
    const file = fileWithText("broken.fa", "A")
    file.text.mockRejectedValue(new Error("read failed"))
    renderHeader({ onSequenceUpload: vi.fn() })

    selectFile(file)

    expect((await screen.findByRole("alert")).textContent).toContain("Could not read this sequence file")
  })

  it("clears the previous error when another file is selected", async () => {
    const brokenFile = fileWithText("broken.fa", "A")
    brokenFile.text.mockRejectedValue(new Error("read failed"))
    const goodFile = fileWithText("good.fa", ">good\nACGTACGTACGT\n")
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    selectFile(brokenFile)
    expect(await screen.findByRole("alert")).toBeTruthy()

    selectFile(goodFile)

    expect(screen.queryByRole("alert")).toBeNull()
    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(">good\nACGTACGTACGT\n", "good.fa"))
  })
})

describe("Header compact controls", () => {
  afterEach(() => cleanup())

  it("collapses the low-frequency tools behind one trigger on narrow screens", () => {
    renderHeader()
    const trigger = screen.getByRole("button", { name: "More tools" })
    expect(trigger.getAttribute("aria-expanded")).toBe("false")
    expect(screen.queryByRole("menu")).toBeNull()

    fireEvent.click(trigger)
    expect(trigger.getAttribute("aria-expanded")).toBe("true")
    const menu = screen.getByRole("menu", { name: "More tools" })
    expect(menu.textContent).toContain("Guide")
    // The language entry keeps naming the language it switches *to*.
    expect(menu.textContent).toContain("切换到中文")
  })

  it("closes the tools menu on Escape and gives focus back to the trigger", () => {
    renderHeader()
    const trigger = screen.getByRole("button", { name: "More tools" })
    fireEvent.click(trigger)

    fireEvent.keyDown(document, { key: "Escape" })

    expect(screen.queryByRole("menu")).toBeNull()
    expect(document.activeElement).toBe(trigger)
  })

  it("marks the drawer toggle as a disclosure for the navigation it opens", () => {
    renderHeader({ mobileNavOpen: true })

    const toggle = screen.getByRole("button", { name: "Toggle sidebar" })
    expect(toggle.getAttribute("aria-expanded")).toBe("true")
    expect(toggle.getAttribute("aria-controls")).toBe("workbench-navigation")
  })

  it("names the loaded sequence and lets the user drop it again", () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ sequenceName: "tp53.fa", onSequenceUpload })

    const clear = screen.getByRole("button", { name: "Clear current sequence" })
    expect(screen.getByText("tp53.fa")).toBeTruthy()

    fireEvent.click(clear)
    expect(onSequenceUpload).toHaveBeenCalledWith("", "")
  })
})
