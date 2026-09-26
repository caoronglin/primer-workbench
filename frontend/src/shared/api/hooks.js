/**
 * TanStack Query hooks for common API endpoints.
 */
import {
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query"
import { apiClient } from "./client"
import { MAX_GENOME_UPLOAD_SIZE } from "@/shared/lib/upload-utils"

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
  genomeRegion: (id, params) => ["genomes", id, "region", params],
  usage: () => ["usage"],
  batchJob: (jobId) => ["batch", jobId],
  quality: (key) => ["quality", key],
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
    mutationFn: (directory) => apiClient.post("/api/v1/local-data/catalog", { directory: directory || null }),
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

// ---------- Thermo ----------
export function useThermoCheck() {
  return useMutation({
    mutationFn: (payload) => apiClient.post("/api/v1/thermo", payload),
  })
}

// ---------- Jobs ----------
const TERMINAL_JOB_STATUSES = new Set([
  "completed",
  "succeeded",
  "failed",
  "cancelled",
  "interrupted",
])

export function useJob(jobId) {
  return useQuery({
    queryKey: queryKeys.job(jobId),
    queryFn: ({ signal }) => apiClient.get(`/api/v1/jobs/${encodeURIComponent(jobId)}`, { signal }),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (TERMINAL_JOB_STATUSES.has(status)) {
        return false
      }
      return 1500
    },
  })
}

// ---------- Genomes ----------
// Use chunked transfer well before the backend parser limit so large FASTA files
// never depend on one multipart request completing in memory.
export const LARGE_GENOME_FILE_THRESHOLD = 8 * 1024 * 1024
// Bound per-request memory while avoiding thousands of round trips for large FASTA files.
export const GENOME_UPLOAD_CHUNK_SIZE = 4 * 1024 * 1024

function throwIfAborted(signal) {
  if (!signal?.aborted) return
  if (signal.reason instanceof Error) throw signal.reason
  const error = new Error("Genome upload aborted")
  error.name = "AbortError"
  throw error
}

async function sha256Blob(blob) {
  const subtle = globalThis.crypto?.subtle
  // The server treats the per-chunk digest as optional. Some LAN/HTTP contexts
  // expose no Web Crypto, so continue with backend-side size/content validation.
  if (!subtle || typeof blob.arrayBuffer !== "function") return null
  const digest = await subtle.digest("SHA-256", await blob.arrayBuffer())
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("")
}

export async function uploadGenomeInChunks({ file, uploadProgress, signal }) {
  const total = Number(file.size)
  const filename = file.name || "genome.fasta"
  const initForm = new FormData()
  initForm.append("filename", filename)
  initForm.append("file_size", String(total))
  uploadProgress?.({ loaded: 0, total, percent: 0 })

  const init = await apiClient.postForm("/api/v1/uploads", initForm, { signal })
  const uploadId = init?.upload_id
  if (!uploadId) throw new Error("Large genome upload initialization did not return an upload id")
  const negotiatedChunkSize = Number(init?.chunk_size)
  const chunkSize = Number.isSafeInteger(negotiatedChunkSize) && negotiatedChunkSize > 0
    ? negotiatedChunkSize
    : GENOME_UPLOAD_CHUNK_SIZE

  try {
    let loaded = 0
    let chunkIndex = 0
    while (loaded < total) {
      throwIfAborted(signal)
      const end = Math.min(loaded + chunkSize, total)
      const chunk = file.slice(loaded, end)
      const chunkHash = await sha256Blob(chunk)
      throwIfAborted(signal)
      const headers = { "Content-Type": "application/octet-stream" }
      if (chunkHash) headers["X-Chunk-SHA256"] = chunkHash
      await apiClient.post(
        `/api/v1/uploads/${encodeURIComponent(uploadId)}/chunks?chunk_index=${chunkIndex}`,
        chunk,
        { signal, headers },
      )
      loaded = end
      chunkIndex += 1
      uploadProgress?.({ loaded, total, percent: total ? Math.round((loaded / total) * 100) : 100 })
    }

    throwIfAborted(signal)
    return await apiClient.post(`/api/v1/uploads/${encodeURIComponent(uploadId)}/complete`, null, { signal })
  } catch (error) {
    // A cancelled browser request must not retain partial chunks until the TTL sweep.
    // Use a fresh request because the upload's AbortSignal may already be aborted.
    try { await apiClient.delete(`/api/v1/uploads/${encodeURIComponent(uploadId)}`) } catch { /* TTL remains a fallback */ }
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

export function useGenomes() {
  return useQuery({
    queryKey: queryKeys.genomes(),
    queryFn: () => apiClient.get("/api/v1/genomes").then((r) => r.genomes || []),
    staleTime: 5 * 60_000,
  })
}

export function useReferenceResources() {
  return useQuery({
    queryKey: queryKeys.referenceResources(),
    queryFn: () => apiClient.get("/api/v1/genome/resources").then((r) => r.resources || []),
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
    queryFn: () => apiClient.get(`/api/v1/genomes/${encodeURIComponent(genomeId)}`),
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
    mutationFn: ({ file, uploadProgress, signal }) => {
      if (file.size > MAX_GENOME_UPLOAD_SIZE) {
        throw new Error("Genome file exceeds the 4 GiB upload limit")
      }
      if (file.size > LARGE_GENOME_FILE_THRESHOLD) {
        return uploadGenomeInChunks({ file, uploadProgress, signal })
      }
      const fd = new FormData()
      fd.append("file", file)
      return apiClient.postForm("/api/v1/genomes", fd, { uploadProgress, signal })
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
    mutationFn: ({ genomeId, annotation, repeatAnnotation, fai, annotationType = "auto", repeatAnnotationType = "auto", signal, uploadProgress }) => {
      const fd = new FormData()
      if (annotation) fd.append("annotation", annotation)
      if (repeatAnnotation) fd.append("repeat_annotation", repeatAnnotation)
      if (fai) fd.append("fai", fai)
      fd.append("annotation_type", annotationType)
      fd.append("repeat_annotation_type", repeatAnnotationType)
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
  const { page = 1, pageSize = 50, featureType, minLength, strand, seqid, start, end, track, includeAncestors = false, enabled = true } = params || {}
  return useQuery({
    queryKey: queryKeys.genomeFeatures(genomeId, { page, pageSize, featureType, minLength, strand, seqid, start, end, track, includeAncestors }),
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
    placeholderData: (prev) => prev,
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
    queryFn: () => apiClient.get(`/api/v1/batch/${jobId}`),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (status === "completed" || status === "failed" || status === "cancelled") {
        return false
      }
      return 1500
    },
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
  const base = import.meta.env.VITE_API_URL || ""
  const suffix = layout ? `&layout=${encodeURIComponent(layout)}` : ""
  return `${base}/api/v1/exports/${jobId}?format=${format}${suffix}`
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
