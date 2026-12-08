"""Transactional DB-backed durable job queue supporting deduplication, progress, and cancellation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.models import DurableJob


def enqueue_job(
    session: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    dedup_key: str | None = None,
) -> DurableJob:
    """Enqueue an asynchronous job idempotently by `dedup_key`."""
    if dedup_key is not None:
        existing = session.scalar(select(DurableJob).where(DurableJob.dedup_key == dedup_key))
        if existing is not None and existing.status in {"QUEUED", "RUNNING", "COMPLETED"}:
            return existing
        if existing is not None:
            # Re-queue previously failed/cancelled job with same dedup_key
            existing.status = "QUEUED"
            existing.payload_json = payload
            existing.progress_pct = 0.0
            existing.error_message = None
            existing.cancel_requested = False
            existing.updated_at = datetime.now(UTC)
            session.flush()
            return existing

    job = DurableJob(
        job_type=job_type,
        dedup_key=dedup_key,
        payload_json=payload,
        status="QUEUED",
        progress_pct=0.0,
    )
    session.add(job)
    session.flush()
    return job


def claim_next_job(session: Session, *, job_types: list[str] | None = None) -> DurableJob | None:
    """Claim the oldest QUEUED job for execution."""
    stmt = select(DurableJob).where(DurableJob.status == "QUEUED")
    if job_types:
        stmt = stmt.where(DurableJob.job_type.in_(job_types))
    stmt = stmt.order_by(DurableJob.created_at.asc()).limit(1)
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    job = session.scalar(stmt)
    if job is None:
        return None
    if job.cancel_requested:
        job.status = "CANCELLED"
        job.updated_at = datetime.now(UTC)
        session.flush()
        return None

    job.status = "RUNNING"
    job.attempts += 1
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job


def update_job_progress(
    session: Session, *, job_id: uuid.UUID, progress_pct: float, message: str | None = None
) -> DurableJob:
    job = session.get(DurableJob, job_id)
    if job is None:
        raise KeyError(f"Job {job_id} not found")
    if job.cancel_requested:
        job.status = "CANCELLED"
    else:
        job.progress_pct = max(0.0, min(100.0, progress_pct))
        if message is not None:
            job.progress_message = message
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job


def request_job_cancellation(session: Session, *, job_id: uuid.UUID) -> DurableJob:
    job = session.get(DurableJob, job_id)
    if job is None:
        raise KeyError(f"Job {job_id} not found")
    job.cancel_requested = True
    if job.status == "QUEUED":
        job.status = "CANCELLED"
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job


def complete_job(
    session: Session, *, job_id: uuid.UUID, result: dict[str, Any]
) -> DurableJob:
    job = session.get(DurableJob, job_id)
    if job is None:
        raise KeyError(f"Job {job_id} not found")
    job.status = "COMPLETED"
    job.progress_pct = 100.0
    job.result_json = result
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job


def fail_job(session: Session, *, job_id: uuid.UUID, error_message: str) -> DurableJob:
    job = session.get(DurableJob, job_id)
    if job is None:
        raise KeyError(f"Job {job_id} not found")
    job.status = "FAILED"
    job.error_message = error_message
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job
