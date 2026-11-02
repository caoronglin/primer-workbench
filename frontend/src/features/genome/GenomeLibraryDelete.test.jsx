// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import { findA11yViolations } from "@/test-utils/a11y"
import GenomeLibraryPanel from "./GenomeLibraryPanel"

const genomes = [
  { genome_id: "g0", name: "Template 0", sequence_count: 1 },
  { genome_id: "g1", name: "Template 1", sequence_count: 2, resource_id: "r1" },
]
// The panel takes the mutation as a prop, so a refused delete has to prove it
// left the library untouched rather than that an error string was rendered.
const deleteGenome = vi.fn()

function fixture(props = {}, language = "en") {
  return (
    <LanguageProvider initialLang={language}>
      <GenomeLibraryPanel
        genomes={genomes}
        onSelect={vi.fn()}
        onDeleted={vi.fn()}
        onDeleteGenome={deleteGenome}
        {...props}
      />
    </LanguageProvider>
  )
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  deleteGenome.mockReset()
})

describe("library delete entry", () => {
  it("asks before deleting and passes the genome id to the mutation", async () => {
    deleteGenome.mockImplementation((_id, options) => options.onSuccess?.())
    render(fixture())
    fireEvent.click(screen.getAllByRole("button", { name: /Delete template Template 0/ })[0])
    // Nothing may be deleted before the confirmation is answered.
    expect(deleteGenome).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }))
    await waitFor(() => expect(deleteGenome).toHaveBeenCalled())
    expect(deleteGenome.mock.calls[0][0]).toBe("g0")
  })

  it("keeps the genome in the library when the server refuses with 409", async () => {
    deleteGenome.mockImplementation((_id, options) =>
      options.onError?.({ status: 409, message: "Genome is in use", data: { error: { details: { job_ids: ["job-7"] } } } }),
    )
    const onDeleted = vi.fn()
    render(fixture({ onDeleted }))
    fireEvent.click(screen.getAllByRole("button", { name: /Delete template Template 0/ })[0])
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }))
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("job-7"))
    // A refused delete must not be reported as a removal.
    expect(onDeleted).not.toHaveBeenCalled()
    expect(screen.getByRole("button", { name: /^Template 0/ })).toBeTruthy()
  })

  it("does not offer the entry for the currently selected genome", () => {
    render(fixture({ selectedGenomeId: "g0" }))
    expect(screen.queryByRole("button", { name: /Delete template Template 0/ })).toBeNull()
    expect(screen.getByRole("button", { name: /Delete template Template 1/ })).toBeTruthy()
  })

  it("has no axe violations with the delete entry present", async () => {
    const { container } = render(fixture())
    expect(await findA11yViolations(container)).toEqual([])
  })
})
