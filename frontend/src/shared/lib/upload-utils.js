// Keep aligned with the backend PRIMER_MAX_UPLOAD_SIZE default (8 GiB).
export const MAX_GENOME_UPLOAD_SIZE = 8 * 1024 * 1024 * 1024

export function formatBytes(bytes) {
  const value = Number(bytes)
  if (!Number.isFinite(value) || value < 0) return "—"
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`
  return `${(value / 1024 / 1024 / 1024).toFixed(2)} GB`
}

export function hasAllowedExtension(file, extensions) {
  const name = String(file?.name || "").toLowerCase()
  return extensions.some((extension) => name.endsWith(String(extension).toLowerCase()))
}

export function validateUploadFile(file, { extensions = [], maxBytes } = {}) {
  if (!file) return "missing"
  if (Number(file.size) <= 0) return "empty"
  if (maxBytes != null && Number(file.size) > maxBytes) return "too_large"
  if (extensions.length > 0 && !hasAllowedExtension(file, extensions)) return "unsupported_type"
  return null
}
