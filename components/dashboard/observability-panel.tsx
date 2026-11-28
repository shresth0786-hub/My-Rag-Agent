"use client";

import { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getStats, type StatsSnapshot } from "@/lib/api/observability";

export function ObservabilityPanel() {
  const [stats, setStats] = useState<StatsSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getStats()
      .then((s) => alive && setStats(s))
      .catch((e) => alive && setError(e?.message ?? "stats unavailable"));
    const id = setInterval(() => {
      getStats()
        .then((s) => alive && setStats(s))
        .catch(() => {});
    }, 15000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Observability — queries, cache, jobs</CardTitle>
      </CardHeader>
      <CardContent>
        {error && !stats ? (
          <p className="text-sm text-red-500">{error}</p>
        ) : !stats ? (
          <p className="text-sm text-muted-foreground">Loading metrics…</p>
        ) : (
          <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
            <div>
              <p className="text-muted-foreground">Queries</p>
              <p className="text-2xl font-semibold">{stats.queries_total}</p>
            </div>
            <div>
              <p className="text-muted-foreground">Cache hit rate</p>
              <p className="text-2xl font-semibold">
                {(stats.cache_hit_rate * 100).toFixed(0)}%
              </p>
              <p className="text-xs text-muted-foreground">
                {stats.cache_hits} hits / {stats.cache_misses} misses
              </p>
            </div>
            <div>
              <p className="text-muted-foreground">Avg latency</p>
              <p className="text-2xl font-semibold">{stats.avg_query_latency_ms}ms</p>
            </div>
            <div>
              <p className="text-muted-foreground">Jobs</p>
              <p className="text-2xl font-semibold">{stats.jobs_total}</p>
              <p className="text-xs text-muted-foreground">
                {stats.jobs_completed} done / {stats.jobs_failed} failed
              </p>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
