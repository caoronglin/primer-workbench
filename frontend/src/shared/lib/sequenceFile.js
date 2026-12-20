// Shared sequence-file reading for every client-side text picker.
//
// `Header.jsx` originally owned this logic, but the same failure mode existed in
// the plain-sequence pickers on Primer Design and Sequence Prep: a compressed
// file (`FileReader.readAsText` / `file.text()`) was silently decoded as
// mojibake when picked through the OS "All files" option. The reader therefore
// lives here so all three pickers share one implementation and one extension
// list.
//
// A BGZF block header is a 10-byte gzip header plus a FEXTRA holding the "BC"
// subfield (SI1='B', SI2='C', SLEN=2, BSIZE). BGZF files concatenate such gzip
// members (data blocks + a mandatory 28-byte EOF block), which a single
// DecompressionStream("gzip") cannot read: it rejects every member after the
// first as trailing junk. So BGZF is detected from the block header and
// decompressed block by block instead.

/** Decompressed-size cap for a picked sequence file (64 MiB). */
export const MAX_SEQUENCE_FILE_BYTES = 64 * 1024 * 1024

export const COMPRESSED_SEQUENCE_EXTENSIONS = [".gz", ".bgz", ".bgzf"]

// Extensions offered by the plain-text/primer sequence pickers (Header quick
// design, Primer Design, Sequence Prep). `accept` and the client-side validation
// read this one array, so a file the picker offers can never be rejected by the
// local validator (and vice versa).
export const SEQUENCE_TEXT_EXTENSIONS = [
  ".fa", ".fasta", ".fna", ".fas", ".fastq", ".fq", ".txt", ".seq",
  ".gz", ".bgz", ".bgzf",
]
export const SEQUENCE_TEXT_ACCEPT = SEQUENCE_TEXT_EXTENSIONS.join(",")

const BGZF_HEADER_BYTES = 18
const BGZF_MAX_BLOCK_BYTES = 65536
// A tail shorter than this cannot be a block header, so it is treated as
// padding rather than corruption. Anything longer that does not parse is an error.
const MIN_TOLERATED_TAIL_BYTES = 12
const BGZF_FLAG_FEXTRA = 0x04
const BGZF_BC_SI1 = 0x42 // "B"
const BGZF_BC_SI2 = 0x43 // "C"

export function isCompressedSequenceFile(name) {
  const lower = String(name || "").toLowerCase()
  return COMPRESSED_SEQUENCE_EXTENSIONS.some((extension) => lower.endsWith(extension))
}

/** Error carrying the i18n key of the user-facing message. */
export class SequenceFileError extends Error {
  constructor(i18nKey) {
    super(i18nKey)
    this.name = "SequenceFileError"
    this.i18nKey = i18nKey
  }
}

/**
 * Parse a BGZF block header and return the total block size (BSIZE + 1), or
 * `null` when the bytes are not a valid BGZF header. Only the header is
 * inspected; no decompression happens here.
 *
 * The pass must cover the whole FEXTRA (12 + XLEN bytes). The "BC" subfield is
 * normally first, but gzip does not mandate an order for extra subfields and the
 * backend `bgzf.py::_find_bc_block_size` walks all of them, so this walks them
 * too and only rejects the header when no `BC` subfield is present.
 */
export function parseBgzfBlockSize(bytes) {
  if (!bytes || bytes.length < 12) return null
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b || bytes[2] !== 0x08) return null
  if ((bytes[3] & BGZF_FLAG_FEXTRA) === 0) return null // FEXTRA must be set
  const xlen = bytes[10] | (bytes[11] << 8)
  if (xlen < 6) return null
  const fextraEnd = 12 + xlen
  if (bytes.length < fextraEnd) return null
  let offset = 12
  while (offset + 4 <= fextraEnd) {
    const si1 = bytes[offset]
    const si2 = bytes[offset + 1]
    const subfieldLength = bytes[offset + 2] | (bytes[offset + 3] << 8)
    const dataStart = offset + 4
    if (dataStart + subfieldLength > fextraEnd) return null
    if (si1 === BGZF_BC_SI1 && si2 === BGZF_BC_SI2 && subfieldLength === 2) {
      const blockSize = (bytes[dataStart] | (bytes[dataStart + 1] << 8)) + 1
      if (blockSize < BGZF_HEADER_BYTES || blockSize > BGZF_MAX_BLOCK_BYTES) return null
      return blockSize
    }
    offset = dataStart + subfieldLength
  }
  return null
}

/** Decompression engines report concatenated gzip members as trailing data. */
const CONCATENATED_GZIP_PATTERNS = [
  /trailing junk/i,
  /junk found after end/i,
  /extra bytes past the end/i,
  /unexpected input after the end/i,
]

export function isConcatenatedGzipError(error) {
  if (!error) return false
  if (error.code === "ERR_TRAILING_JUNK_AFTER_STREAM_END") return true
  const message = String(error.message || "")
  return CONCATENATED_GZIP_PATTERNS.some((pattern) => pattern.test(message))
}

/** Byte queue over a ReadableStream reader with peek/read/ensure. */
function createByteQueue(reader) {
  const chunks = []
  let size = 0
  let ended = false

  async function ensure(count) {
    while (size < count && !ended) {
      const { done, value } = await reader.read()
      if (done) {
        ended = true
        break
      }
      if (value && value.byteLength) {
        chunks.push(value)
        size += value.byteLength
      }
    }
  }

  function peek(count) {
    const out = new Uint8Array(Math.min(count, size))
    let offset = 0
    for (const chunk of chunks) {
      if (offset >= out.length) break
      const take = Math.min(chunk.byteLength, out.length - offset)
      out.set(chunk.subarray(0, take), offset)
      offset += take
    }
    return out
  }

  function read(count) {
    const out = new Uint8Array(count)
    let offset = 0
    while (offset < count) {
      const head = chunks[0]
      const take = Math.min(head.byteLength, count - offset)
      out.set(head.subarray(0, take), offset)
      offset += take
      if (take === head.byteLength) chunks.shift()
      else chunks[0] = head.subarray(take)
      size -= take
    }
    return out
  }

  return { ensure, peek, read, getSize: () => size, reader }
}

