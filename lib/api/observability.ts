import { apiFetch } from "@/lib/api/client";

export interface StatsSnapshot {
  queries_total: number;
  cache_hits: number;
  cache_misses: number;
  cache_hit_rate: number;
  avg_query_latency_ms: number;
  uploads_total: number;
  uploads_files: number;
  jobs_total: number;
  jobs_completed: number;
  jobs_failed: number;
}

export function getStats(): Promise<StatsSnapshot> {
  return apiFetch<StatsSnapshot>("/stats", { timeout: 15000 });
}

export interface AuthMe {
  auth_enabled: boolean;
  email?: string | null;
  role?: string | null;
}

export function authMe(): Promise<AuthMe> {
  return apiFetch<AuthMe>("/auth/me");
}

export async function login(email: string, password: string): Promise<void> {
  const res = await apiFetch<{ access_token: string }>(`/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  localStorage.setItem("rag_auth_token", res.access_token);
}

export async function register(email: string, password: string): Promise<void> {
  const res = await apiFetch<{ access_token: string }>(`/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  localStorage.setItem("rag_auth_token", res.access_token);
}

export function logout() {
  localStorage.removeItem("rag_auth_token");
}
