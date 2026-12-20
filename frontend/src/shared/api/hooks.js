/**
 * TanStack Query hooks for common API endpoints.
 */
import {
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query"
import { apiClient } from "./client"
import { formatBytes, MAX_GENOME_UPLOAD_SIZE } from "@/shared/lib/upload-utils"
import { jobPollingInterval } from "./jobPolling"

// All frontend hooks use canonical /api/v1 routes. Legacy /api aliases remain
// backend compatibility endpoints and are intentionally not called here.

// ---------- Query keys ----------
export const queryKeys = {
  engine: () => ["engine"],
  presets: () => ["presets"],
  preset: (id) => ["presets", id],
  sequence: (id) => ["sequence", id],
  job: (jobId) => ["jobs", jobId],
  design: (jobId) => ["designs", jobId],
  thermo: (hash) => ["thermo", hash],
  genome: () => ["genome"],
  genomes: () => ["genomes"],
  referenceResources: () => ["genome-reference-resources"],
  genomeDetail: (id) => ["genomes", id],
  genomeFeatures: (id, params) => ["genomes", id, "features", params],
  genomeFeatureTypes: (id, params) => ["genomes", id, "feature-types", params],
  genomeRegion: (id, params) => ["genomes", id, "region", params],
  usage: () => ["usage"],
  batchJob: (jobId) => ["batch", jobId],
  quality: (key) => ["quality", key],
  cloningEnzymes: () => ["cloning-enzymes"],
  synthesisJob: (jobId) => ["synthesis-job", jobId],
  blastStatus: () => ["specificity", "blast-status"],
  bowtieStatus: () => ["specificity", "bowtie-status"],
}

// ---------- Engine info ----------
export function useEngineInfo() {
  return useQuery({
    queryKey: queryKeys.engine(),
    queryFn: () => apiClient.get("/api/v1/engine"),
    staleTime: 5 * 60_000,
    retry: 1,
  })
}

// ---------- Presets ----------
export function usePresets() {
  return useQuery({
    queryKey: queryKeys.presets(),
    queryFn: () => apiClient.get("/api/v1/presets"),
    staleTime: 5 * 60_000,
  })
}

export function useCreatePreset() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/presets", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.presets() }),
  })
}

export function useUpdatePreset() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...payload }) => apiClient.patch(`/api/v1/presets/${encodeURIComponent(id)}`, payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.presets() }),
  })
}

