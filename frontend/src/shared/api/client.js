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
    return window.__PRIMER_API_BASE__.replace(/\/$/, "");
  }
  // 门户同源挂载时，API 也要带 /apps/primer 前缀；直连 8097 仍保持同源根路径。
  if (typeof window !== "undefined" && window.location.pathname.startsWith("/apps/primer/")) {
    return "/apps/primer";
  }
  return (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
}

let requestCounter = 0;

function generateRequestId() {
  requestCounter += 1;
  return `web-${Date.now()}-${requestCounter}`;
}

class ApiError extends Error {
  constructor(message, status, data, requestId, retryAfter = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
    this.requestId = requestId;
    // Seconds from the standard HTTP Retry-After header (429 queue-full etc.);
    // null when the server did not send a finite non-negative value.
    this.retryAfter = retryAfter;
  }
}

function parseRetryAfterSeconds(headers) {
  const raw = headers?.get?.("Retry-After")?.trim();
  if (!raw) return null;
  // Retry-After permits either integer delay-seconds or an HTTP-date.
  // Reject malformed numeric values before Date.parse can reinterpret them.
  if (/^\d+$/.test(raw)) {
    const seconds = Number(raw);
    return Number.isFinite(seconds) ? seconds : null;
  }
  if (!/[A-Za-z]/.test(raw) || !raw.includes(":")) return null;
  const retryAt = Date.parse(raw);
  if (!Number.isFinite(retryAt)) return null;
  // Prefer the server clock when Date is available, avoiding client clock skew.
  const serverDate = Date.parse(headers?.get?.("Date") || "");
  const now = Number.isFinite(serverDate) ? serverDate : Date.now();
  return Math.max(0, Math.ceil((retryAt - now) / 1000));
}

function isJsonContentType(contentType) {
  return (
    contentType.includes("application/json") || contentType.includes("+json")
  );
}

/**
 * 把 422 校验错误的**字段级原因**拼成一句人话。
 *
 * 之前 details.errors 整段被丢掉，页面只闪一句「Request validation failed」，
 * 用户不知道是 primer_size 越界还是 included_regions 格式错 —— 只能自己
 * 一个字段一个字段试。loc 的末段就是字段名，msg 是原因。
 */
// Pydantic 的 msg 是英文；界面是中文，这里把最常见的几种翻过来。
// 翻不出来的原样保留（英文总比丢掉强），但前缀是中文。
const VALIDATION_MSG_ZH = {
  "Input should be a valid string": "应为文本",
  "Input should be a valid integer": "应为整数",
  "Input should be a valid number": "应为数字",
  "Input should be a valid list": "应为列表",
  "Input should be a valid dictionary": "应为对象",
  "Input should be a valid boolean": "应为布尔值",
  "Field required": "必填",
  "value is not a valid choice": "不是可选项之一",
  // Pydantic v2 的实际措辞是 "greater than equal"（没有 or），
  // 两种写法都留着，换版本也不会失配。
  "Input should be greater than or equal to 1": "不能小于 1",
  "Input should be greater than equal to 1": "不能小于 1",
  "Input should be less than or equal to 100": "不能大于 100",
  "Input should be less than equal to 100": "不能大于 100",
  "String should have at least 1 character": "至少 1 个字符",
  "String should have at most 255 characters": "最多 255 个字符",
  "Input should be a valid date or datetime": "应为合法日期",
  "String should match pattern": "格式不符合要求",
  "Input should be less than or equal to": "超出允许范围",
  "Input should be greater than or equal to": "低于允许范围",
};

function validationMessage(data) {
  const errors = data?.error?.details?.errors || data?.detail?.details?.errors;
  if (!Array.isArray(errors) || errors.length === 0) return null;
  const parts = [];
  for (const item of errors) {
    if (!item || typeof item !== "object") continue;
    const loc = Array.isArray(item.loc) ? item.loc[loc.length - 1] : item.loc;
    const field = typeof loc === "string" ? loc : undefined;
    const raw = typeof item.msg === "string" ? item.msg : undefined;
    const msg = raw ? VALIDATION_MSG_ZH[raw] || raw : undefined;
    if (!field && !msg) continue;
    parts.push(field ? `${field}：${msg || "不合法"}` : msg || "不合法");
  }
  if (parts.length === 0) return null;
  // 最多列 3 条：字段多的时候全列出来反而看不过来
  const shown = parts.slice(0, 3).join("；");
  return parts.length > 3 ? `${shown}（共 ${parts.length} 项）` : shown;
}

function messageFromErrorData(data, fallback) {
  // 校验错误优先：它比通用文案有用得多
  const validation = validationMessage(data);
  if (validation) return validation;
  // Try common error shapes: { error: { message } }, { detail: { message } }, { message }, { detail }
  if (data?.error?.message) return data.error.message;
  if (data?.detail?.message) return data.detail.message;
  if (typeof data?.detail === "string") return data.detail;
  if (data?.message) return data.message;
  if (typeof data === "string" && data) return data;
  if (data != null) {
    try {
      return JSON.stringify(data);
    } catch {
      // Fall through to the HTTP status fallback.
    }
  }
  return fallback;
}

async function parseErrorBody(response) {
  const contentType = response.headers.get("content-type") || "";
  const fallback = response.statusText || `HTTP ${response.status}`;

  if (isJsonContentType(contentType)) {
    try {
      const data = await response.json();
      return { data, message: messageFromErrorData(data, fallback) };
    } catch {
      return { data: null, message: fallback };
    }
  }

  const text = await response.text().catch(() => "");
  return { data: text || null, message: text || fallback };
}

