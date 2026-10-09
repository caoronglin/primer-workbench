import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { apiClient } from "@/shared/api/client"

export const JOB_HISTORY_QUERY_KEY = ["job-history"]
export const JOB_QUEUE_QUERY_KEY = ["job-queue"]

export const TERMINAL_JOB_STATUSES = new Set([
  "completed",
  "succeeded",
  "failed",
  "cancelled",
  "interrupted",
])

export const ACTIVE_JOB_STATUSES = new Set([
  "pending",
  "queued",
  "running",
  "starting",
  "processing",
])

export function normalizeJobStatus(status) {
  return String(status || "").trim().toLowerCase()
}

export function isTerminalJobStatus(status) {
  return TERMINAL_JOB_STATUSES.has(normalizeJobStatus(status))
}

export function isActiveJobStatus(status) {
  return ACTIVE_JOB_STATUSES.has(normalizeJobStatus(status))
}

export function buildJobHistoryUrl({ status = "", jobType = "", limit = 50 } = {}) {
  const params = new URLSearchParams()
  if (jobType) params.set("job_type", jobType)
  if (status) params.set("status", status)
  params.set("limit", String(limit))
  return "/api/v1/jobs?" + params.toString()
}

export function normalizeJobListResponse(payload) {
  if (Array.isArray(payload)) return payload
  if (Array.isArray(payload?.jobs)) return payload.jobs
  return []
}

export function useJobDetails(jobId, { enabled = true } = {}) {
  return useQuery({
    queryKey: ["jobs", jobId],
    queryFn: ({ signal }) => apiClient.get("/api/v1/jobs/" + encodeURIComponent(jobId), { signal }),
    enabled: Boolean(jobId) && enabled,
    staleTime: 30_000,
  })
}


export function useJobQueueStatus() {
  return useQuery({
    queryKey: JOB_QUEUE_QUERY_KEY,
    queryFn: ({ signal }) => apiClient.get("/api/v1/jobs/queue", { signal }),
    staleTime: 2_000,
    refetchInterval: 2_000,
  })
}

export function useJobHistory({ status = "", jobType = "", limit = 50 } = {}) {
  const query = useQuery({
    queryKey: [...JOB_HISTORY_QUERY_KEY, { status, jobType, limit }],
    queryFn: ({ signal }) => apiClient
      .get(buildJobHistoryUrl({ status, jobType, limit }), { signal })
      .then(normalizeJobListResponse),
    staleTime: 5_000,
    refetchInterval: (currentQuery) => {
      const jobs = currentQuery.state.data || []
      return jobs.some((job) => isActiveJobStatus(job.status)) ? 2_000 : false
    },
  })

  return {
    ...query,
    jobs: query.data || [],
  }
}

export function useCancelJob() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (jobId) => apiClient.post(
      "/api/v1/jobs/" + encodeURIComponent(jobId) + "/cancel",
      {},
    ),
    onSuccess: async (_data, jobId) => {
      await queryClient.invalidateQueries({
        queryKey: JOB_HISTORY_QUERY_KEY,
        refetchType: "active",
      })
      await queryClient.invalidateQueries({ queryKey: ["jobs", jobId] })
      await queryClient.invalidateQueries({ queryKey: JOB_QUEUE_QUERY_KEY })
    },
  })
}
