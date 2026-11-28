"""Observability endpoints (Roadmap): JSON stats + Prometheus metrics."""

from fastapi import APIRouter, Depends, Response

from app.api.deps import require_role
from app.db.roadmap_models import UserRole
from app.services.app_metrics import app_metrics
from app.services.metrics import metrics as embedding_metrics

router = APIRouter(tags=["Observability"])


@router.get("/stats", summary="JSON observability snapshot for dashboards")
async def stats():
    from app.services.health_service import get_health

    health = await get_health()
    return {
        **app_metrics.snapshot(),
        "embeddings": embedding_metrics.get_stats(),
        "health": health.model_dump(),
    }


@router.get(
    "/metrics",
    summary="Prometheus metrics",
    response_class=Response,
)
async def prometheus_metrics(
    _admin=Depends(require_role(UserRole.ADMIN)),
):
    body = app_metrics.prometheus()
    emb = embedding_metrics.get_stats()
    extra = [
        "# HELP rag_embedding_retries_total Embedding retry events",
        "# TYPE rag_embedding_retries_total counter",
        f"rag_embedding_retries_total {emb['cumulative_retries']}",
    ]
    return Response(
        content=body + "\n".join(extra) + "\n", media_type="text/plain; version=0.0.4"
    )
