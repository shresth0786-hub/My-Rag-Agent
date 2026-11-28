"""
In-process async upload queue (Roadmap: background workers + async upload).

Design (no extra infra required):
- POST /upload stages file bytes to JOB_STAGING_DIR/{job_id}/ and creates a
  `jobs` row with status=queued.
- An asyncio.Queue holds pending job_ids; N worker tasks (JOB_WORKERS,
  default 2) started in the app lifespan consume it.
- Workers run the existing `_process_single_file` pipeline per file,
  update done_files/results incrementally, then mark completed/failed.

If the process restarts, leftover `queued/running` jobs are re-queued on
startup (see `requeue_incomplete_jobs` called from lifespan).
"""

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update

from app.config import get_settings
from app.db.postgres import get_db_session
from app.db.roadmap_models import Job, JobStatus
from app.utils.logging import get_logger

logger = get_logger(__name__)

_queue: asyncio.Queue[str] = asyncio.Queue()
_worker_tasks: list[asyncio.Task] = []
_started = False


def staging_dir(job_id: str) -> Path:
    return Path(get_settings().JOB_STAGING_DIR) / job_id


async def enqueue_job(job_id: str) -> None:
    await _queue.put(job_id)


async def create_job(total_files: int, owner_email: str | None) -> Job:
    async with get_db_session() as session:
        job = Job(
            id=uuid.uuid4(),
            job_type="ingest",
            status=JobStatus.QUEUED,
            total_files=total_files,
            done_files=0,
            results={"documents": []},
            owner_email=owner_email,
        )
        session.add(job)
        await session.flush()
        await session.refresh(job)
        job_id = str(job.id)
    await enqueue_job(job_id)
    async with get_db_session() as session:
        return await session.scalar(select(Job).where(Job.id == job_id))


async def get_job(job_id: str):
    try:
        jid = uuid.UUID(job_id)
    except ValueError:
        return None
    async with get_db_session() as session:
        return await session.scalar(select(Job).where(Job.id == jid))


async def _set_job(job_id: str, **fields) -> None:
    fields["updated_at"] = datetime.now(tz=timezone.utc)
    async with get_db_session() as session:
        await session.execute(update(Job).where(Job.id == uuid.UUID(job_id)).values(**fields))


async def _run_job(job_id: str) -> None:
    from app.services.app_metrics import app_metrics

    await _set_job(job_id, status=JobStatus.RUNNING)
    sdir = staging_dir(job_id)
    files = sorted(sdir.glob("*")) if sdir.exists() else []
    logger.info("Worker picked up job=%s files=%d", job_id, len(files))
    try:
        from app.services.document_service import _process_single_file

        settings = get_settings()
        docs: list[dict] = []
        done = 0
        for fp in files:
            if not fp.is_file():
                continue
            content = fp.read_bytes()
            result = await _process_single_file(fp.name, content, settings)
            docs.append(result.model_dump(mode="json"))
            done += 1
            await _set_job(job_id, done_files=done, results={"documents": docs})
        # aggregate like UploadResponse
        succeeded = sum(1 for d in docs if d.get("status") == "completed")
        failed = sum(1 for d in docs if d.get("status") == "failed")
        await _set_job(
            job_id,
            status=JobStatus.COMPLETED,
            done_files=done,
            results={"total": len(docs), "succeeded": succeeded, "failed": failed, "documents": docs},
        )
        app_metrics.record_job_done(True)
        logger.info("Job %s completed: %d ok / %d total", job_id, succeeded, len(docs))
    except Exception as exc:  # pragma: no cover
        logger.exception("Job %s failed: %s", job_id, exc)
        await _set_job(job_id, status=JobStatus.FAILED, error_message=str(exc)[:2000])
        app_metrics.record_job_done(False)
    finally:
        # best-effort cleanup of staged bytes
        try:
            for fp in sdir.glob("*"):
                fp.unlink(missing_ok=True)
            sdir.rmdir()
        except Exception:
            pass


async def _worker_loop(worker_id: int) -> None:
    logger.info("Job worker %d started", worker_id)
    while True:
        job_id = await _queue.get()
        try:
            await _run_job(job_id)
        except Exception as exc:  # pragma: no cover
            logger.exception("Worker %d error on job %s: %s", worker_id, job_id, exc)
        finally:
            _queue.task_done()


async def start_workers() -> None:
    global _started
    if _started:
        return
    n = max(1, get_settings().JOB_WORKERS)
    for i in range(n):
        _worker_tasks.append(asyncio.create_task(_worker_loop(i)))
    _started = True
    await requeue_incomplete_jobs()
    logger.info("Started %d job worker(s)", n)


async def stop_workers() -> None:
    for t in _worker_tasks:
        t.cancel()
    if _worker_tasks:
        await asyncio.gather(*_worker_tasks, return_exceptions=True)
    _worker_tasks.clear()


async def requeue_incomplete_jobs() -> int:
    """Re-queue jobs left queued/running by a previous crash. Returns count."""
    async with get_db_session() as session:
        rows = (
            await session.execute(
                select(Job.id).where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
            )
        ).all()
    count = 0
    for (jid,) in rows:
        await _queue.put(str(jid))
        count += 1
    if count:
        logger.info("Re-queued %d incomplete job(s)", count)
    return count
