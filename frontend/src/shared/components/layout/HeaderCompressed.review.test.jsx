// @vitest-environment jsdom
// Regression tests for the compressed-sequence upload path in the app Header.
//
// History: the Header advertised .bgz/.bgzf in `accept` while still reading the
// picked file with `file.text()`, so a compressed upload silently produced
// mojibake in the quick-design sequence box. A single DecompressionStream("gzip")
// only fixed plain single-member gzip: real BGZF is a *concatenation* of gzip
// members (data blocks + a mandatory 28-byte EOF block) and the Compression
// Streams spec rejects every member after the first as trailing junk
// (https://github.com/whatwg/compression/issues/76). The fix therefore detects
// BGZF from the block header and decompresses it block by block.
//
// BGZF fixtures prefer the real `bgzip` binary; the resolved path is printed by
// the suite. If it is unavailable a local BGZF writer is used as a fallback.
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { execFileSync } from "node:child_process"
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { constants as zlibConstants, createInflateRaw, gunzipSync, gzipSync } from "node:zlib"
import {
  DecompressionStream as NodeDecompressionStream,
  ReadableStream as NodeReadableStream,
  WritableStream as NodeWritableStream,
} from "node:stream/web"
import { LanguageProvider, STRINGS } from "@/shared/lib/i18n"
import Header, {
  MAX_HEADER_SEQUENCE_FILE_BYTES,
  isCompressedSequenceFile,
  parseBgzfBlockSize,
} from "./Header"

// --- jsdom shims -----------------------------------------------------------
// jsdom 25's Blob/File only expose constructor/slice/size/type: no stream(),
// text() or arrayBuffer(). Real browsers have all three, so back them with
// FileReader here. The text() shim decodes raw bytes the way a browser would,
// which is exactly what made the pre-fix behaviour visible as mojibake.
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

const originalDecompressionStream = globalThis.DecompressionStream

// Chromium's exact trailing-junk message. The Compression Standard defines a
// gzip stream as exactly ONE member and requires the readable side to reject
// when input remains, so Blink raises
//   TypeError: Junk found after end of compressed data.
// Node's zlib-backed DecompressionStream follows the long-standing .gz
// convention instead and inflates every member, so it reports nothing at all.
// Neither string is standardised, which is precisely why
// `isConcatenatedGzipError` matches several spellings.
const CHROME_TRAILING_JUNK = "Junk found after end of compressed data."
// Node's own code for the same condition (ERR_TRAILING_JUNK_AFTER_STREAM_END).
const NODE_TRAILING_JUNK_CODE = "ERR_TRAILING_JUNK_AFTER_STREAM_END"

const WritableStreamImpl = globalThis.WritableStream || NodeWritableStream
if (typeof globalThis.WritableStream === "undefined") {
  globalThis.WritableStream = NodeWritableStream
}

// --- fixtures --------------------------------------------------------------
const FASTA_TEXT = ">chr1 test record\nACGTACGTACGTACGTACGTACGTACGTACGT\n"
const BGZF_EOF = new Uint8Array([
  0x1f, 0x8b, 0x08, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0xff, 0x06, 0x00, 0x42, 0x43, 0x02, 0x00, 0x1b, 0x00, 0x03,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])

// The repo is expected to ship bin/bgzip but currently does not; the real
// binary on this host is the one on PATH (miniforge env).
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

/** Test-local BGZF encoder (fallback when the real `bgzip` binary is absent). */
function localBgzfBlock(payload) {
  const gz = new Uint8Array(gzipSync(Buffer.from(payload)))
  // FEXTRA adds XLEN (2 bytes) and the BC subfield (6 bytes) to plain gzip.
  const total = gz.length + 8
  const header = new Uint8Array(18)
  header.set(gz.subarray(0, 10), 0)
  header[3] = 0x04 // FEXTRA
  header[10] = 6
  header[11] = 0
  header[12] = 0x42 // "B"
  header[13] = 0x43 // "C"
  header[14] = 2
  header[15] = 0
  header[16] = (total - 1) & 0xff
  header[17] = ((total - 1) >> 8) & 0xff
  return concatBytes(header, gz.subarray(10))
}

function localBgzf(bytes, { eof = true } = {}) {
  const blocks = []
  const chunkSize = 0xff00
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    blocks.push(localBgzfBlock(bytes.subarray(offset, offset + chunkSize)))
  }
  if (eof) blocks.push(BGZF_EOF)
  return concatBytes(...blocks)
}

