// @vitest-environment jsdom
// Regression test for the 2026-09-26 Wave 2 review finding R5-4 / W2-14:
// the client-side CSV/TSV export must apply the same escaping semantics as the
// server (`primer3/web/services/export_service.py`): fields containing the
// separator, a double quote, CR or LF are wrapped in quotes with embedded
// quotes doubled, and text starting with a spreadsheet formula prefix
// (`= + - @ \t \r`) is neutralized with a leading apostrophe.
// These tests render the real component, click the real export menu and parse
// the real serialized Blob — no static assertions.
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import ResultsPanel from "./ResultsPanel"

const PAIR = {
  pair_id: 0,
  left_seq: "ACGTACGTACGTACGT",
  right_seq: "TGCATGCATGCATGCA",
  left_length: 16,
  right_length: 16,
  left_start: 0,
  right_start: 40,
  product_size: 56,
}

function makeResult(sequenceName) {
  return { sequence_name: sequenceName, sequence_id: "s1", pairs: [PAIR] }
}

/** Minimal RFC 4180 reader, so the assertions test the serialized text itself. */
function parseDelimited(text, sep) {
  const rows = []
  let row = []
  let field = ""
  let quoted = false
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i += 1 } else { quoted = false }
      } else {
        field += ch
      }
    } else if (ch === '"' && field === "") {
      quoted = true
    } else if (ch === sep) {
      row.push(field)
      field = ""
    } else if (ch === "\n") {
      row.push(field)
      field = ""
      rows.push(row)
      row = []
    } else {
      field += ch
    }
  }
  row.push(field)
  rows.push(row)
  return rows
}

function readBlob(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsText(blob)
  })
}

/** Render the panel, drive the export menu and return the downloaded text. */
async function exportAndRead(sequenceName, menuItemName) {
  let captured = null
  window.URL.createObjectURL = vi.fn((blob) => { captured = blob; return "blob:review" })
  window.URL.revokeObjectURL = vi.fn()
  render(
    <LanguageProvider initialLang="en">
      <ResultsPanel result={makeResult(sequenceName)} />
    </LanguageProvider>,
  )
  fireEvent.click(screen.getByRole("button", { name: /Download results/ }))
  fireEvent.click(screen.getByRole("menuitem", { name: menuItemName }))
  await waitFor(() => expect(captured).toBeTruthy())
  return readBlob(captured)
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("W2-14 client CSV/TSV escaping", () => {
  it("keeps a comma inside sequence_name in a single quoted column", async () => {
    const text = await exportAndRead("chr1, forward arm", /Export CSV/)
    const rows = parseDelimited(text, ",")
    expect(rows.length).toBe(2)
    expect(rows[0].length).toBe(rows[1].length)
    // name and template_name both carry the sequence name.
    expect(rows[1][1]).toBe("chr1, forward arm")
    expect(rows[1][16]).toBe("chr1, forward arm")
    // left_seq/right_seq stay in their documented columns 3 and 4.
    expect(rows[1][2]).toBe(PAIR.left_seq)
    expect(rows[1][3]).toBe(PAIR.right_seq)
    expect(text).toContain('"chr1, forward arm"')
  })

  it("doubles embedded quotes and wraps the field", async () => {
    const text = await exportAndRead('chr"1 arm', /Export CSV/)
    const rows = parseDelimited(text, ",")
    expect(rows.length).toBe(2)
    expect(rows[0].length).toBe(rows[1].length)
    expect(rows[1][1]).toBe('chr"1 arm')
    expect(text).toContain('"chr""1 arm"')
  })

  it("quotes a newline so the record stays one logical row", async () => {
    const text = await exportAndRead("chr1\narm2", /Export CSV/)
    const rows = parseDelimited(text, ",")
    expect(rows.length).toBe(2)
    expect(rows[0].length).toBe(rows[1].length)
    expect(rows[1][1]).toBe("chr1\narm2")
    expect(text).toContain('"chr1\narm2"')
  })

  it.each(["=", "+", "-", "@"])("neutralizes a leading %s formula prefix", async (prefix) => {
    const name = `${prefix}cmd|'/C calc'!A1`
    const text = await exportAndRead(name, /Export CSV/)
    const rows = parseDelimited(text, ",")
    expect(rows[0].length).toBe(rows[1].length)
    expect(rows[1][1]).toBe(`'${name}`)
    expect(rows[1][16]).toBe(`'${name}`)
    expect(text).toContain(`'${name}`)
    expect(text).not.toContain(`,${name}`)
  })

  it("uses the tab separator for TSV and leaves commas unquoted", async () => {
    const text = await exportAndRead("chr1, forward arm", /Export TSV/)
    expect(text).not.toContain('"chr1, forward arm"')
    const rows = parseDelimited(text, "\t")
    expect(rows.length).toBe(2)
    expect(rows[0].length).toBe(rows[1].length)
    expect(rows[1][1]).toBe("chr1, forward arm")
  })

  it("quotes a tab and neutralizes its formula prefix in TSV", async () => {
    const text = await exportAndRead("\tcmd|'/C calc'!A1", /Export TSV/)
    const rows = parseDelimited(text, "\t")
    expect(rows.length).toBe(2)
    expect(rows[0].length).toBe(rows[1].length)
    expect(rows[1][1]).toBe("'\tcmd|'/C calc'!A1")
    expect(text).toContain('"\'\tcmd')
  })
})
