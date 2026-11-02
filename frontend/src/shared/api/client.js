/**
 * Unified API client with request tracking, error handling, and upload progress.
 */

// API base URL resolution order:
//   1. window.__PRIMER_API_BASE__ (injected by the launcher at runtime to the sidecar port)
//   2. VITE_API_URL env var (dev proxy or custom endpoint)
//   3. "" (same-origin, used for both dev proxy and PyInstaller-served static)
function resolveBaseUrl() {
  // Resolve at request time: the launcher injects the sidecar port during
  // startup, after this module may already have been evaluated.
  if (typeof window !== "undefined" && window.__PRIMER_API_BASE__) {
    return window.__PRIMER_API_BASE__.replace(/\/$/, "")
  }
  return (import.meta.env.VITE_API_URL || "").replace(/\/$/, "")
}

let requestCounter = 0

function generateRequestId() {
  requestCounter += 1
  return `web-${Date.now()}-${requestCounter}`
}

class ApiError extends Error {
  constructor(message, status, data, requestId, retryAfter = null) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.data = data
    this.requestId = requestId
    // Seconds from the standard HTTP Retry-After header (429 queue-full etc.);
    // null when the server did not send a finite non-negative value.
    this.retryAfter = retryAfter
  }
}

function parseRetryAfterSeconds(headers) {
  const raw = headers?.get?.("Retry-After")?.trim()
  if (!raw) return null
  // Retry-After permits either integer delay-seconds or an HTTP-date.
  // Reject malformed numeric values before Date.parse can reinterpret them.
  if (/^\d+$/.test(raw)) {
    const seconds = Number(raw)
    return Number.isFinite(seconds) ? seconds : null
  }
  if (!/[A-Za-z]/.test(raw) || !raw.includes(":")) return null
  const retryAt = Date.parse(raw)
  if (!Number.isFinite(retryAt)) return null
  // Prefer the server clock when Date is available, avoiding client clock skew.
  const serverDate = Date.parse(headers?.get?.("Date") || "")
  const now = Number.isFinite(serverDate) ? serverDate : Date.now()
  return Math.max(0, Math.ceil((retryAt - now) / 1000))
}

function isJsonContentType(contentType) {
  return contentType.includes("application/json") || contentType.includes("+json")
}

function messageFromErrorData(data, fallback) {
  // Try common error shapes: { error: { message } }, { detail: { message } }, { message }, { detail }
  if (data?.error?.message) return data.error.message
  if (data?.detail?.message) return data.detail.message
  if (typeof data?.detail === "string") return data.detail
  if (data?.message) return data.message
  if (typeof data === "string" && data) return data
  if (data != null) {
    try {
      return JSON.stringify(data)
    } catch {
      // Fall through to the HTTP status fallback.
    }
  }
  return fallback
}

async function parseErrorBody(response) {
  const contentType = response.headers.get("content-type") || ""
  const fallback = response.statusText || `HTTP ${response.status}`

  if (isJsonContentType(contentType)) {
    try {
      const data = await response.json()
      return { data, message: messageFromErrorData(data, fallback) }
    } catch {
      return { data: null, message: fallback }
    }
  }

  const text = await response.text().catch(() => "")
  return { data: text || null, message: text || fallback }
}

async function handleResponse(response) {
  const requestId = response.headers.get("X-Request-ID") || null
  const contentType = response.headers.get("content-type") || ""

  if (!response.ok) {
    const { data, message } = await parseErrorBody(response)
    throw new ApiError(message, response.status, data, requestId, parseRetryAfterSeconds(response.headers))
  }

  if (response.status === 204 || response.headers.get("content-length") === "0") {
    return null
  }

  if (isJsonContentType(contentType)) {
    return response.json()
  }
  return response.text()
}

/**
 * Perform a fetch request with consistent error handling.
 * @param {string} url - Relative or absolute URL
 * @param {object} [opts] - Fetch options plus extras:
 *   @param {AbortSignal} [opts.signal] - AbortController signal
 *   @param {object} [opts.headers] - Extra headers
 *   @param {function} [opts.uploadProgress] - ({loaded, total, percent}) => void
 */
