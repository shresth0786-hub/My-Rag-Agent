"""
Application-level metrics singleton (Roadmap: observability).

Tracks query / upload / cache counters + latency. Exposed as JSON at
GET /stats and Prometheus text at GET /metrics.
"""

import threading
import time


class AppMetrics:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._init()
            return cls._instance

    def _init(self):
        self._mu = threading.Lock()
        self.queries_total = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.uploads_total = 0
        self.uploads_files = 0
        self.jobs_total = 0
        self.jobs_completed = 0
        self.jobs_failed = 0
        self.query_latency_ms_total = 0.0

    # ── recorders ──
    def record_query(self, latency_ms: float, cached: bool) -> None:
        with self._mu:
            self.queries_total += 1
            self.query_latency_ms_total += latency_ms
            if cached:
                self.cache_hits += 1
            else:
                self.cache_misses += 1

    def record_upload(self, files: int, background: bool) -> None:
        with self._mu:
            self.uploads_total += 1
            self.uploads_files += files
            if background:
                self.jobs_total += 1

    def record_job_done(self, ok: bool) -> None:
        with self._mu:
            if ok:
                self.jobs_completed += 1
            else:
                self.jobs_failed += 1

    # ── readers ──
    def snapshot(self) -> dict:
        with self._mu:
            avg = (
                self.query_latency_ms_total / self.queries_total
                if self.queries_total
                else 0.0
            )
            total_cache = self.cache_hits + self.cache_misses
            return {
                "queries_total": self.queries_total,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "cache_hit_rate": round(self.cache_hits / total_cache, 3)
                if total_cache
                else 0.0,
                "avg_query_latency_ms": round(avg, 2),
                "uploads_total": self.uploads_total,
                "uploads_files": self.uploads_files,
                "jobs_total": self.jobs_total,
                "jobs_completed": self.jobs_completed,
                "jobs_failed": self.jobs_failed,
            }

    def prometheus(self) -> str:
        s = self.snapshot()
        lines = [
            "# HELP rag_queries_total Total RAG queries served",
            "# TYPE rag_queries_total counter",
            f"rag_queries_total {s['queries_total']}",
            "# HELP rag_cache_hits_total Query cache hits",
            "# TYPE rag_cache_hits_total counter",
            f"rag_cache_hits_total {s['cache_hits']}",
            "# HELP rag_cache_misses_total Query cache misses",
            "# TYPE rag_cache_misses_total counter",
            f"rag_cache_misses_total {s['cache_misses']}",
            "# HELP rag_uploads_total Total upload requests",
            "# TYPE rag_uploads_total counter",
            f"rag_uploads_total {s['uploads_total']}",
            "# HELP rag_jobs_total Total background jobs",
            "# TYPE rag_jobs_total counter",
            f"rag_jobs_total {s['jobs_total']}",
            "# HELP rag_jobs_failed_total Failed background jobs",
            "# TYPE rag_jobs_failed_total counter",
            f"rag_jobs_failed_total {s['jobs_failed']}",
        ]
        return "\n".join(lines) + "\n"


app_metrics = AppMetrics()
