/** Adaptive, deterministic jitter for per-job polling across many active tabs/jobs. */
const TERMINAL = new Set(["completed", "succeeded", "failed", "cancelled", "canceled", "interrupted"])
const QUEUED = new Set(["pending", "queued", "starting"])
function offset(jobId) {
  let hash = 0
  for (const ch of String(jobId || "")) hash = (hash * 31 + ch.charCodeAt(0)) % 997
  return hash
}
export function jobPollingInterval(query, jobId) {
  const status = String(query?.state?.data?.status || "").toLowerCase()
  if (TERMINAL.has(status)) return false
  const failures = Math.max(0, Number(query?.state?.fetchFailureCount) || 0)
  const base = QUEUED.has(status) ? 4000 : ["running", "processing"].includes(status) ? 2000 : 2500
  return Math.min(20000, base * 2 ** Math.min(3, failures)) + offset(jobId)
}
