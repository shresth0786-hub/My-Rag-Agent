"""Background job status endpoints (Roadmap: async upload queue)."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import get_current_user, owner_scope
from app.db.postgres import get_db_session
from app.db.roadmap_models import Job
from app.services.job_queue import get_job

router = APIRouter(prefix="/jobs", tags=["Jobs"])


class JobSummary(BaseModel):
    job_id: str
    status: str
    total_files: int
    done_files: int
    error_message: str | None = None
    results: dict | None = None


def _to_summary(job: Job) -> JobSummary:
    return JobSummary(
        job_id=str(job.id),
        status=job.status.value if hasattr(job.status, "value") else str(job.status),
        total_files=job.total_files,
        done_files=job.done_files,
        error_message=job.error_message,
        results=job.results,
    )


@router.get("", response_model=list[JobSummary])
async def list_jobs(limit: int = 20, user=Depends(get_current_user)):
    scope = owner_scope(user)
    async with get_db_session() as session:
        q = select(Job).order_by(Job.created_at.desc()).limit(min(limit, 100))
        if scope:
            q = q.where(Job.owner_email == scope)
        rows = (await session.execute(q)).scalars().all()
        return [_to_summary(j) for j in rows]


@router.get("/{job_id}", response_model=JobSummary)
async def job_status(job_id: str, user=Depends(get_current_user)):
    job = await get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    scope = owner_scope(user)
    if scope and job.owner_email and job.owner_email != scope:
        raise HTTPException(status_code=403, detail="Forbidden")
    return _to_summary(job)