async function handleResponse(response) {
  const requestId = response.headers.get("X-Request-ID") || null;
  const contentType = response.headers.get("content-type") || "";

  if (!response.ok) {
    const { data, message } = await parseErrorBody(response);
    throw new ApiError(
      message,
      response.status,
      data,
      requestId,
      parseRetryAfterSeconds(response.headers),
    );
  }

  if (
    response.status === 204 ||
    response.headers.get("content-length") === "0"
  ) {
    return null;
  }

  if (isJsonContentType(contentType)) {
    return response.json();
  }
  return response.text();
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
  const { signal, headers: customHeaders, uploadProgress, ...fetchOpts } = opts;

  const requestId = generateRequestId();
  const headers = new Headers(customHeaders);
  if (!headers.has("X-Request-ID")) {
    headers.set("X-Request-ID", requestId);
  }

  // If body is a plain object (not FormData, not string), JSON-encode it.
  let body = fetchOpts.body;
  if (
    body &&
    typeof body === "object" &&
    !(body instanceof FormData) &&
    !(body instanceof Blob) &&
    !(body instanceof ArrayBuffer)
  ) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (
      headers.get("Content-Type") === "application/json" &&
      typeof body !== "string"
    ) {
      body = JSON.stringify(body);
    }
  }

  // uploadProgress via XMLHttpRequest shim
  if (uploadProgress && body instanceof FormData) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open(fetchOpts.method || "GET", `${resolveBaseUrl()}${url}`);
      xhr.withCredentials = true;
      headers.forEach((value, key) => xhr.setRequestHeader(key, value));
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          uploadProgress({
            loaded: e.loaded,
            total: e.total,
            percent: Math.round((e.loaded / e.total) * 100),
          });
        }
      };
      xhr.onload = () => {
        // Mimic fetch Response for our handler
        const fakeResponse = {
          ok: xhr.status >= 200 && xhr.status < 300,
          status: xhr.status,
          statusText: xhr.statusText,
          headers: new Headers(
            xhr
              .getAllResponseHeaders()
              .trim()
              .split(/[\r\n]+/)
              .map((line) => {
                const idx = line.indexOf(":");
                return [line.slice(0, idx).trim(), line.slice(idx + 1).trim()];
              }),
          ),
          json: async () => JSON.parse(xhr.responseText),
          text: async () => xhr.responseText,
          clone: () => ({ ...fakeResponse }),
        };
        handleResponse(fakeResponse).then(resolve).catch(reject);
      };
      xhr.onerror = () =>
        reject(new ApiError("Network error", 0, null, requestId));
      xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"));
      if (signal) {
        if (signal.aborted) {
          xhr.abort();
        } else {
          signal.addEventListener("abort", () => xhr.abort());
        }
      }
      xhr.send(body);
    });
  }

  const response = await fetch(`${resolveBaseUrl()}${url}`, {
    ...fetchOpts,
    credentials: fetchOpts.credentials || "include",
    headers,
    body,
    signal,
  });

  return handleResponse(response);
}

async function requestBlob(url, opts = {}) {
  const { signal, headers: customHeaders, ...fetchOpts } = opts;
  const headers = new Headers(customHeaders);
  if (!headers.has("X-Request-ID"))
    headers.set("X-Request-ID", generateRequestId());
  let body = fetchOpts.body;
  if (
    body &&
    typeof body === "object" &&
    !(body instanceof FormData) &&
    !(body instanceof Blob) &&
    !(body instanceof ArrayBuffer)
  ) {
    if (!headers.has("Content-Type"))
      headers.set("Content-Type", "application/json");
    if (headers.get("Content-Type") === "application/json")
      body = JSON.stringify(body);
  }
  const response = await fetch(resolveBaseUrl() + url, {
    ...fetchOpts,
    credentials: fetchOpts.credentials || "include",
    headers,
    body,
    signal,
  });
  if (!response.ok) {
    const { data, message } = await parseErrorBody(response);
    throw new ApiError(
      message,
      response.status,
      data,
      response.headers.get("X-Request-ID"),
      parseRetryAfterSeconds(response.headers),
    );
  }
  const disposition = response.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="?([^";]+)"?/i);
  return {
    blob: await response.blob(),
    filename: match?.[1] || "primer3-export.xlsx",
  };
}

export const apiClient = {
  get(url, opts = {}) {
    return request(url, { ...opts, method: "GET" });
  },
  post(url, body, opts = {}) {
    return request(url, { ...opts, method: "POST", body });
  },
  postBlob(url, body, opts = {}) {
    return requestBlob(url, { ...opts, method: "POST", body });
  },
  postForm(url, formData, opts = {}) {
    if (!(formData instanceof FormData)) {
      const fd = new FormData();
      Object.entries(formData || {}).forEach(([k, v]) => fd.append(k, v));
      formData = fd;
    }
    return request(url, { ...opts, method: "POST", body: formData });
  },
  put(url, body, opts = {}) {
    return request(url, { ...opts, method: "PUT", body });
  },
  patch(url, body, opts = {}) {
    return request(url, { ...opts, method: "PATCH", body });
  },
  delete(url, opts = {}) {
    return request(url, { ...opts, method: "DELETE" });
  },
  /** Create an AbortController with a timeout (ms). */
  timeout(ms) {
    const controller = new AbortController();
    setTimeout(() => controller.abort(), ms);
    return controller;
  },
};

export { ApiError };
export default apiClient;