/**
 * Build a legal BGZF member whose "BC" subfield is NOT the first FEXTRA
 * subfield (a preceding "XY" subfield is injected before it). gzip does not
 * mandate an order for extra subfields, and the backend scanner walks all of
 * them, so a genuine BGZF file like this must be read as BGZF rather than
 * downgraded to the multi-member gzip error path.
 */
function bgzfBlockWithLeadingExtraSubfield(payload) {
  const gz = new Uint8Array(gzipSync(Buffer.from(payload)))
  const extra = new Uint8Array([0x58, 0x59, 0x02, 0x00, 0x2a, 0x2a]) // "XY", SLEN=2
  const xlen = 6 + extra.length
  const header = new Uint8Array(12 + xlen)
  header.set(gz.subarray(0, 10), 0)
  header[3] = 0x04 // FEXTRA
  header[10] = xlen & 0xff
  header[11] = (xlen >> 8) & 0xff
  header.set(extra, 12)
  const bc = 12 + extra.length
  header[bc] = 0x42 // "B"
  header[bc + 1] = 0x43 // "C"
  header[bc + 2] = 2
  header[bc + 3] = 0
  const body = gz.subarray(10)
  const total = header.length + body.length
  header[bc + 4] = (total - 1) & 0xff
  header[bc + 5] = ((total - 1) >> 8) & 0xff
  return concatBytes(header, body)
}

let workDir

beforeAll(() => {
  workDir = mkdtempSync(join(tmpdir(), "header-d-bgzf-"))
  console.log(`[Header-D] BGZF fixture source: ${BGZIP || "local BGZF writer (bgzip not found)"}`)
})

afterAll(() => {
  if (workDir) rmSync(workDir, { recursive: true, force: true })
})

/** Compress bytes to a real BGZF stream (prefers the `bgzip` binary). */
function bgzfCompress(bytes, { eof = true } = {}) {
  if (!BGZIP) return localBgzf(bytes, { eof })
  const input = join(workDir, "input.fa")
  writeFileSync(input, bytes)
  const packed = new Uint8Array(execFileSync(BGZIP, ["-c", input], { maxBuffer: 1 << 30 }))
  return eof ? packed : packed.slice(0, packed.length - BGZF_EOF.length)
}

function countBgzfBlocks(bytes) {
  let count = 0
  for (let index = 0; index + 4 <= bytes.length; index += 1) {
    if (bytes[index] === 0x1f && bytes[index + 1] === 0x8b && bytes[index + 2] === 0x08 && bytes[index + 3] === 0x04) {
      count += 1
    }
  }
  return count
}

function gzipBytes(bytes) {
  return new Uint8Array(gzipSync(Buffer.from(bytes)))
}

function gzipText(text) {
  return gzipBytes(new TextEncoder().encode(text))
}

function gzipFile(name, bytes) {
  return new File([gzipBytes(bytes)], name, { type: "application/gzip" })
}

function textFile(name, text) {
  const file = new File([text], name, { type: "text/plain" })
  Object.defineProperty(file, "text", { value: vi.fn().mockResolvedValue(text) })
  return file
}

/** Byte offset just past a gzip member header, or `null` when `bytes` is not gzip. */
function gzipHeaderLength(bytes) {
  if (bytes.length < 18) return null
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b || bytes[2] !== 0x08) return null
  let offset = 10
  if (bytes[3] & 0x04) offset += 2 + (bytes[offset] | (bytes[offset + 1] << 8)) // FEXTRA
  if (bytes[3] & 0x08) {
    while (bytes[offset] !== 0) offset += 1 // FNAME
    offset += 1
  }
  if (bytes[3] & 0x10) {
    while (bytes[offset] !== 0) offset += 1 // FCOMMENT
    offset += 1
  }
  if (bytes[3] & 0x02) offset += 2 // FHCRC
  return offset <= bytes.length ? offset : null
}

/**
 * Exact length of the first gzip member in `bytes`, or `null` when the input is
 * not decodable gzip.
 *
 * A raw inflate fed with Z_SYNC_FLUSH stops consuming input once the *first*
 * deflate stream ends, so `bytesWritten` counts exactly that stream's length;
 * adding the header and the 8-byte CRC/ISIZE trailer yields the member boundary.
 *
 * Note that asking zlib "does this prefix gunzip?" is NOT a usable substitute:
 * that predicate is non-monotonic (a prefix that truncates the *second* member
 * is rejected even though a longer one is accepted), so it cannot be searched.
 */
