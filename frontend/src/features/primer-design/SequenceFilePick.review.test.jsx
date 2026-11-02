// @vitest-environment jsdom
// G4/G5 review tests for the two client-side plain-sequence pickers.
//
// History: Primer Design read the picked file with `FileReader.readAsText` and
// no magic-byte sniffing, so a compressed file chosen through the OS "All
// files" option was silently decoded as mojibake (the same failure mode the
// Header had before its fix). Sequence Prep is the sibling picker with the same
// advertised extension list. This suite pins the fixed contract:
//   * a real gzip (`.fa.gz`) and a real BGZF (`.fa.bgz`) file are read as text,
//     never as mojibake;
//   * `accept` and the client-side validation derive from one extension array.
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { execFileSync } from "node:child_process"
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { gzipSync } from "node:zlib"
import {
  DecompressionStream as NodeDecompressionStream,
  ReadableStream as NodeReadableStream,
} from "node:stream/web"
import { LanguageProvider, STRINGS } from "@/shared/lib/i18n"

// --- jsdom shims -----------------------------------------------------------
// jsdom 25's Blob/File expose no stream()/text(); back them with FileReader so
// the production streaming reader behaves as it does in a real browser.
const ReadableStreamImpl = globalThis.ReadableStream || NodeReadableStream
if (typeof globalThis.ReadableStream === "undefined") {
  globalThis.ReadableStream = NodeReadableStream
}
if (typeof globalThis.DecompressionStream === "undefined") {
  globalThis.DecompressionStream = NodeDecompressionStream
}

if (typeof Blob.prototype.stream !== "function") {
  Blob.prototype.stream = function stream() {
    const blob = this
    return new ReadableStreamImpl({
      start(controller) {
        const reader = new FileReader()
        reader.onload = () => {
          controller.enqueue(new Uint8Array(reader.result))
          controller.close()
        }
        reader.onerror = () => controller.error(reader.error)
        reader.readAsArrayBuffer(blob)
      },
    })
  }
}

if (typeof Blob.prototype.text !== "function") {
  Blob.prototype.text = function text() {
    const blob = this
    return new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(new TextDecoder().decode(reader.result))
      reader.onerror = () => reject(reader.error)
      reader.readAsArrayBuffer(blob)
    })
  }
}

// The Sequence Prep upload posts the (already decompressed) payload through this
// client; the mock records the exact File it received.
const client = vi.hoisted(() => ({ postForm: vi.fn(), post: vi.fn(), lastFile: null }))

vi.mock("@/shared/api/client", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, apiClient: { ...actual.apiClient, postForm: client.postForm, post: client.post } }
})

// `genome`/`genomes` are swapped only to satisfy the referenced-genome card.
const hk = vi.hoisted(() => ({ genome: null, genomes: [] }))

vi.mock("@/shared/api/hooks", async (importOriginal) => {
  const actual = await importOriginal()
  const query = (data) => ({ data, isLoading: false, isFetching: false, isPending: false, isError: false, error: null, refetch: vi.fn() })
  const mutation = () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false, isError: false, error: null })
  return {
    ...actual,
    useUploadGenome: mutation,
    useGenome: () => query(hk.genome),
    useGenomes: () => query(hk.genomes),
    useReferenceResources: () => query([]),
    useInstallReferenceResource: mutation,
    useLocalDataCatalog: mutation,
    useUploadGenomeSupportingFiles: mutation,
    useRenameGenome: mutation,
    useJob: () => query(null),
    useDesignPrimers: mutation,
    useLocalPairSpecificity: mutation,
    useGenomeRegion: mutation,
    useGenomeRegionWindow: () => query(null),
    useGenomeFeatures: () => query({ items: [], has_more: false }),
    useGenomeFeatureTypes: () => query({ types: [], total: 0, available: true }),
    useDeleteGenome: mutation,
    useSaveTemplate: mutation,
  }
})

vi.mock("@/features/jobs/useJobHistory", async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useCancelJob: () => ({ mutate: vi.fn(), isPending: false }) }
})

const { default: PrimerDesignPage } = await import("@/features/primer-design/PrimerDesignPage")
const { default: SequencePrepPage } = await import("@/features/primer-design/SequencePrepPage")

// --- fixtures --------------------------------------------------------------
const FASTA_TEXT = ">chr1 test record\nACGTACGTACGTACGTACGTACGTACGTACGT\n"
const FASTA_SEQUENCE = "ACGTACGTACGTACGTACGTACGTACGTACGT"

const BGZF_EOF = new Uint8Array([
  0x1f, 0x8b, 0x08, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0xff, 0x06, 0x00, 0x42, 0x43, 0x02, 0x00, 0x1b, 0x00, 0x03,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])

const BGZIP_CANDIDATES = [
  "/mnt/data02/T25ronglin/code/primer/bin/bgzip",
  "/mnt/data02/T25ronglin/.miniforge3/envs/opencode/bin/bgzip",
]