export function useDeletePreset() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id) => apiClient.delete(`/api/v1/presets/${encodeURIComponent(id)}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.presets() }),
  })
}

// ---------- Sequence analysis ----------
export function useAnalyzeSequence() {
  return useMutation({
    mutationFn: ({ sequence, windowSize = 60 }) =>
      apiClient.post("/api/v1/sequence/analyze", { sequence, window_size: windowSize }),
  })
}

export function useFilterSequence() {
  return useMutation({
    mutationFn: (sequence) =>
      apiClient.post("/api/v1/sequence/filter", { sequence }),
  })
}

export function useReverseComplement() {
  return useMutation({
    mutationFn: (sequence) =>
      apiClient.post("/api/v1/sequence/reverse-complement", { sequence }),
  })
}

export function useUploadSequence() {
  return useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append("file", file)
      return apiClient.postForm("/api/v1/sequence/upload", fd)
    },
  })
}

// ---------- Local host data ----------
export function useLocalDataCatalog() {
  return useMutation({
    mutationFn: (input) => {
      const { directory, signal } = input && typeof input === "object" ? input : { directory: input }
      return apiClient.post("/api/v1/local-data/catalog", { directory: directory ?? "" }, { signal })
    },
  })
}

// ---------- Primer design ----------
export function useDesignPrimers() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/design", payload),
  })
}

export function useMethylationDesign() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/methylation/design", payload),
  })
}

// ---------- Cloning check ----------
export function useCloningEnzymes() {
  return useQuery({
    queryKey: queryKeys.cloningEnzymes(),
    queryFn: () => apiClient.get("/api/v1/cloning/enzymes"),
    // The catalogue is a static library snapshot; a digest must never run
    // against a list that a later refetch silently changed under it.
    staleTime: 30 * 60_000,
  })
}

export function useCloningDigest() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/cloning/digest", payload),
  })
}

export function useCloningScan() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/cloning/scan", payload),
  })
}

export function useEngineHealth() {
  return useQuery({
    queryKey: ["engine-health"],
    queryFn: () => apiClient.get("/api/v1/health"),
    staleTime: 60_000,
    retry: false,
  })
}

// ---------- Synthesis ----------
export function useSynthesisOptimize() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/synthesis/optimize", payload),
  })
}

/**
 * Persist a finished synthesis run as a new library entry derived from it.
 *
 * The server refuses anything that is not `completed`; a cancelled or timed-out
 * job has no sequence worth storing, and a partial record wearing the
 * appearance of a product is the outcome the report's re-check exists to
 * prevent. The name is sent because the entry is a display-named library item,
 * not a hidden side effect.
 */
export function useSaveSynthesisTemplate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ jobId, name }) => apiClient.post(`/api/v1/synthesis/jobs/${jobId}/save-template`, { name }),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.genomes() }),
  })
}

// ---------- Thermo ----------
export function useThermoCheck() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/thermo", payload),
  })
}

// ---------- Jobs ----------
export function useJob(jobId) {
  return useQuery({
    queryKey: queryKeys.job(jobId),
    queryFn: ({ signal }) => apiClient.get(`/api/v1/jobs/${encodeURIComponent(jobId)}`, { signal }),
    enabled: Boolean(jobId),
    refetchInterval: (query) => jobPollingInterval(query, jobId),
  })
}

// ---------- Genomes ----------
// Use chunked transfer well before the backend parser limit so large FASTA files
// never depend on one multipart request completing in memory.
export const LARGE_GENOME_FILE_THRESHOLD = 64 * 1024 * 1024
// Bound per-request memory while avoiding thousands of round trips for large FASTA files.
export const GENOME_UPLOAD_CHUNK_SIZE = 4 * 1024 * 1024
// Chunk-level retry budget for transient failures. A single network blip must
// not cost the user an entire multi-gigabyte upload session.
export const CHUNK_UPLOAD_MAX_ATTEMPTS = 3
// Large uploads send bounded parallel chunks so the client is not limited by
// one round-trip per 4 MiB chunk (a 4 GiB file is 1024 serial round-trips).
// Small uploads stay sequential so ordering-sensitive UX/tests are unchanged.
export const GENOME_UPLOAD_CONCURRENCY = 4
export const GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS = 9
const CHUNK_RETRY_BASE_DELAY_MS = 250
const CHUNK_RETRY_MAX_DELAY_MS = 5_000

function abortError(signal) {
  if (signal?.reason instanceof Error) return signal.reason
  const error = new Error("Genome upload aborted")
  error.name = "AbortError"
  return error
}

function throwIfAborted(signal) {
  if (!signal?.aborted) return
  throw abortError(signal)
}

/**
 * An aborted signal means the user cancelled, which is the only situation that
 * may release the staged chunks. Everything else keeps them for a retry.
 */
function isAbortError(error, signal) {
  return error?.name === "AbortError" || Boolean(signal?.aborted)
}

/**
 * Only transient failures are worth another attempt: an unreachable network
 * (`status === 0`), a `TypeError` from fetch, a server-side 5xx, an explicit
 * 429, or a signal timeout. Semantic 4xx responses (400/413/422/...) are final
 * — retrying them would only waste the user's bandwidth.
 */
export function isRetryableChunkError(error) {
  if (!error || error.name === "AbortError") return false
  if (error.name === "TimeoutError") return true
  const status = error.status == null ? Number.NaN : Number(error.status)
  if (Number.isFinite(status)) return status === 0 || status === 429 || status >= 500
  return error instanceof TypeError
}

function chunkRetryDelay(attempt) {
  const ceiling = Math.min(CHUNK_RETRY_MAX_DELAY_MS, CHUNK_RETRY_BASE_DELAY_MS * 2 ** (attempt - 1))
  // Half-jittered exponential backoff keeps many concurrent chunks from
  // retrying in lockstep against a struggling server.
  return Math.round(ceiling * (0.5 + Math.random() * 0.5))
}

function sleepWithSignal(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError(signal))
      return
    }
    const onAbort = () => {
      clearTimeout(timer)
      reject(abortError(signal))
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener?.("abort", onAbort)
      resolve()
    }, ms)
    signal?.addEventListener?.("abort", onAbort, { once: true })
  })
}

function defaultChunkFailureMessage(index, count, detail) {
  // Retries inside this function reuse the same upload id and byte range, but a
  // *new* upload allocates a fresh id (`/api/v1/uploads` in
  // `uploadGenomeInChunks`), so the staged chunks are not resumed. Say what
  // actually happens instead of promising a cheap retry.
  return `Chunk ${index} of ${count} failed: ${detail}. Already uploaded chunks are not lost, but starting the upload again transfers the whole file from the start.`
}

async function sha256Blob(blob) {
  const subtle = globalThis.crypto?.subtle
  // The server treats the per-chunk digest as optional. Some LAN/HTTP contexts
  // expose no Web Crypto, so continue with backend-side size/content validation.
  if (!subtle || typeof blob.arrayBuffer !== "function") return null
  const digest = await subtle.digest("SHA-256", await blob.arrayBuffer())
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("")
}

/**
 * Upload one chunk with bounded retries. Transient failures reuse the same
 * byte range (`File.slice()` is repeatable, so every attempt reads a fresh
 * Blob view) while keeping the committed progress intact.
 *
 * @param {object} options
 * @param {object} [options.messages] caller-supplied i18n formatters
 * @param {function(number, number, string): string} [options.messages.chunkFailed]
 *   `(index, count, detail) => string`, so the failure copy follows the active
 *   UI language without this module importing the translation hook.
 */
async function uploadChunkWithRetry({
  file, start, end, chunkIndex, chunkCount, uploadIdSegment,
  signal, uploadProgress, loaded, total, messages,
}) {
  let lastError
  for (let attempt = 1; attempt <= CHUNK_UPLOAD_MAX_ATTEMPTS; attempt += 1) {
    throwIfAborted(signal)
    try {
      const chunk = file.slice(start, end)
      const chunkHash = await sha256Blob(chunk)
      throwIfAborted(signal)
      const headers = { "Content-Type": "application/octet-stream" }
      if (chunkHash) headers["X-Chunk-SHA256"] = chunkHash
      return await apiClient.post(
        `/api/v1/uploads/${uploadIdSegment}/chunks?chunk_index=${chunkIndex}`,
        chunk,
        { signal, headers },
      )
    } catch (error) {
      if (isAbortError(error, signal)) {
        if (error?.name === "AbortError") throw error
        throwIfAborted(signal)
        throw error
      }
      lastError = error
      if (!isRetryableChunkError(error) || attempt >= CHUNK_UPLOAD_MAX_ATTEMPTS) break
      // Report the retry without resetting progress: `loaded` still counts the
      // bytes the server has already accepted.
      uploadProgress?.({
        loaded,
        total,
        percent: total ? Math.round((loaded / total) * 100) : 0,
        retrying: true,
        attempt: attempt + 1,
        maxAttempts: CHUNK_UPLOAD_MAX_ATTEMPTS,
        chunkIndex: chunkIndex + 1,
        chunkCount,
      })
      await sleepWithSignal(chunkRetryDelay(attempt), signal)
    }
  }

  const detail = lastError?.message || String(lastError)
  const describe = messages?.chunkFailed || defaultChunkFailureMessage
  const failure = new Error(describe(chunkIndex + 1, chunkCount, detail))
  failure.name = "GenomeChunkUploadError"
  failure.cause = lastError
  failure.status = lastError?.status
  failure.chunkIndex = chunkIndex
  failure.retryable = isRetryableChunkError(lastError)
  throw failure
}

/**
 * One shape for every genome-upload response.
 *
 * ``POST /uploads/{id}/complete`` is asynchronous now, so it answers one of two
 * bodies and neither is the old synchronous one:
 *
 * * **202** ``{job_id, status, upload_id, phase: "finalizing"}`` — cheap
 *   preconditions passed and one background job owns finalize **and** indexing.
 *   The genome id does not exist yet: it is only published when that job
 *   reports ``completed`` (``result.genome_id``).
 * * **200** ``{genome_id, upload_id, phase: "finalized", recovered: true}`` — an
 *   earlier request already finalized this upload, so the finished genome is
 *   returned directly and there is no job to track.
 *
 * The small-file ``POST /genomes`` response (``{genome_id, upload, index_job}``)
 * is folded into the same contract so callers never branch on upload size.
 *
 * @returns {{upload_id: (string|null), genome_id: (string|null),
 *   job_id: (string|null), phase: string, recovered: boolean}}
 */
export function normalizeGenomeUploadResult(response) {
  const body = response || {}
  const jobId = body.job_id || body.finalize_job?.job_id || body.index_job?.job_id || null
  const genomeId = body.genome_id || body.upload?.file_hash || body.upload?.genome_id || null
  const uploadId = body.upload_id || body.upload?.upload_id || null
  const normalized = {
    ...body,
    upload_id: uploadId,
    genome_id: genomeId,
    // The finalize + index job to observe. For a 202 this is the only source of
    // the published genome id, so the UI must track it to a terminal state.
    job_id: jobId,
    phase: body.phase || (genomeId && !body.job_id ? "finalized" : "finalizing"),
    recovered: Boolean(body.recovered),
  }
  if (jobId && !normalized.index_job) {
    // Compatibility alias for the synchronous ``index_job`` readers (the primer
    // design page drives the shared upload mutation and pins its progress panel
    // to ``response.index_job.job_id``). The field is a superset: the job it
    // points at also performs the finalize step.
    normalized.index_job = { job_id: jobId, status: body.status ?? "pending" }
  }
  return normalized
}

// Finalize/index ``AppError.error_code`` values the upload job can report (it
// prefixes them onto ``job.error`` as ``<error_code>: <message>``). Anything
// else falls back to the server text so an unmapped failure is still readable.
const GENOME_JOB_ERROR_KEYS = {
  validation_error: "genome.finalizeInvalidFasta",
  upload_chunks_missing: "genome.finalizeChunksMissing",
  upload_size_exceeded: "genome.finalizeSizeExceeded",
  upload_size_mismatch: "genome.finalizeSizeMismatch",
  upload_hash_mismatch: "genome.finalizeHashMismatch",
  upload_not_found: "genome.finalizeUploadGone",
}

/**
 * Map ``"<error_code>: <message>"`` from a genome upload job to an i18n key.
 * Returns ``null`` for an unknown code, which means "show the server text".
 */
export function genomeJobErrorKey(errorText) {
  const raw = String(errorText ?? "").trim()
  const separator = raw.indexOf(":")
  if (separator <= 0) return null
  const code = raw.slice(0, separator).trim()
  return GENOME_JOB_ERROR_KEYS[code] || null
}

/**
 * Readable failure copy for a failed finalize/index job.
 *
 * A mapped ``error_code`` becomes friendly localised text while the server's own
 * detail is kept in parentheses (for invalid FASTA the detail names the offending
 * position). An unmapped code is shown verbatim: dropping it would hide the only
 * diagnosis the backend produced.
 */
export function genomeJobErrorMessage(errorText, t) {
  const raw = String(errorText ?? "").trim()
  if (!raw) return t("genome.indexFailed")
  const key = genomeJobErrorKey(raw)
  if (!key) return raw
  const separator = raw.indexOf(":")
  const detail = raw.slice(separator + 1).trim()
  const friendly = t(key)
  return detail ? `${friendly} (${detail})` : friendly
}

export async function uploadGenomeInChunks({ file, uploadProgress, signal, messages }) {
  const total = Number(file.size)
  const filename = file.name || "genome.fasta"
  const initForm = new FormData()
  initForm.append("filename", filename)
  initForm.append("file_size", String(total))
  uploadProgress?.({ loaded: 0, total, percent: 0, retrying: false })

  const init = await apiClient.postForm("/api/v1/uploads", initForm, { signal })
  const uploadId = init?.upload_id
  if (!uploadId) throw new Error("Large genome upload initialization did not return an upload id")
  const negotiatedChunkSize = Number(init?.chunk_size)
  const chunkSize = Number.isSafeInteger(negotiatedChunkSize) && negotiatedChunkSize > 0
    ? negotiatedChunkSize
    : GENOME_UPLOAD_CHUNK_SIZE
  const chunkCount = Math.max(1, Math.ceil(total / chunkSize))
  const uploadIdSegment = encodeURIComponent(uploadId)

  try {
    const concurrency = chunkCount > GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS ? GENOME_UPLOAD_CONCURRENCY : 1
    let nextChunkIndex = 0
    let loaded = 0
    let failure = null
    const worker = async () => {
      while (!failure) {
        try {
          throwIfAborted(signal)
        } catch (error) {
          failure = error
          return
        }
        const chunkIndex = nextChunkIndex
        if (chunkIndex >= chunkCount) return
        nextChunkIndex += 1
        const start = chunkIndex * chunkSize
        const end = Math.min(start + chunkSize, total)
        try {
          await uploadChunkWithRetry({
            file, start, end, chunkIndex, chunkCount, uploadIdSegment,
            signal, uploadProgress, loaded, total, messages,
          })
        } catch (error) {
          // Keep staging intact: the outer catch decides whether this was a
          // user abort (DELETE) or a transient failure (keep chunks for retry).
          if (!failure) failure = error
          return
        }
        loaded += end - start
        // Clear the retry flag: the progress object is merged into previous UI
        // state, so a stale `retrying: true` would keep the hint on screen.
        uploadProgress?.({ loaded, total, percent: total ? Math.round((loaded / total) * 100) : 100, retrying: false })
      }
    }
    await Promise.all(Array.from({ length: concurrency }, () => worker()))
    if (failure) throw failure

    throwIfAborted(signal)
    // ``/complete`` only runs cheap preconditions now and answers 202 with the
    // background finalize+index job, so this request is short. Publish an
    // indeterminate stage anyway: the response itself carries no usable
    // percentage, and aborting the request before the 202 arrives is what
    // discards the staged chunks (a user cancel).
    uploadProgress?.({ loaded: total, total, percent: 100, phase: "finalizing", retrying: false })
    return normalizeGenomeUploadResult(
      await apiClient.post(`/api/v1/uploads/${uploadIdSegment}/complete`, null, { signal }),
    )
  } catch (error) {
    if (!isAbortError(error, signal)) throw error
    // Only an explicit user cancellation releases the staged chunks. A network
    // error, 5xx or timeout keeps them: the server's TTL sweep stays the
    // fallback, and the user can retry without losing uploaded bytes.
    // Use a fresh request because the upload's AbortSignal may already be aborted.
    try { await apiClient.delete(`/api/v1/uploads/${uploadIdSegment}`) } catch { /* TTL remains a fallback */ }
    if (signal?.aborted && error?.name !== "AbortError") throw abortError(signal)
    throw error
  }
}

export function normalizeCodonList(value, fallback = []) {
  const tokens = Array.isArray(value) ? value : String(value ?? "").split(/[,;\s]+/)
  const codons = tokens.map((token) => String(token).trim().toUpperCase()).filter(Boolean)
  if (codons.length === 0) return [...fallback]
  const invalid = codons.filter((codon) => !/^[ACGT]{3}$/.test(codon))
  if (invalid.length > 0) {
    const error = new Error(`Invalid codon list: ${invalid.join(", ")}`)
    error.code = "invalid_codon_list"
    throw error
  }
  return [...new Set(codons)]
}

/**
 * Genome list query.
 *
 * Called with no arguments it returns the full list array (existing selector
 * consumers).  Called with `{ limit, offset, q, source }` it returns
 * `{ genomes, total }` from the paginated endpoint, so a library page fetches
 * only the rows it renders instead of the whole multi-megabyte payload.
 */
export function useGenomes(options = null) {
  const paged = Boolean(options && (options.limit != null || options.offset || options.q || options.source))
  // Selectors only consume identity/selector fields; the summary view skips the
  // per-row manifest refresh and the multi-megabyte full metadata payload.
  let url = paged ? "/api/v1/genomes" : "/api/v1/genomes?view=summary"
  if (paged) {
    const params = new URLSearchParams()
    if (options.limit != null) params.set("limit", String(options.limit))
    if (options.offset) params.set("offset", String(options.offset))
    if (options.q) params.set("q", options.q)
    if (options.source && options.source !== "all") params.set("source", options.source)
    const query = params.toString()
    if (query) url += `?${query}`
  }
  return useQuery({
    queryKey: paged
      ? ["genomes", "page", {
        limit: options.limit ?? null,
        offset: options.offset ?? 0,
        q: options.q ?? "",
        source: options.source ?? "all",
      }]
      : queryKeys.genomes(),
    queryFn: ({ signal }) => apiClient.get(url, { signal }).then((response) => (
      paged
        ? { genomes: response.genomes || [], total: Number(response.total) || 0 }
        : (response.genomes || [])
    )),
    staleTime: paged ? 30_000 : 5 * 60_000,
    placeholderData: paged ? (previous) => previous : undefined,
  })
}

export function useReferenceResources() {
  return useQuery({
    queryKey: queryKeys.referenceResources(),
    queryFn: ({ signal }) => apiClient.get("/api/v1/genome/resources", { signal }).then((r) => r.resources || []),
    staleTime: 5 * 60_000,
  })
}

export function useInstallReferenceResource() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (resourceId) => apiClient.post(`/api/v1/genome/resources/${encodeURIComponent(resourceId)}/install`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.genomes() }),
  })
}

export function useGenome(genomeId) {
  return useQuery({
    queryKey: queryKeys.genomeDetail(genomeId),
    queryFn: ({ signal }) => apiClient.get(`/api/v1/genomes/${encodeURIComponent(genomeId)}`, { signal }),
    enabled: Boolean(genomeId),
    staleTime: 2 * 60_000,
  })
}

export function useGenomeRegion() {
  return useMutation({
    mutationFn: ({ genomeId, seqid, position, upstream, downstream, signal }) => {
      const params = new URLSearchParams({ seqid, position: String(position), upstream: String(upstream), downstream: String(downstream) })
      return apiClient.get(`/api/v1/genomes/${encodeURIComponent(genomeId)}/region?${params.toString()}`, { signal })
    },
  })
}

export function useGenomeRegionWindow(genomeId, { seqid, position, windowSize = 10000, enabled = true } = {}) {
  const halfLeft = Math.floor((windowSize - 1) / 2)
  const halfRight = windowSize - halfLeft - 1
  const params = { seqid, position, windowSize }
  return useQuery({
    queryKey: queryKeys.genomeRegion(genomeId, params),
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams({
        seqid: String(seqid),
        position: String(position),
        upstream: String(halfLeft),
        downstream: String(halfRight),
      })
      return apiClient.get("/api/v1/genomes/" + encodeURIComponent(genomeId) + "/region?" + qs.toString(), { signal })
    },
    enabled: Boolean(genomeId && seqid && Number(position) > 0) && enabled,
    staleTime: 60_000,
    retry: 1,
  })
}

export function useDeleteGenome() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (genomeId) => apiClient.delete(`/api/v1/genomes/${encodeURIComponent(genomeId)}`),
    onSuccess: (_data, genomeId) => {
      qc.removeQueries({ queryKey: queryKeys.genomeDetail(genomeId) })
      qc.invalidateQueries({ queryKey: queryKeys.genomes() })
    },
  })
}

export function useAnalysisExport() {
  return useMutation({
    mutationFn: ({ result, analysisType = "analysis" }) => apiClient.postBlob(`/api/v1/analysis/export?format=xlsx&analysis_type=${encodeURIComponent(analysisType)}`, { result }),
  })
}

export function useUploadGenome() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ file, uploadProgress, signal, messages }) => {
      if (file.size > MAX_GENOME_UPLOAD_SIZE) {
        throw new Error(`Genome file exceeds the ${formatBytes(MAX_GENOME_UPLOAD_SIZE)} upload limit`)
      }
      if (file.size > LARGE_GENOME_FILE_THRESHOLD) {
        return normalizeGenomeUploadResult(
          await uploadGenomeInChunks({ file, uploadProgress, signal, messages }),
        )
      }
      const fd = new FormData()
      fd.append("file", file)
      return normalizeGenomeUploadResult(
        await apiClient.postForm("/api/v1/genomes", fd, { uploadProgress, signal }),
      )
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.genomes() })
    },
  })
}

export function useSaveTemplate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ name, sequence }) => apiClient.post("/api/v1/genomes/from-sequence", { name, sequence }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.genomes() })
    },
  })
}

export function useUploadGenomeAnnotation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ genomeId, file, annotationType = "auto", annotationRole = "reference", signal, uploadProgress }) => {
      const fd = new FormData()
      fd.append("file", file)
      fd.append("annotation_type", annotationType)
      fd.append("annotation_role", annotationRole)
      return apiClient.postForm(
        `/api/v1/genomes/${encodeURIComponent(genomeId)}/annotations`,
        fd,
        { signal, uploadProgress },
      )
    },
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: queryKeys.genomes() })
      qc.invalidateQueries({ queryKey: queryKeys.genomeDetail(variables.genomeId) })
      qc.invalidateQueries({ queryKey: ["genomes", variables.genomeId, "features"] })
    },
  })
}

export function useUploadGenomeSupportingFiles() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ genomeId, annotation, repeatAnnotation, cdnaAnnotation, vcfAnnotation, fai, annotationType = "auto", repeatAnnotationType = "auto", cdnaAnnotationType = "auto", vcfAnnotationType = "auto", signal, uploadProgress }) => {
      const fd = new FormData()
      if (annotation) fd.append("annotation", annotation)
      if (repeatAnnotation) fd.append("repeat_annotation", repeatAnnotation)
      if (cdnaAnnotation) fd.append("cdna_annotation", cdnaAnnotation)
      if (vcfAnnotation) fd.append("vcf_annotation", vcfAnnotation)
      if (fai) fd.append("fai", fai)
      fd.append("annotation_type", annotationType)
      fd.append("repeat_annotation_type", repeatAnnotationType)
      fd.append("cdna_annotation_type", cdnaAnnotationType)
      fd.append("vcf_annotation_type", vcfAnnotationType)
      return apiClient.postForm(
        `/api/v1/genomes/${encodeURIComponent(genomeId)}/supporting-files`,
        fd,
        { signal, uploadProgress },
      )
    },
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: queryKeys.genomes() })
      qc.invalidateQueries({ queryKey: queryKeys.genomeDetail(variables.genomeId) })
      qc.invalidateQueries({ queryKey: ["genomes", variables.genomeId, "features"] })
    },
  })
}

export function useRenameGenome() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ genomeId, name }) => apiClient.patch(`/api/v1/genomes/${encodeURIComponent(genomeId)}`, { name }),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: queryKeys.genomes() })
      qc.invalidateQueries({ queryKey: queryKeys.genomeDetail(variables.genomeId) })
    },
  })
}

export function useGenomeFeatures(genomeId, params) {
  const {
    page = 1, pageSize = 50, featureType, minLength, strand, seqid, start, end, track,
    includeAncestors = false, enabled = true,
    // The catalog's `annotation_revision` identifies the annotation snapshot
    // the type filter was chosen from. Keeping it in the query identity means a
    // re-published annotation refetches the page list under the new snapshot
    // instead of showing rows next to a type list from the previous one. It is
    // never sent to the service: the server has no such parameter.
    revision = null,
  } = params || {}
  return useQuery({
    queryKey: queryKeys.genomeFeatures(genomeId, { page, pageSize, featureType, minLength, strand, seqid, start, end, track, includeAncestors, revision }),
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams()
      qs.set("page", String(page))
      qs.set("page_size", String(pageSize))
      if (featureType) qs.set("type", featureType)
      if (minLength) qs.set("min_length", String(minLength))
      if (strand) qs.set("strand", strand)
      if (seqid) qs.set("seqid", seqid)
      if (start != null) qs.set("start", String(start))
      if (end != null) qs.set("end", String(end))
      if (track) qs.set("track", track)
      if (includeAncestors) qs.set("include_ancestors", "true")
      return apiClient.get(`/api/v1/genomes/${encodeURIComponent(genomeId)}/features?${qs.toString()}`, { signal })
    },
    enabled: Boolean(genomeId) && enabled,
    staleTime: 5 * 60_000,
  })
}

/**
 * P2-i: the annotation type catalog for one sequence/track. It answers with
 * whole-selection counts, so the UI never presents a window number as a total,
 * and it reports `available: false` when the store predates the catalog instead
 * of guessing a type list.
 */
export function useGenomeFeatureTypes(genomeId, { seqid, track, enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.genomeFeatureTypes(genomeId, { seqid, track }),
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams()
      if (seqid) qs.set("seqid", seqid)
      if (track) qs.set("track", track)
      const suffix = qs.toString()
      return apiClient.get(`/api/v1/genomes/${encodeURIComponent(genomeId)}/feature-types${suffix ? "?" + suffix : ""}`, { signal })
    },
    enabled: Boolean(genomeId) && enabled,
    staleTime: 5 * 60_000,
  })
}

export function useDesignPromoter() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/promoters/design", payload),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: queryKeys.genomeDetail(variables.genome_id) })
    },
  })
}

// ---------- Specificity ----------
export function useBlastAvailability() {
  return useQuery({
    queryKey: queryKeys.blastStatus(),
    queryFn: () => apiClient.get("/api/v1/specificity/blast/status"),
    staleTime: 5 * 60_000,
    retry: false,
  })
}

export function useBowtieAvailability() {
  return useQuery({
    queryKey: queryKeys.bowtieStatus(),
    queryFn: () => apiClient.get("/api/v1/specificity/bowtie/status"),
    staleTime: 5 * 60_000,
    retry: false,
  })
}

export function useBowtieSpecificity() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/specificity/bowtie", payload),
  })
}

export function useBlastSpecificity() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/specificity/blast", payload),
  })
}

export function useLocalSpecificity() {
  return useMutation({
    mutationFn: ({ primerSeq, templateSeq, maxMismatches = 0 }) =>
      apiClient.post("/api/v1/specificity/local", {
        primer_seq: primerSeq,
        template_seq: templateSeq,
        max_mismatches: maxMismatches,
      }),
  })
}

export function useLocalPairSpecificity() {
  return useMutation({
    mutationFn: ({ sequence, pairs, maxMismatches = 0 }) =>
      apiClient.post("/api/v1/specificity/local", {
        sequence,
        pairs,
        max_mismatches: maxMismatches,
      }),
  })
}

// ---------- Batch design ----------
export function useSubmitBatch() {
  return useMutation({
    mutationFn: ({ file, text, designs, presetId, params, uploadProgress, signal }) => {
      if (file) {
        const fd = new FormData()
        fd.append("file", file)
        if (presetId) fd.append("preset_id", presetId)
        fd.append("params_json", JSON.stringify(params || {}))
        return apiClient.postForm("/api/v1/batch/design", fd, { uploadProgress, signal })
      }
      // JSON body
      const body = {}
      if (designs) {
        body.designs = designs
      } else if (text) {
        body.text = text
      }
      if (presetId) body.preset_id = presetId
      if (params) body.params = params
      return apiClient.post("/api/v1/batch/design", body)
    },
  })
}

export function useBatchJob(jobId) {
  return useQuery({
    queryKey: queryKeys.batchJob(jobId),
    queryFn: ({ signal }) => apiClient.get(`/api/v1/batch/${encodeURIComponent(jobId)}`, { signal }),
    enabled: Boolean(jobId),
    refetchInterval: (query) => jobPollingInterval(query, jobId),
  })
}

// ---------- Quality analysis ----------
export function useQualityAnalyze() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/quality/analyze", payload),
  })
}

// ---------- Export download helper ----------
export function getExportUrl(jobId, format = "csv", layout) {
  // Same resolution order as apiClient: the launcher injects the sidecar port at
  // runtime (window.__PRIMER_API_BASE__), so the anchor-based download must not
  // fall back to the SPA origin when that is present.
  const base = (typeof window !== "undefined" && window.__PRIMER_API_BASE__)
    || import.meta.env.VITE_API_URL
    || ""
  const suffix = layout ? `&layout=${encodeURIComponent(layout)}` : ""
  return `${base.replace(/\/$/, "")}/api/v1/exports/${jobId}?format=${format}${suffix}`
}

export function downloadExport(jobId, format = "csv", layout) {
  const url = getExportUrl(jobId, format, layout)
  const a = document.createElement("a")
  a.href = url
  a.download = `primer3-${jobId.slice(0, 8)}.${format}`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
}

// ---------- Plasmid Auto-Annotation (GenePad 314-feature MIT library) ----------
export function usePlasmidFeatures({ category = "", q = "" } = {}) {
  return useQuery({
    queryKey: ["cloning", "plasmid-features", category, q],
    queryFn: ({ signal }) => {
      const sp = new URLSearchParams()
      if (category && category !== "all") sp.set("category", category)
      if (q) sp.set("q", q)
      const qs = sp.toString()
      return apiClient.get(`/api/v1/cloning/features${qs ? "?" + qs : ""}`, { signal })
    },
    staleTime: 10 * 60 * 1000,
  })
}

export function usePlasmidAnnotate() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/cloning/annotate", payload),
  })
}