function firstGzipMemberLength(bytes) {
  const headerLength = gzipHeaderLength(bytes)
  if (headerLength === null) return Promise.resolve(null)
  return new Promise((resolve) => {
    let settled = false
    const finish = (value) => {
      if (settled) return
      settled = true
      resolve(value)
    }
    const stream = createInflateRaw({ finishFlush: zlibConstants.Z_SYNC_FLUSH })
    stream.on("data", () => {})
    stream.on("error", () => finish(null))
    stream.on("end", () => {
      const memberLength = headerLength + stream.bytesWritten + 8
      finish(memberLength > 0 && memberLength <= bytes.length ? memberLength : null)
    })
    // One byte at a time: the raw inflate must not be handed the next member's
    // header, or it would decode straight past the boundary.
    let index = headerLength
    const step = () => {
      if (settled) return
      if (index >= bytes.length) {
        stream.end()
        return
      }
      stream.write(Buffer.from(bytes.subarray(index, index + 1)))
      index += 1
      setImmediate(step)
    }
    step()
  })
}

/**
 * Install a `DecompressionStream` with a real browser's trailing-bytes rule.
 *
 * The Compression Standard defines a gzip stream as exactly ONE member and
 * requires the readable side to be errored once the decompressor reaches input
 * bytes it did not consume. Blink, Gecko and WebKit each therefore *reject* a
 * concatenated .gz — each with a different, non-standardised message. Node's
 * zlib-backed implementation follows the long-standing .gz convention and
 * silently inflates member after member instead.
 *
 * Asserting through the host implementation would make this suite report on the
 * runtime rather than on the product: it passes on Node only because Node never
 * raises the error, and would fail in a browser. So this stub decodes with the
 * *real* decoder and applies the *spec's* rule on top: it emits the first
 * member's bytes — so the product's peek/sink/size-cap path still runs for real
 * — and then errors the stream. Only the one runtime-dependent behaviour is
 * replaced; everything the product does in response stays under test.
 *
 * @param {() => Error} makeError produces the error raised when trailing bytes remain
 */
function installBrowserLikeGzipStream(makeError) {
  class BrowserLikeGzipStream {
    constructor(format) {
      if (format !== "gzip") throw new TypeError(`unsupported format: ${format}`)

      const collected = []
      let onClose = null

      this.writable = new WritableStreamImpl({
        write(chunk) {
          collected.push(chunk)
        },
        close() {
          onClose?.()
        },
      })

      this.readable = new ReadableStreamImpl({
        start(controller) {
          onClose = async () => {
            try {
              const input = concatBytes(...collected)
              const firstLength = await firstGzipMemberLength(input)
              if (firstLength === null) {
                // Not gzip at all: a browser reports invalid data, and the
                // product must keep mapping that to its generic read failure.
                controller.error(new TypeError("The compressed data was not valid."))
                return
              }
              controller.enqueue(new Uint8Array(gunzipSync(Buffer.from(input.subarray(0, firstLength)))))
              if (firstLength < input.length) controller.error(makeError())
              else controller.close()
            } catch (error) {
              controller.error(error)
            }
          }
        },
      })
    }
  }

  globalThis.DecompressionStream = BrowserLikeGzipStream
}

function renderHeader(props = {}) {
  return render(
    <LanguageProvider initialLang="en">
      <Header {...props} />
    </LanguageProvider>,
  )
}

function selectFile(file) {
  const input = document.querySelector('input[type="file"]')
  fireEvent.change(input, { target: { files: [file] } })
  return input
}

afterEach(() => {
  cleanup()
  globalThis.DecompressionStream = originalDecompressionStream
})