function resolveBgzip() {
  for (const candidate of BGZIP_CANDIDATES) {
    if (existsSync(candidate)) return candidate
  }
  try {
    const found = execFileSync("which", ["bgzip"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim()
    if (found && existsSync(found)) return found
  } catch {
    /* bgzip is not on PATH */
  }
  return null
}

const BGZIP = resolveBgzip()

let workDir
beforeAll(() => {
  workDir = mkdtempSync(join(tmpdir(), "f2-bgzf-"))
  console.log(`[F2] BGZF fixture source: ${BGZIP || "local BGZF writer (bgzip not found)"}`)
})
afterAll(() => {
  if (workDir) rmSync(workDir, { recursive: true, force: true })
})

function concatBytes(...arrays) {
  const total = arrays.reduce((sum, array) => sum + array.length, 0)
  const out = new Uint8Array(total)
  let offset = 0
  for (const array of arrays) {
    out.set(array, offset)
    offset += array.length
  }
  return out
}

/** Correct test-local BGZF block (fallback when the real `bgzip` is absent). */
function localBgzfBlock(payload) {
  const gz = new Uint8Array(gzipSync(Buffer.from(payload)))
  const header = new Uint8Array(18)
  header.set(gz.subarray(0, 10), 0)
  header[3] = 0x04 // FEXTRA
  header[10] = 6
  header[11] = 0
  header[12] = 0x42 // "B"
  header[13] = 0x43 // "C"
  header[14] = 2
  header[15] = 0
  const body = gz.subarray(10)
  const total = header.length + body.length
  header[16] = (total - 1) & 0xff
  header[17] = ((total - 1) >> 8) & 0xff
  return concatBytes(header, body)
}

function bgzfCompress(bytes) {
  if (!BGZIP) return concatBytes(localBgzfBlock(bytes), BGZF_EOF)
  const input = join(workDir, "input.fa")
  writeFileSync(input, bytes)
  return new Uint8Array(execFileSync(BGZIP, ["-c", input], { maxBuffer: 1 << 30 }))
}

function gzipFile(name, text) {
  return new File([new Uint8Array(gzipSync(Buffer.from(text)))], name, { type: "application/gzip" })
}

function bgzfFile(name, text) {
  return new File([bgzfCompress(new TextEncoder().encode(text))], name, { type: "application/gzip" })
}

function renderWithProviders(ui) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={queryClient}>
      <LanguageProvider initialLang="en">{ui}</LanguageProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  client.lastFile = null
  window.localStorage.clear()
})

describe("G4: compressed files never become mojibake in a plain sequence picker", () => {
  it.each([
    ["gzip", gzipFile],
    ["BGZF", bgzfFile],
  ])("Primer Design reads a real %s .fa file into the sequence box", async (_kind, makeFile) => {
    const { container } = renderWithProviders(<PrimerDesignPage />)
    const input = container.querySelector('input[type="file"][aria-label="Upload"]')
    expect(input).toBeTruthy()

    fireEvent.change(input, { target: { files: [makeFile("template.fa.gz", FASTA_TEXT)] } })

    await waitFor(() => expect(container.querySelector("#design-sequence").value).toBe(FASTA_SEQUENCE))
    expect(container.querySelector("#design-sequence").value).not.toContain("\uFFFD")
  })

  it.each([
    ["gzip", gzipFile],
    ["BGZF", bgzfFile],
  ])("Sequence Prep decompresses a real %s file before uploading it", async (_kind, makeFile) => {
    client.postForm.mockImplementation(async (_url, formData) => {
      client.lastFile = formData.get("file")
      return { records: [{ id: "chr1", sequence: FASTA_SEQUENCE }], count: 1 }
    })
    const { container } = renderWithProviders(<SequencePrepPage />)
    const input = container.querySelector('input[type="file"]')

    fireEvent.change(input, { target: { files: [makeFile("template.fa.gz", FASTA_TEXT)] } })

    await waitFor(() => expect(container.querySelector("textarea").value).toBe(FASTA_SEQUENCE))
    const uploaded = client.lastFile
    expect(uploaded).toBeTruthy()
    expect(await uploaded.text()).toBe(FASTA_TEXT)
  })
})

describe("G5: accept and validation share one extension list", () => {
  it("Sequence Prep derives accept from the shared text-sequence extensions", async () => {
    const { SEQUENCE_TEXT_EXTENSIONS, SEQUENCE_TEXT_ACCEPT } = await import("@/shared/lib/sequenceFile")
    const { container } = renderWithProviders(<SequencePrepPage />)
    const accept = container.querySelector('input[type="file"]').getAttribute("accept")

    expect(accept).toBe(SEQUENCE_TEXT_ACCEPT)
    for (const extension of SEQUENCE_TEXT_EXTENSIONS) {
      expect(accept).toContain(extension)
    }
    // The validation list used to allow .fna/.fas while accept omitted them.
    expect(accept).toContain(".fna")
    expect(accept).toContain(".fas")
  })

  it("Primer Design plain picker derives accept from the same list", async () => {
    const { SEQUENCE_TEXT_ACCEPT } = await import("@/shared/lib/sequenceFile")
    const { container } = renderWithProviders(<PrimerDesignPage />)
    const input = container.querySelector('input[type="file"][aria-label="Upload"]')
    expect(input.getAttribute("accept")).toBe(SEQUENCE_TEXT_ACCEPT)
  })

  it("Genome Workspace copy names every plain FASTA extension it accepts", async () => {
    const { GENOME_FASTA_EXTENSIONS } = await import("@/features/genome/GenomeWorkspace")
    const plain = GENOME_FASTA_EXTENSIONS.filter(
      (extension) => !extension.endsWith(".gz") && !extension.endsWith(".bgz") && !extension.endsWith(".bgzf"),
    )
    expect(plain.length).toBeGreaterThan(0)
    for (const extension of plain) {
      expect(STRINGS["genome.uploadFormats"].zh, `zh missing ${extension}`).toContain(extension)
      expect(STRINGS["genome.uploadFormats"].en, `en missing ${extension}`).toContain(extension)
    }
  })
})
