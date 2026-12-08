"""Transactional DB-backed durable job queue supporting deduplication, leases, progress, and cancellation."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from sonderance.kernel.models import DurableJob


def enqueue_job(
    session: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    dedup_key: str | None = None,
    max_attempts: int = 3,
) -> DurableJob:
    """Enqueue an asynchronous job idempotently by `dedup_key`."""
    if max_attempts < 1:
        raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")

    if dedup_key is not None:
        existing = session.scalar(select(DurableJob).where(DurableJob.dedup_key == dedup_key))
        if existing is not None and existing.status in {"QUEUED", "RUNNING", "COMPLETED"}:
            return existing
        if existing is not None:
            # Re-queue previously failed/cancelled job with same dedup_key
            existing.status = "QUEUED"
            existing.payload_json = payload
            existing.progress_pct = 0.0
            existing.progress_message = None
            existing.error_message = None
            existing.cancel_requested = False
            existing.attempts = 0
            existing.max_attempts = max_attempts
            existing.locked_by = None
            existing.lease_expires_at = None
            existing.updated_at = datetime.now(UTC)
            session.flush()
            return existing

    job = DurableJob(
        job_type=job_type,
        dedup_key=dedup_key,
        payload_json=payload,
        status="QUEUED",
        progress_pct=0.0,
        max_attempts=max_attempts,
    )
    session.add(job)
    session.flush()
    return job


def _build_claimable_predicate(
    *,
    now: datetime,
    job_types: Sequence[str] | None,
) -> Any:
    eligible_state = or_(
        DurableJob.status == "QUEUED",
        and_(
            DurableJob.status == "RUNNING",
            DurableJob.lease_expires_at.is_not(None),
            DurableJob.lease_expires_at < now,
        ),
    )
    clauses: list[Any] = [
        DurableJob.cancel_requested.is_(False),
        DurableJob.attempts < DurableJob.max_attempts,
        eligible_state,
    ]
    if job_types:
        clauses.append(DurableJob.job_type.in_(list(job_types)))
    return and_(*clauses)


def claim_next_job(
    session: Session,
    *,
    job_types: Sequence[str] | None = None,
    worker_id: str = "worker-default",
    lease_seconds: int = 300,
) -> DurableJob | None:
    """Atomically claim the oldest eligible QUEUED job or stale-lease RUNNING job."""
    if lease_seconds <= 0:
        raise ValueError(f"lease_seconds must be > 0, got {lease_seconds}")
    if not worker_id or not worker_id.strip():
        raise ValueError("worker_id must be a non-empty string")

    now = datetime.now(UTC)
    lease_until = now + timedelta(seconds=lease_seconds)
    dialect_name = session.get_bind().dialect.name
    claim_predicate = _build_claimable_predicate(now=now, job_types=job_types)

    if dialect_name == "postgresql":
        stmt = (
            select(DurableJob)
            .where(claim_predicate)
            .order_by(DurableJob.created_at.asc(), DurableJob.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = session.scalar(stmt)
        if job is None:
            return None
        job.status = "RUNNING"
        job.attempts += 1
        job.locked_by = worker_id
        job.lease_expires_at = lease_until
        job.updated_at = now
        session.flush()
        return job

    # SQLite and portable dialects: single atomic write-locked UPDATE ... RETURNING id
    # acquires SQLite RESERVED write lock immediately without stale read-snapshot races.
    session.flush()
    candidate_subq = (
        select(DurableJob.id)
        .where(claim_predicate)
        .order_by(DurableJob.created_at.asc(), DurableJob.id.asc())
        .limit(1)
        .scalar_subquery()
    )
    upd_stmt = (
        update(DurableJob)
        .where(DurableJob.id == candidate_subq, claim_predicate)
        .values(
            status="RUNNING",
            attempts=DurableJob.attempts + 1,
            locked_by=worker_id,
            lease_expires_at=lease_until,
            updated_at=now,
        )
        .returning(DurableJob.id)
    )
    claimed_id = session.scalar(upd_stmt)
    if claimed_id is None:
        return None
    return session.get(DurableJob, claimed_id, populate_existing=True)


def renew_job_lease(
    session: Session,
    *,
    job_id: uuid.UUID,
    worker_id: str,
    lease_seconds: int = 300,
) -> DurableJob:
    """Extend `lease_expires_at` for an actively running job owned by `worker_id`."""
    if lease_seconds <= 0:
        raise ValueError(f"lease_seconds must be > 0, got {lease_seconds}")
    if not worker_id or not worker_id.strip():
        raise ValueError("worker_id must be a non-empty string")

    job = session.get(DurableJob, job_id)
    if job is None:
        raise KeyError(f"Job {job_id} not found")

    now = datetime.now(UTC)
    if job.cancel_requested:
        job.status = "CANCELLED"
        job.locked_by = None
        job.lease_expires_at = None
        job.updated_at = now
        session.flush()
        return job

    if job.status != "RUNNING":
        raise ValueError(f"Cannot renew lease for job {job_id} in status {job.status!r}")
    if job.locked_by is not None and job.locked_by != worker_id:
        raise ValueError(
            f"Cannot renew lease for job {job_id}: locked by {job.locked_by!r}, not {worker_id!r}"
        )

    job.locked_by = worker_id
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.updated_at = now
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
        job.locked_by = None
        job.lease_expires_at = None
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
    job.lease_expires_at = None
    if job.status == "QUEUED":
        job.status = "CANCELLED"
        job.locked_by = None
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
    job.locked_by = None
    job.lease_expires_at = None
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job


def fail_job(session: Session, *, job_id: uuid.UUID, error_message: str) -> DurableJob:
    job = session.get(DurableJob, job_id)
    if job is None:
        raise KeyError(f"Job {job_id} not found")
    job.status = "FAILED"
    job.error_message = error_message
    job.locked_by = None
    job.lease_expires_at = None
    job.updated_at = datetime.now(UTC)
    session.flush()
    return job
