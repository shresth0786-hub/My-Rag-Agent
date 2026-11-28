import { apiFetch } from "@/lib/api/client";

export interface JobSummary {
  job_id: string;
  status: "queued" | "running" | "completed" | "failed" | string;
  total_files: number;
  done_files: number;
  error_message?: string | null;
  results?: { total?: number; succeeded?: number; failed?: number; documents?: unknown[] } | null;
}

export function listJobs(limit = 20): Promise<JobSummary[]> {
  return apiFetch<JobSummary[]>(`/jobs?limit=${limit}`);
}

export function getJob(jobId: string): Promise<JobSummary> {
  return apiFetch<JobSummary>(`/jobs/${jobId}`);
}

export async function pollJob(
  jobId: string,
  options?: { intervalMs?: number; timeoutMs?: number }
): Promise<JobSummary> {
  const interval = options?.intervalMs ?? 2000;
  const timeout = options?.timeoutMs ?? 15 * 60 * 1000;
  const start = Date.now();
  for (;;) {
    const job = await getJob(jobId);
    if (job.status === "completed" || job.status === "failed") return job;
    if (Date.now() - start > timeout) throw new Error("Job polling timed out");
    await new Promise((r) => setTimeout(r, interval));
  }
}