describe("Header compressed sequence upload", () => {
  it("advertises .gz alongside .bgz/.bgzf so accept matches the capability", () => {
    const { container } = renderHeader()
    const accept = container.querySelector('input[type="file"]').getAttribute("accept")
    for (const extension of [".gz", ".bgz", ".bgzf"]) {
      expect(accept).toContain(extension)
    }
  })

  it.each(["reference.fa.gz", "reference.fa.bgz", "reference.fa.bgzf", "REFERENCE.FA.GZ"])(
    "decompresses single-member gzip named %s into the quick-design sequence text",
    async (name) => {
      const onSequenceUpload = vi.fn()
      renderHeader({ onSequenceUpload })

      selectFile(new File([gzipText(FASTA_TEXT)], name, { type: "application/gzip" }))

      await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, name))
      expect(screen.queryByRole("alert")).toBeNull()
    },
  )

  it("loads a real bgzip .bgz file byte-for-byte", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })
    const packed = bgzfCompress(new TextEncoder().encode(FASTA_TEXT))
    expect(countBgzfBlocks(packed)).toBeGreaterThanOrEqual(2) // data block + EOF block

    selectFile(new File([packed], "real.fa.bgz", { type: "application/gzip" }))

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, "real.fa.bgz"))
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("reassembles a multi-block BGZF file across block boundaries", async () => {
    const text = `>chr1 multi-block\n${"ACGT".repeat(75000)}\n`
    const packed = bgzfCompress(new TextEncoder().encode(text))
    expect(countBgzfBlocks(packed)).toBeGreaterThan(2)

    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    selectFile(new File([packed], "multi.fa.bgz", { type: "application/gzip" }))

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(text, "multi.fa.bgz"))
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("reads a BGZF file whose 28-byte EOF member is missing", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })
    const packed = bgzfCompress(new TextEncoder().encode(FASTA_TEXT), { eof: false })

    selectFile(new File([packed], "no-eof.fa.bgz", { type: "application/gzip" }))

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, "no-eof.fa.bgz"))
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("tolerates a short (<12 byte) fragment after the last BGZF block", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })
    const packed = concatBytes(bgzfCompress(new TextEncoder().encode(FASTA_TEXT)), new Uint8Array([0, 1, 2, 3, 4]))

    selectFile(new File([packed], "padded.fa.bgz", { type: "application/gzip" }))

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, "padded.fa.bgz"))
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("reports a corrupt/truncated BGZF block instead of silently truncating", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })
    const packed = bgzfCompress(new TextEncoder().encode(FASTA_TEXT)).slice()
    // Inflate BSIZE so the header claims 65536 bytes the file does not contain.
    packed[16] = 0xff
    packed[17] = 0xff

    selectFile(new File([packed], "corrupt.fa.bgz", { type: "application/gzip" }))

    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileMalformedBgzf"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  })

  it("reports multi-member plain gzip with a dedicated message, not a generic read failure", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })
    const multiMember = concatBytes(gzipText(FASTA_TEXT), gzipText(">chr2\nTTTTAAAA\n"))

    // Drive the browser's trailing-junk behaviour explicitly. Node's real
    // DecompressionStream would concatenate both members and never error, so
    // without this seam the assertions below would only hold on Node.
    installBrowserLikeGzipStream(() => new TypeError(CHROME_TRAILING_JUNK))

    selectFile(new File([multiMember], "concatenated.fa.gz", { type: "application/gzip" }))

    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileMultiMemberGzip"].en)
    expect(alert.textContent).not.toBe(STRINGS["header.sequenceFileReadFailed"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  })

  it.each([
    ["Chrome", () => new TypeError(CHROME_TRAILING_JUNK)],
    ["Firefox", () => new TypeError("unexpected input after the end of stream")],
    ["Safari", () => new TypeError("Extra bytes past the end")],
    ["Node", () => Object.assign(new Error("junk found after end"), { code: NODE_TRAILING_JUNK_CODE })],
  ])("maps the %s trailing-junk error to the dedicated multi-member message", async (_engine, makeError) => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    installBrowserLikeGzipStream(makeError)

    selectFile(new File([concatBytes(gzipText(FASTA_TEXT), gzipText(">chr2\nTTTTAAAA\n"))], "engine.fa.gz", {
      type: "application/gzip",
    }))

    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileMultiMemberGzip"].en)
    expect(alert.textContent).not.toBe(STRINGS["header.sequenceFileReadFailed"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  })

  it("reads single-member gzip through the browser-like stream and uploads the text", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    // Guards the seam itself: with nothing trailing, it must behave like a
    // normal decompressor rather than erroring on every compressed file.
    installBrowserLikeGzipStream(() => new TypeError(CHROME_TRAILING_JUNK))

    selectFile(new File([gzipText(FASTA_TEXT)], "single.fa.gz", { type: "application/gzip" }))

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, "single.fa.gz"))
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("still reports a generic read failure through the browser-like stream", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    installBrowserLikeGzipStream(() => new TypeError(CHROME_TRAILING_JUNK))

    selectFile(new File([new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8])], "corrupt.fa.gz", { type: "application/gzip" }))

    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileReadFailed"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  })

  it("aborts when a BGZF payload decompresses beyond the cap", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })
    const packed = bgzfCompress(new Uint8Array(MAX_HEADER_SEQUENCE_FILE_BYTES + 1).fill(65))

    selectFile(new File([packed], "bomb.fa.bgz", { type: "application/gzip" }))

    const alert = await screen.findByRole("alert", {}, { timeout: 20000 })
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileDecompressedTooLarge"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  }, 40000)

  it("aborts when a plain gzip payload decompresses beyond the cap", async () => {
    const bomb = gzipFile("bomb.fa.gz", new Uint8Array(MAX_HEADER_SEQUENCE_FILE_BYTES + 1).fill(65))
    // The compressed payload is tiny; only the decompressed size can trip.
    expect(bomb.size).toBeLessThan(MAX_HEADER_SEQUENCE_FILE_BYTES)
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    selectFile(bomb)

    const alert = await screen.findByRole("alert", {}, { timeout: 15000 })
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileDecompressedTooLarge"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  }, 30000)

  it("keeps raw gzip bytes away from the sequence box when DecompressionStream is missing", async () => {
    globalThis.DecompressionStream = undefined
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    selectFile(new File([gzipText(FASTA_TEXT)], "reference.fa.gz", { type: "application/gzip" }))

    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileDecompressionUnsupported"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  })

  it("still reads an uncompressed file with file.text()", async () => {
    const onSequenceUpload = vi.fn()
    const file = textFile("plain.fa", FASTA_TEXT)
    renderHeader({ onSequenceUpload })

    selectFile(file)

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, "plain.fa"))
    expect(file.text).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("reports a generic read failure for corrupt non-gzip bytes", async () => {
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    selectFile(new File([new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8])], "corrupt.fa.gz", { type: "application/gzip" }))

    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(STRINGS["header.sequenceFileReadFailed"].en)
    expect(onSequenceUpload).not.toHaveBeenCalled()
  })
})

