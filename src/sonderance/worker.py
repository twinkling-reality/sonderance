"""Stateless background DurableJob worker runtime with lease management, cooperative cancellation,
and deterministic built-in handlers for corpus seeding, econometric runs, extraction, task
prioritization, and 30-year archival edition export.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import signal
import socket
import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.config import Settings, get_settings
from sonderance.discovery.prioritization import scan_knowledge_gaps_and_prioritize_tasks
from sonderance.discovery.search import sync_fts5_knowledge_index
from sonderance.dynamics.causal import execute_analytical_run
from sonderance.dynamics.specs import AnalyticalSpec
from sonderance.ingestion import (
    BatchCollectionManifest,
    execute_batch_manifest,
    harmonize_dataset_via_crosswalk,
    ingest_extracted_candidates,
    load_bundled_manifest,
    load_foundational_public_domain_corpus,
    load_manifest_file,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import (
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
    init_postgres_search_if_postgresql,
)
from sonderance.kernel.ids import new_uuid7
from sonderance.kernel.jobs import (
    claim_next_job,
    complete_job,
    fail_job,
    renew_job_lease,
    update_job_progress,
)
from sonderance.kernel.models import DurableJob, Entity, SourceArtifact
from sonderance.understanding.archival_export import (
    DEFAULT_EDITION_LICENSE_URI,
    export_archival_edition,
    verify_archival_edition,
)

BUILTIN_JOB_TYPES: tuple[str, ...] = (
    "seed_curated_corpus",
    "analytical_run",
    "extract_source_candidates",
    "prioritize_research_tasks",
    "export_archival_edition",
    "ingest_batch_manifest",
    "harmonize_spatial_crosswalk",
)


class JobCancelledError(RuntimeError):
    """Raised cooperatively when `DurableJob.cancel_requested` is observed mid-execution."""


@dataclass(slots=True)
class JobExecutionContext(Mapping[str, Any]):
    """Execution context passed to `DurableJobWorker` handlers.

    Also implements `Mapping[str, Any]` delegating key lookups to `payload` so simple
    1-argument custom handlers accepting either `ctx` or `payload` work seamlessly.
    """

    job_id: uuid.UUID
    job_type: str
    payload: dict[str, Any]
    session: Session
    cas: ContentAddressedStore
    settings: Settings
    worker_id: str
    lease_seconds: int
    _cancel_probe: Callable[[], bool]

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.payload)

    def __len__(self) -> int:
        return len(self.payload)

    def is_cancel_requested(self) -> bool:
        """Check committed cancellation state without blocking active write transactions."""
        if self._cancel_probe():
            return True
        in_session_job = self.session.get(DurableJob, self.job_id)
        return bool(in_session_job is not None and in_session_job.cancel_requested)

    def check_cancelled(self) -> None:
        """Raise `JobCancelledError` immediately if cancellation has been requested."""
        if self.is_cancel_requested():
            raise JobCancelledError(f"Cancellation requested for job {self.job_id}")

    def renew_lease(self) -> DurableJob:
        """Check cooperative cancellation and extend `lease_expires_at` for this worker."""
        self.check_cancelled()
        job = renew_job_lease(
            self.session,
            job_id=self.job_id,
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
        )
        if job.status == "CANCELLED" or job.cancel_requested:
            raise JobCancelledError(f"Job {self.job_id} cancelled during lease renewal")
        return job

    def report_progress(self, progress_pct: float, message: str | None = None) -> DurableJob:
        """Report progress percentage/message and extend the active worker lease."""
        self.renew_lease()
        job = update_job_progress(
            self.session,
            job_id=self.job_id,
            progress_pct=progress_pct,
            message=message,
        )
        if job.status == "CANCELLED" or job.cancel_requested:
            raise JobCancelledError(f"Job {self.job_id} cancelled during progress update")
        return job


# ---------------------------------------------------------------------------
# BUILT-IN DETERMINISTIC JOB HANDLERS
# ---------------------------------------------------------------------------


def _handle_seed_curated_corpus(ctx: JobExecutionContext) -> dict[str, Any]:
    ctx.report_progress(10.0, "Loading foundational public-domain historical corpus")
    manifest = load_foundational_public_domain_corpus(ctx.session, ctx.cas)
    ctx.check_cancelled()
    ctx.report_progress(85.0, "Synchronizing lexical search index")
    fts_rows = sync_fts5_knowledge_index(ctx.session)
    return {
        "sources_count": len(manifest.sources_by_key),
        "entities_count": len(manifest.entities_by_key),
        "places_count": len(manifest.places_by_key),
        "assertions_count": len(manifest.assertions_by_key),
        "relationships_count": len(manifest.relationships),
        "skos_concepts_count": len(manifest.skos_concepts),
        "fts_indexed_count": fts_rows,
    }


def _handle_analytical_run(ctx: JobExecutionContext) -> dict[str, Any]:
    ctx.report_progress(10.0, "Validating declarative AnalyticalSpec")
    raw_spec = ctx.payload.get("spec") if isinstance(ctx.payload.get("spec"), dict) else ctx.payload
    spec = AnalyticalSpec.model_validate(raw_spec)
    ctx.check_cancelled()
    ctx.report_progress(40.0, f"Executing analytical estimator ({spec.method_config.method})")
    run = execute_analytical_run(ctx.session, ctx.cas, spec)
    ctx.check_cancelled()
    return {
        "run_id": str(run.id),
        "ark_id": run.ark_id,
        "dataset_id": str(run.dataset_id),
        "method_family": run.method_family,
        "epistemic_rung": run.epistemic_rung,
        "spec_sha256": run.spec_sha256,
        "canonical_sha256": run.canonical_sha256,
        "freshness_status": run.freshness_status,
    }


def _handle_extract_source_candidates(ctx: JobExecutionContext) -> dict[str, Any]:
    raw_source_id = ctx.payload.get("source_id")
    if not raw_source_id:
        raise ValueError("extract_source_candidates payload requires 'source_id'")
    source_uuid = uuid.UUID(str(raw_source_id))
    source = ctx.session.get(SourceArtifact, source_uuid)
    if source is None:
        raise KeyError(f"SourceArtifact {source_uuid} not found")

    subject_entity: Entity | None = None
    raw_subj_id = ctx.payload.get("subject_entity_id")
    if raw_subj_id:
        subj_uuid = uuid.UUID(str(raw_subj_id))
        subject_entity = ctx.session.get(Entity, subj_uuid)
        if subject_entity is None:
            raise KeyError(f"Subject Entity {subj_uuid} not found")

    ctx.report_progress(20.0, f"Extracting quarantined candidate claims from {source.ark_id}")
    batch = ingest_extracted_candidates(
        ctx.session,
        source,
        subject_entity=subject_entity,
        default_subject_label=ctx.payload.get("default_subject_label"),
        default_valid_edtf=ctx.payload.get("default_valid_edtf"),
        detect_relations=bool(ctx.payload.get("detect_relations", True)),
    )
    ctx.check_cancelled()
    return {
        "source_id": str(batch.source_id),
        "created_span_count": len(batch.evidence_spans),
        "created_assertion_count": len(batch.assertions),
        "detected_relation_count": len(batch.detected_relations),
        "assertion_ids": [str(a.id) for a in batch.assertions],
        "injection_detected": batch.security_scan.injection_detected,
    }


def _handle_prioritize_research_tasks(ctx: JobExecutionContext) -> dict[str, Any]:
    ctx.report_progress(15.0, "Scanning knowledge graph gaps and computing EPIG priorities")
    raw_weights = ctx.payload.get("scoring_weights")
    weights: Mapping[str, float] | None = (
        {str(k): float(v) for k, v in raw_weights.items()}
        if isinstance(raw_weights, Mapping)
        else None
    )
    persist = bool(ctx.payload.get("persist", True))
    tasks = scan_knowledge_gaps_and_prioritize_tasks(
        ctx.session,
        scoring_weights=weights,
        persist=persist,
        naan=ctx.settings.ark_naan,
        shoulder=ctx.settings.ark_shoulder,
    )
    ctx.check_cancelled()
    return {
        "task_count": len(tasks),
        "task_ids": [str(t.id) for t in tasks],
        "top_task_ark": tasks[0].ark_id if tasks else None,
        "top_priority_score": tasks[0].priority_score if tasks else None,
    }


def _handle_export_archival_edition(ctx: JobExecutionContext) -> dict[str, Any]:
    raw_dir = ctx.payload.get("edition_dir") or ctx.payload.get("output_dir")
    if not raw_dir:
        raise ValueError("export_archival_edition payload requires 'edition_dir' (or 'output_dir')")
    edition_dir = Path(str(raw_dir))
    edition_tag = ctx.payload.get("edition_tag") or ctx.settings.edition_tag
    title = ctx.payload.get("title")
    license_uri = str(ctx.payload.get("license_uri") or DEFAULT_EDITION_LICENSE_URI)

    ctx.report_progress(15.0, f"Exporting 30-year archival edition ({edition_tag})")
    manifest = export_archival_edition(
        ctx.session,
        ctx.cas,
        edition_dir,
        edition_tag=str(edition_tag),
        title=str(title) if title is not None else None,
        license_uri=license_uri,
    )
    ctx.check_cancelled()
    ctx.report_progress(85.0, "Verifying cryptographic SHA-256 manifest and zero-leakage rules")
    report = verify_archival_edition(edition_dir, raise_on_error=True)
    return {
        "edition_dir": manifest.edition_dir,
        "edition_tag": manifest.edition_tag,
        "manifest_sha256": manifest.manifest_sha256,
        "is_valid": report.is_valid,
        "verified_file_count": report.verified_file_count,
        "exported_source_count": manifest.exported_source_count,
        "exported_entity_count": manifest.exported_entity_count,
        "exported_assertion_count": manifest.exported_assertion_count,
        "exported_dataset_count": manifest.exported_dataset_count,
        "exported_run_count": manifest.exported_run_count,
        "exported_forecast_count": manifest.exported_forecast_count,
        "exported_snapshot_count": manifest.exported_snapshot_count,
    }


def _handle_ingest_batch_manifest(ctx: JobExecutionContext) -> dict[str, Any]:
    raw_bundled = ctx.payload.get("bundled_manifest")
    raw_path = ctx.payload.get("manifest_path")
    raw_manifest = ctx.payload.get("manifest")

    if isinstance(raw_bundled, str) and raw_bundled.strip():
        manifest = load_bundled_manifest(raw_bundled.strip())
    elif isinstance(raw_path, str) and raw_path.strip():
        manifest = load_manifest_file(Path(raw_path.strip()))
    elif isinstance(raw_manifest, Mapping):
        manifest = BatchCollectionManifest.model_validate(dict(raw_manifest))
    else:
        raise ValueError(
            "ingest_batch_manifest payload requires 'bundled_manifest', 'manifest_path', or 'manifest'"
        )

    resume = bool(ctx.payload.get("resume", True))
    dry_run = bool(ctx.payload.get("dry_run", False))
    ctx.report_progress(
        15.0,
        f"Executing declarative batch manifest ({manifest.manifest_slug}@{manifest.manifest_version})",
    )
    report = execute_batch_manifest(
        ctx.session,
        ctx.cas,
        manifest,
        resume=resume,
        dry_run=dry_run,
        allow_synthetic=ctx.settings.allow_synthetic_records,
    )
    ctx.check_cancelled()
    fts_indexed_count = 0
    if not dry_run:
        ctx.report_progress(85.0, "Synchronizing lexical search index after batch ingestion")
        fts_indexed_count = sync_fts5_knowledge_index(ctx.session)
    return {
        "manifest_slug": report.manifest_slug,
        "manifest_version": report.manifest_version,
        "manifest_sha256": report.manifest_sha256,
        "dry_run": report.dry_run,
        "total_items": report.total_items,
        "ingested_count": report.ingested_count,
        "skipped_idempotent_count": report.skipped_idempotent_count,
        "quarantined_count": report.quarantined_count,
        "quarantined_items": [
            {
                "item_key": q.item_key,
                "reason": q.reason,
                "matched_patterns": list(q.matched_patterns),
            }
            for q in report.quarantined_items
        ],
        "counts_by_kind": dict(report.counts_by_kind),
        "fts_indexed_count": fts_indexed_count,
    }


def _handle_harmonize_spatial_crosswalk(ctx: JobExecutionContext) -> dict[str, Any]:
    raw_ds_id = ctx.payload.get("dataset_id")
    raw_xw_id = ctx.payload.get("crosswalk_id")
    if not raw_ds_id or not raw_xw_id:
        raise ValueError(
            "harmonize_spatial_crosswalk payload requires 'dataset_id' and 'crosswalk_id'"
        )
    dataset_uuid = uuid.UUID(str(raw_ds_id))
    crosswalk_uuid = uuid.UUID(str(raw_xw_id))
    unit_col = str(ctx.payload.get("unit_col") or "unit_id")
    raw_time_col = ctx.payload.get("time_col")
    time_col = str(raw_time_col) if raw_time_col is not None else None
    ext_cols = [str(c) for c in (ctx.payload.get("extensive_count_cols") or ())]
    rate_cols = [str(c) for c in (ctx.payload.get("intensive_rate_cols") or ())]
    raw_pop_col = ctx.payload.get("population_col")
    pop_col = str(raw_pop_col) if raw_pop_col is not None else None
    raw_out_slug = ctx.payload.get("output_slug")
    out_slug = str(raw_out_slug) if raw_out_slug is not None else None
    out_ver = str(ctx.payload.get("output_version") or "harmonized.1")

    ctx.report_progress(20.0, f"Harmonizing dataset {dataset_uuid} across crosswalk {crosswalk_uuid}")
    res = harmonize_dataset_via_crosswalk(
        ctx.session,
        ctx.cas,
        dataset_id=dataset_uuid,
        crosswalk_id=crosswalk_uuid,
        unit_col=unit_col,
        time_col=time_col,
        extensive_count_cols=ext_cols,
        intensive_rate_cols=rate_cols,
        population_col=pop_col,
        output_slug=out_slug,
        output_version=out_ver,
    )
    ctx.check_cancelled()
    return {
        "harmonized_dataset_id": str(res.dataset.id),
        "harmonized_dataset_ark": res.dataset.ark_id,
        "slug": res.dataset.slug,
        "version": res.dataset.version,
        "parquet_sha256": res.dataset.parquet_sha256,
        "upstream_dataset_id": str(res.upstream_dataset_id),
        "crosswalk_id": str(res.crosswalk_id),
        "crosswalk_ark_id": res.crosswalk_ark_id,
        "source_units_matched": res.source_units_matched,
        "target_row_count": res.target_row_count,
        "upstream_extensive_totals": dict(res.upstream_extensive_totals),
        "harmonized_extensive_totals": dict(res.harmonized_extensive_totals),
        "mass_conservation_deltas": dict(res.mass_conservation_deltas),
    }


# ---------------------------------------------------------------------------
# WORKER RUNTIME
# ---------------------------------------------------------------------------


def _default_worker_id() -> str:
    host = socket.gethostname().split(".")[0] or "local"
    return f"worker-{host}-{os.getpid()}-{new_uuid7().hex[:8]}"


class DurableJobWorker:
    """Stateless background job worker executing `DurableJob` tasks with lease recovery."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        cas: ContentAddressedStore,
        *,
        settings: Settings | None = None,
        worker_id: str | None = None,
        lease_seconds: int = 300,
        job_types: Sequence[str] | None = None,
    ) -> None:
        if lease_seconds <= 0:
            raise ValueError(f"lease_seconds must be > 0, got {lease_seconds}")
        self._session_factory = session_factory
        self._cas = cas
        self._settings = settings or get_settings()
        self.worker_id = (worker_id or "").strip() or _default_worker_id()
        self.lease_seconds = lease_seconds
        self._job_types_filter: tuple[str, ...] | None = (
            tuple(job_types) if job_types is not None else None
        )
        self._stop_event = threading.Event()
        self._handlers: dict[str, Callable[..., Any]] = {}

        # Register built-in deterministic handlers
        self.register_handler("seed_curated_corpus", _handle_seed_curated_corpus)
        self.register_handler("analytical_run", _handle_analytical_run)
        self.register_handler("extract_source_candidates", _handle_extract_source_candidates)
        self.register_handler("prioritize_research_tasks", _handle_prioritize_research_tasks)
        self.register_handler("export_archival_edition", _handle_export_archival_edition)
        self.register_handler("ingest_batch_manifest", _handle_ingest_batch_manifest)
        self.register_handler("harmonize_spatial_crosswalk", _handle_harmonize_spatial_crosswalk)

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        worker_id: str | None = None,
        lease_seconds: int = 300,
        job_types: Sequence[str] | None = None,
        auto_create_schema: bool = True,
    ) -> DurableJobWorker:
        """Build a configured `DurableJobWorker` directly from runtime `Settings`."""
        cfg = settings or get_settings()
        engine = build_engine(cfg.database_url)
        if auto_create_schema:
            Base.metadata.create_all(engine)
            init_fts5_if_sqlite(engine)
            init_postgres_search_if_postgresql(engine)
        session_factory = build_session_factory(engine)
        cas = ContentAddressedStore(cfg.cas_dir)
        return cls(
            session_factory,
            cas,
            settings=cfg,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            job_types=job_types,
        )

    @property
    def registered_job_types(self) -> tuple[str, ...]:
        return tuple(self._handlers.keys())

    @property
    def stop_requested(self) -> bool:
        return self._stop_event.is_set()

    def request_stop(self) -> None:
        """Signal the worker loop to exit gracefully after completing any in-flight job."""
        self._stop_event.set()

    def register_handler(self, job_type: str, fn: Callable[..., Any]) -> None:
        """Register or override a deterministic handler for `job_type`."""
        cleaned = job_type.strip()
        if not cleaned:
            raise ValueError("job_type must be a non-empty string")
        if not callable(fn):
            raise TypeError(f"Handler for {cleaned!r} must be callable")
        self._handlers[cleaned] = fn

    def _probe_cancel_requested(self, job_id: uuid.UUID) -> bool:
        with self._session_factory() as probe_session:
            flag = probe_session.scalar(
                select(DurableJob.cancel_requested).where(DurableJob.id == job_id)
            )
            return bool(flag)

    def _invoke_handler(self, handler: Callable[..., Any], ctx: JobExecutionContext) -> dict[str, Any]:
        sig = inspect.signature(handler)
        positional_params = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        ]
        has_varargs = any(
            p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()
        )

        if has_varargs or len(positional_params) == 1:
            raw_out = handler(ctx)
        elif len(positional_params) == 0:
            raw_out = handler()
        elif len(positional_params) == 2:
            raw_out = handler(ctx.session, ctx.payload)
        elif len(positional_params) == 3:
            raw_out = handler(ctx.session, ctx.cas, ctx.payload)
        else:
            raw_out = handler(ctx.session, ctx.cas, ctx.payload, ctx.report_progress)

        if raw_out is None:
            return {"status": "ok"}
        if isinstance(raw_out, Mapping):
            return {str(k): v for k, v in raw_out.items()}
        return {"result": raw_out}

    def _mark_cancelled(self, job_id: uuid.UUID) -> DurableJob:
        with self._session_factory() as status_session:
            job = status_session.get(DurableJob, job_id)
            if job is None:
                raise KeyError(f"Job {job_id} not found")
            job.status = "CANCELLED"
            job.cancel_requested = True
            job.locked_by = None
            job.lease_expires_at = None
            job.updated_at = datetime.now(UTC)
            status_session.commit()
            status_session.refresh(job)
            return job

    def _mark_failed(self, job_id: uuid.UUID, error_message: str) -> DurableJob:
        with self._session_factory() as status_session:
            failed = fail_job(status_session, job_id=job_id, error_message=error_message)
            status_session.commit()
            status_session.refresh(failed)
            return failed

    def run_once(self) -> DurableJob | None:
        """Atomically claim and execute at most one eligible `DurableJob`."""
        claim_types: Sequence[str] | None = self._job_types_filter
        with self._session_factory() as claim_session:
            claimed = claim_next_job(
                claim_session,
                job_types=claim_types,
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
            )
            if claimed is None:
                return None
            job_id = claimed.id
            job_type = claimed.job_type
            payload = dict(claimed.payload_json or {})
            claim_session.commit()

        handler = self._handlers.get(job_type)
        if handler is None:
            return self._mark_failed(
                job_id,
                f"UnhandledJobTypeError: No handler registered for job_type={job_type!r}",
            )

        with self._session_factory() as work_session:
            ctx = JobExecutionContext(
                job_id=job_id,
                job_type=job_type,
                payload=payload,
                session=work_session,
                cas=self._cas,
                settings=self._settings,
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
                _cancel_probe=lambda: self._probe_cancel_requested(job_id),
            )
            try:
                ctx.check_cancelled()
                result = self._invoke_handler(handler, ctx)
                ctx.check_cancelled()
                completed = complete_job(work_session, job_id=job_id, result=result)
                work_session.commit()
                work_session.refresh(completed)
                return completed
            except JobCancelledError:
                work_session.rollback()
                return self._mark_cancelled(job_id)
            except Exception as exc:
                work_session.rollback()
                return self._mark_failed(job_id, f"{type(exc).__name__}: {exc}")

    def drain_queue(self, max_jobs: int = 100) -> int:
        """Execute queued/recoverable jobs sequentially until queue is empty or `max_jobs` reached."""
        if max_jobs < 0:
            raise ValueError(f"max_jobs must be >= 0, got {max_jobs}")
        processed = 0
        while processed < max_jobs and not self._stop_event.is_set():
            job = self.run_once()
            if job is None:
                break
            processed += 1
        return processed

    def run_forever(
        self,
        poll_interval_seconds: float = 1.0,
        *,
        install_signal_handlers: bool = True,
        max_cycles: int | None = None,
    ) -> int:
        """Continuously poll and execute `DurableJob` items with graceful SIGINT/SIGTERM stop."""
        if poll_interval_seconds <= 0.0:
            raise ValueError(f"poll_interval_seconds must be > 0, got {poll_interval_seconds}")

        self._stop_event.clear()
        prev_sigint: Any = None
        prev_sigterm: Any = None
        signals_installed = False

        def _handle_stop_signal(_signum: int, _frame: FrameType | None) -> None:
            self.request_stop()

        if install_signal_handlers and threading.current_thread() is threading.main_thread():
            prev_sigint = signal.getsignal(signal.SIGINT)
            prev_sigterm = signal.getsignal(signal.SIGTERM)
            signal.signal(signal.SIGINT, _handle_stop_signal)
            signal.signal(signal.SIGTERM, _handle_stop_signal)
            signals_installed = True

        processed = 0
        cycles = 0
        try:
            while not self._stop_event.is_set():
                if max_cycles is not None and cycles >= max_cycles:
                    break
                cycles += 1
                job = self.run_once()
                if job is not None:
                    processed += 1
                    continue
                self._stop_event.wait(timeout=poll_interval_seconds)
        finally:
            if signals_installed:
                signal.signal(signal.SIGINT, prev_sigint)
                signal.signal(signal.SIGTERM, prev_sigterm)

        return processed