async function request(url, opts = {}) {
  const {
    signal,
    headers: customHeaders,
    uploadProgress,
    ...fetchOpts
  } = opts

  const requestId = generateRequestId()
  const headers = new Headers(customHeaders)
  if (!headers.has("X-Request-ID")) {
    headers.set("X-Request-ID", requestId)
  }

  // If body is a plain object (not FormData, not string), JSON-encode it.
  let body = fetchOpts.body
  if (body && typeof body === "object" && !(body instanceof FormData) && !(body instanceof Blob) && !(body instanceof ArrayBuffer)) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json")
    }
    if (headers.get("Content-Type") === "application/json" && typeof body !== "string") {
      body = JSON.stringify(body)
    }
  }

  // uploadProgress via XMLHttpRequest shim
  if (uploadProgress && body instanceof FormData) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open(fetchOpts.method || "GET", `${resolveBaseUrl()}${url}`)
      xhr.withCredentials = true
      headers.forEach((value, key) => xhr.setRequestHeader(key, value))
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          uploadProgress({ loaded: e.loaded, total: e.total, percent: Math.round((e.loaded / e.total) * 100) })
        }
      }
      xhr.onload = () => {
        // Mimic fetch Response for our handler
        const fakeResponse = {
          ok: xhr.status >= 200 && xhr.status < 300,
          status: xhr.status,
          statusText: xhr.statusText,
          headers: new Headers(
            xhr.getAllResponseHeaders().trim().split(/[\r\n]+/).map((line) => {
              const idx = line.indexOf(":")
              return [line.slice(0, idx).trim(), line.slice(idx + 1).trim()]
            }),
          ),
          json: async () => JSON.parse(xhr.responseText),
          text: async () => xhr.responseText,
          clone: () => ({ ...fakeResponse }),
        }
        handleResponse(fakeResponse).then(resolve).catch(reject)
      }
      xhr.onerror = () => reject(new ApiError("Network error", 0, null, requestId))
      xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"))
      if (signal) {
        if (signal.aborted) { xhr.abort() }
        else { signal.addEventListener("abort", () => xhr.abort()) }
      }
      xhr.send(body)
    })
  }

  const response = await fetch(`${resolveBaseUrl()}${url}`, {
    ...fetchOpts,
    credentials: fetchOpts.credentials || "include",
    headers,
    body,
    signal,
  })

  return handleResponse(response)
}

async function requestBlob(url, opts = {}) {
  const { signal, headers: customHeaders, ...fetchOpts } = opts
  const headers = new Headers(customHeaders)
  if (!headers.has("X-Request-ID")) headers.set("X-Request-ID", generateRequestId())
  let body = fetchOpts.body
  if (body && typeof body === "object" && !(body instanceof FormData) && !(body instanceof Blob) && !(body instanceof ArrayBuffer)) {
    if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json")
    if (headers.get("Content-Type") === "application/json") body = JSON.stringify(body)
  }
  const response = await fetch(resolveBaseUrl() + url, { ...fetchOpts, credentials: fetchOpts.credentials || "include", headers, body, signal })
  if (!response.ok) {
    const { data, message } = await parseErrorBody(response)
    throw new ApiError(
      message, response.status, data, response.headers.get("X-Request-ID"),
      parseRetryAfterSeconds(response.headers),
    )
  }
  const disposition = response.headers.get("Content-Disposition") || ""
  const match = disposition.match(/filename="?([^";]+)"?/i)
  return { blob: await response.blob(), filename: match?.[1] || "primer3-export.xlsx" }
}

export const apiClient = {
  get(url, opts = {}) {
    return request(url, { ...opts, method: "GET" })
  },
  post(url, body, opts = {}) {
    return request(url, { ...opts, method: "POST", body })
  },
  postBlob(url, body, opts = {}) {
    return requestBlob(url, { ...opts, method: "POST", body })
  },
  postForm(url, formData, opts = {}) {
    if (!(formData instanceof FormData)) {
      const fd = new FormData()
      Object.entries(formData || {}).forEach(([k, v]) => fd.append(k, v))
      formData = fd
    }
    return request(url, { ...opts, method: "POST", body: formData })
  },
  put(url, body, opts = {}) {
    return request(url, { ...opts, method: "PUT", body })
  },
  patch(url, body, opts = {}) {
    return request(url, { ...opts, method: "PATCH", body })
  },
  delete(url, opts = {}) {
    return request(url, { ...opts, method: "DELETE" })
  },
  /** Create an AbortController with a timeout (ms). */
  timeout(ms) {
    const controller = new AbortController()
    setTimeout(() => controller.abort(), ms)
    return controller
  },
}

export { ApiError }
export default apiClient
