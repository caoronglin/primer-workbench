import { describe, expect, it } from "vitest"

import { formatBytes, hasAllowedExtension, validateUploadFile } from "./upload-utils"

function file(name, size) {
  return { name, size }
}

describe("upload utilities", () => {
  it("formats upload sizes for progress labels", () => {
    expect(formatBytes(0)).toBe("0 B")
    expect(formatBytes(1024 * 1024)).toBe("1.0 MB")
    expect(formatBytes(4 * 1024 * 1024 * 1024)).toBe("4.00 GB")
  })

  it("matches extensions case-insensitively", () => {
    expect(hasAllowedExtension(file("sample.FASTA", 10), [".fasta"])).toBe(true)
    expect(hasAllowedExtension(file("sample.txt", 10), [".fasta"])).toBe(false)
  })

  it("rejects empty, oversized, and unsupported files before upload", () => {
    expect(validateUploadFile(file("empty.fa", 0), { extensions: [".fa"] })).toBe("empty")
    expect(validateUploadFile(file("large.fa", 101), { extensions: [".fa"], maxBytes: 100 })).toBe("too_large")
    expect(validateUploadFile(file("notes.pdf", 10), { extensions: [".fa"] })).toBe("unsupported_type")
    expect(validateUploadFile(file("ok.fa", 10), { extensions: [".fa"], maxBytes: 100 })).toBeNull()
  })
})