def run_worker_cli(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for the Sonderance stateless `DurableJobWorker`."""
    parser = argparse.ArgumentParser(description="Run Sonderance stateless DurableJob worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Claim and execute at most one eligible job and exit",
    )
    parser.add_argument(
        "--drain",
        action="store_true",
        help="Drain queued jobs up to --max-jobs and exit",
    )
    parser.add_argument(
        "--max-jobs",
        type=int,
        default=100,
        help="Maximum jobs to process when --drain is specified (default: 100)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="Idle poll interval in seconds for continuous worker mode (default: 1.0)",
    )
    parser.add_argument(
        "--lease-seconds",
        type=int,
        default=300,
        help="Worker lease duration in seconds per job claim/renewal (default: 300)",
    )
    parser.add_argument(
        "--worker-id",
        default=None,
        help="Explicit worker identifier for job lease tracking",
    )
    parser.add_argument(
        "--job-types",
        default=None,
        help="Optional comma-separated subset of job_type names to process",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    selected_types: list[str] | None = None
    if args.job_types:
        selected_types = [t.strip() for t in str(args.job_types).split(",") if t.strip()]

    worker = DurableJobWorker.from_settings(
        worker_id=args.worker_id,
        lease_seconds=args.lease_seconds,
        job_types=selected_types,
        auto_create_schema=True,
    )

    if args.once:
        job = worker.run_once()
        print(
            json.dumps(
                {
                    "mode": "once",
                    "worker_id": worker.worker_id,
                    "processed": 1 if job is not None else 0,
                    "job_id": str(job.id) if job is not None else None,
                    "status": job.status if job is not None else None,
                },
                indent=2,
            )
        )
        return 0

    if args.drain:
        count = worker.drain_queue(max_jobs=args.max_jobs)
        print(
            json.dumps(
                {
                    "mode": "drain",
                    "worker_id": worker.worker_id,
                    "processed": count,
                },
                indent=2,
            )
        )
        return 0

    count = worker.run_forever(poll_interval_seconds=args.poll_interval)
    print(
        json.dumps(
            {
                "mode": "forever",
                "worker_id": worker.worker_id,
                "processed": count,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run_worker_cli())