/** Rebuild a stream that first replays a byte queue, then the rest of the file. */
function createQueuedStream(queue) {
  return new ReadableStream({
    start(controller) {
      if (queue.getSize() > 0) controller.enqueue(queue.read(queue.getSize()))
    },
    async pull(controller) {
      const { done, value } = await queue.reader.read()
      if (done) {
        controller.close()
        return
      }
      if (value && value.byteLength) controller.enqueue(value)
    },
    cancel(reason) {
      return queue.reader.cancel(reason)
    },
  })
}

/** Decoded-text accumulator that enforces the decompressed-size cap per chunk. */
function createTextSink() {
  const decoder = new TextDecoder()
  let text = ""
  let total = 0
  return {
    push(value) {
      total += value.byteLength
      if (total > MAX_SEQUENCE_FILE_BYTES) {
        throw new SequenceFileError("header.sequenceFileDecompressedTooLarge")
      }
      text += decoder.decode(value, { stream: true })
    },
    finish() {
      return text + decoder.decode()
    },
  }
}

async function inflateGzipStream(readable, sink) {
  const reader = readable.pipeThrough(new DecompressionStream("gzip")).getReader()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      sink.push(value)
    }
  } catch (error) {
    await reader.cancel().catch(() => {})
    throw error
  } finally {
    if (typeof reader.releaseLock === "function") reader.releaseLock()
  }
}

function runBlockStream(block) {
  return new ReadableStream({
    start(controller) {
      controller.enqueue(block)
      controller.close()
    },
  })
}

/**
 * Buffer enough of the queue to judge the next block header and return its
 * block size, or `null` when the buffered bytes are not a BGZF header.
 */
async function peekBgzfBlockSize(queue) {
  await queue.ensure(BGZF_HEADER_BYTES)
  if (queue.getSize() < BGZF_HEADER_BYTES) return null
  const prefix = queue.peek(BGZF_HEADER_BYTES)
  if (prefix[0] !== 0x1f || prefix[1] !== 0x8b || prefix[2] !== 0x08) return null
  if ((prefix[3] & BGZF_FLAG_FEXTRA) === 0) return null
  const xlen = prefix[10] | (prefix[11] << 8)
  if (xlen < 6) return null
  const headerBytes = 12 + xlen
  if (headerBytes > BGZF_HEADER_BYTES) {
    await queue.ensure(headerBytes)
    if (queue.getSize() < headerBytes) return null
  }
  return parseBgzfBlockSize(queue.peek(headerBytes))
}

async function readBgzfText(queue, sink) {
  for (;;) {
    await queue.ensure(BGZF_HEADER_BYTES)
    if (queue.getSize() < BGZF_HEADER_BYTES) {
      if (queue.getSize() >= MIN_TOLERATED_TAIL_BYTES) {
        throw new SequenceFileError("header.sequenceFileMalformedBgzf")
      }
      return
    }
    const blockSize = await peekBgzfBlockSize(queue)
    if (blockSize == null) throw new SequenceFileError("header.sequenceFileMalformedBgzf")
    await queue.ensure(blockSize)
    if (queue.getSize() < blockSize) throw new SequenceFileError("header.sequenceFileMalformedBgzf")
    const block = queue.read(blockSize)
    try {
      await inflateGzipStream(runBlockStream(block), sink)
    } catch (error) {
      if (error instanceof SequenceFileError) throw error
      throw new SequenceFileError("header.sequenceFileMalformedBgzf")
    }
  }
}

/**
 * Read a picked sequence file as text.
 *
 * - Non-compressed files keep the plain `file.text()` behaviour.
 * - `DecompressionStream` is required for any compressed file; when it is
 *   missing the caller gets an explicit error and the raw bytes are never
 *   decoded as text.
 * - BGZF (content-detected from the block header, not the extension) is read
 *   block by block, so a concatenated multi-member file works.
 * - Plain gzip is a single stream; concatenated multi-member gzip is reported
 *   with a dedicated message instead of a generic read failure.
 * - Every path accumulates the decompressed byte count while streaming and
 *   aborts once it exceeds `MAX_SEQUENCE_FILE_BYTES`.
 */
export async function readSequenceFileText(file) {
  if (!isCompressedSequenceFile(file?.name)) return file.text()
  if (typeof DecompressionStream === "undefined") {
    throw new SequenceFileError("header.sequenceFileDecompressionUnsupported")
  }
  const queue = createByteQueue(file.stream().getReader())
  await queue.ensure(BGZF_HEADER_BYTES)
  const sink = createTextSink()
  const isBgzf = (await peekBgzfBlockSize(queue)) != null
  if (isBgzf) {
    await readBgzfText(queue, sink)
  } else {
    try {
      await inflateGzipStream(createQueuedStream(queue), sink)
    } catch (error) {
      if (error instanceof SequenceFileError) throw error
      if (isConcatenatedGzipError(error)) {
        throw new SequenceFileError("header.sequenceFileMultiMemberGzip")
      }
      throw error
    }
  }
  return sink.finish()
}