describe("BGZF whose BC subfield is not first in FEXTRA", () => {
  it("parses the block once the whole FEXTRA is scanned, and still rejects a truncated prefix", () => {
    const block = bgzfBlockWithLeadingExtraSubfield(new TextEncoder().encode(FASTA_TEXT))
    // A prefix shorter than the full FEXTRA cannot be judged.
    expect(parseBgzfBlockSize(block.subarray(0, 18))).toBeNull()
    // The full header must be recognised as BGZF (the backend scans every subfield).
    expect(parseBgzfBlockSize(block.subarray(0, 24))).toBeGreaterThanOrEqual(24)
  })

  it("reads the file instead of reporting multi-member gzip", async () => {
    const packed = concatBytes(
      bgzfBlockWithLeadingExtraSubfield(new TextEncoder().encode(FASTA_TEXT)),
      BGZF_EOF,
    )
    const onSequenceUpload = vi.fn()
    renderHeader({ onSequenceUpload })

    selectFile(new File([packed], "extra-first.fa.bgz", { type: "application/gzip" }))

    await waitFor(() => expect(onSequenceUpload).toHaveBeenCalledWith(FASTA_TEXT, "extra-first.fa.bgz"))
    expect(screen.queryByRole("alert")).toBeNull()
  })
})

describe("Header compression helpers", () => {
  it("locates the exact first gzip member so the browser-like stream is not vacuous", async () => {
    const first = gzipText(FASTA_TEXT)
    const second = gzipText(">chr2\nTTTTAAAA\n")

    // The seam's whole value rests on this boundary: if it returned the whole
    // input, trailing bytes would never be detected and the multi-member
    // assertions below would pass for the wrong reason.
    await expect(firstGzipMemberLength(concatBytes(first, second))).resolves.toBe(first.length)
    await expect(firstGzipMemberLength(first)).resolves.toBe(first.length)
    await expect(firstGzipMemberLength(concatBytes(first, second, first))).resolves.toBe(first.length)

    // Non-gzip input must be rejected, which is what routes corrupt bytes to
    // the product's generic read-failure message.
    await expect(firstGzipMemberLength(new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]))).resolves.toBeNull()
    await expect(firstGzipMemberLength(new Uint8Array([0x1f, 0x8b, 0x08]))).resolves.toBeNull()
  })

  it("parseBgzfBlockSize reads BSIZE from a BGZF header and rejects plain gzip", () => {
    const packed = bgzfCompress(new TextEncoder().encode(FASTA_TEXT))
    expect(parseBgzfBlockSize(packed.subarray(0, 18))).toBeGreaterThanOrEqual(18)

    const plainGzip = new Uint8Array(gzipSync(Buffer.from("AAAA")))
    expect(parseBgzfBlockSize(plainGzip.subarray(0, 18))).toBeNull()
    expect(parseBgzfBlockSize(new Uint8Array(5))).toBeNull()
  })

  it("isCompressedSequenceFile matches compressed suffixes case-insensitively", () => {
    for (const name of ["a.fa.gz", "a.fa.bgz", "a.fa.bgzf", "A.FA.GZ", "a.FASTA.BGZ"]) {
      expect(isCompressedSequenceFile(name)).toBe(true)
    }
    for (const name of ["a.fa", "a.fasta", "a.fastq", "a.gz.fa", "a.fa.bgz.txt", "", undefined]) {
      expect(isCompressedSequenceFile(name)).toBe(false)
    }
  })
})
