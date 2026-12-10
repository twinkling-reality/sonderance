"""Production observability primitives for Sonderance FastAPI v1:
- Thread-safe Prometheus text exposition `0.0.4` `MetricsRegistry` with bounded path cardinality
- `ObservabilityMiddleware` with `X-Request-ID` propagation and secret-free structured JSON access logs
- Deep readiness probe (`run_deep_readiness_check`) verifying SQLite/PostgreSQL connectivity,
  `alembic_version` schema revision state, and atomic CAS directory writability.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import text
from sqlalchemy.engine import Engine
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from sonderance.api.security import resolve_client_ip
from sonderance.config import Settings
from sonderance.kernel.cas import ContentAddressedStore

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

DEFAULT_LATENCY_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

_MULTI_SLASH_RE = re.compile(r"/+")
_UUID_SEGMENT_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_HEX_DIGEST_SEGMENT_RE = re.compile(r"^[0-9a-fA-F]{32,}$")
_INT_SEGMENT_RE = re.compile(r"^[0-9]+$")
_TEMPLATE_PARAM_RE = re.compile(r"^\{[^/]+\}$")
_STEWARD_REVOKE_RE = re.compile(r"^(/api/v1/community/stewards/)([^/]+)(/revoke)$")


def normalize_path_label(path: str) -> str:
    """Normalize dynamic path segments so Prometheus metric label cardinality stays bounded.

    - Any `/ark:/...` path collapses to `/ark:/{ark}`
    - UUIDs, long hex digests, integer IDs, and route template placeholders collapse to `{id}`
    - `/api/v1/community/stewards/<actor_id>/revoke` collapses to `/api/v1/community/stewards/{id}/revoke`
    """
    cleaned = _MULTI_SLASH_RE.sub("/", path.strip() or "/")
    if not cleaned.startswith("/"):
        cleaned = f"/{cleaned}"
    cleaned = cleaned.rstrip("/") or "/"

    if cleaned == "/ark:" or cleaned.startswith("/ark:/"):
        return "/ark:/{ark}"

    steward_revoke_match = _STEWARD_REVOKE_RE.match(cleaned)
    if steward_revoke_match is not None:
        return f"{steward_revoke_match.group(1)}{{id}}{steward_revoke_match.group(3)}"

    if cleaned == "/":
        return "/"

    normalized_segments: list[str] = []
    for segment in cleaned.lstrip("/").split("/"):
        if (
            _UUID_SEGMENT_RE.match(segment)
            or _HEX_DIGEST_SEGMENT_RE.match(segment)
            or _INT_SEGMENT_RE.match(segment)
            or (_TEMPLATE_PARAM_RE.match(segment) and segment != "{ark}")
        ):
            normalized_segments.append("{id}")
        else:
            normalized_segments.append(segment)

    return "/" + "/".join(normalized_segments)


def _escape_prom_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_prom_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    pairs = ",".join(f'{k}="{_escape_prom_label_value(v)}"' for k, v in labels)
    return "{" + pairs + "}"


@dataclass(slots=True)
class _HistogramSeries:
    bucket_counts: list[int]
    total_sum: float = 0.0
    total_count: int = 0


class MetricsRegistry:
    """Thread-safe in-process Prometheus exposition text `0.0.4` metrics registry."""

    def __init__(self, *, latency_buckets: tuple[float, ...] = DEFAULT_LATENCY_BUCKETS) -> None:
        sorted_buckets = tuple(sorted(float(b) for b in latency_buckets))
        if not sorted_buckets or sorted_buckets[0] <= 0:
            raise ValueError("latency_buckets must be non-empty positive floats.")
        self._buckets: tuple[float, ...] = sorted_buckets
        self._lock = threading.Lock()
        self._request_counts: dict[tuple[str, str, str], int] = {}
        self._request_histograms: dict[tuple[str, str], _HistogramSeries] = {}
        self._auth_rejections: dict[tuple[str, str], int] = {}
        self._rate_limit_rejections: dict[str, int] = {}
        self._llm_planner_calls: dict[tuple[str, str, str], int] = {}
        self._llm_planner_histograms: dict[tuple[str, str], _HistogramSeries] = {}
        self._llm_planner_rejections: dict[tuple[str, str, str], int] = {}

    @staticmethod
    def normalize_path_label(path: str) -> str:
        """Normalize dynamic path segments for bounded Prometheus label cardinality."""
        return normalize_path_label(path)

    def record_request(
        self,
        method: str,
        route_template: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        """Record an HTTP request count and duration observation."""
        norm_method = method.strip().upper() or "UNKNOWN"
        norm_route = normalize_path_label(route_template)
        norm_status = str(int(status_code))
        duration = max(0.0, float(duration_seconds))

        req_key = (norm_method, norm_route, norm_status)
        hist_key = (norm_method, norm_route)

        with self._lock:
            self._request_counts[req_key] = self._request_counts.get(req_key, 0) + 1
            series = self._request_histograms.get(hist_key)
            if series is None:
                series = _HistogramSeries(bucket_counts=[0] * len(self._buckets))
                self._request_histograms[hist_key] = series
            series.total_count += 1
            series.total_sum += duration
            for idx, upper_bound in enumerate(self._buckets):
                if duration <= upper_bound:
                    series.bucket_counts[idx] += 1

    def record_auth_rejection(self, status_code: int, reason: str) -> None:
        """Record an authentication or authorization rejection."""
        key = (str(int(status_code)), reason.strip() or "UNKNOWN")
        with self._lock:
            self._auth_rejections[key] = self._auth_rejections.get(key, 0) + 1

    def record_rate_limit_rejection(self, bucket: str) -> None:
        """Record a sliding-window rate-limit rejection by bucket."""
        clean_bucket = bucket.strip() or "unknown"
        with self._lock:
            self._rate_limit_rejections[clean_bucket] = (
                self._rate_limit_rejections.get(clean_bucket, 0) + 1
            )

    def record_llm_planner_call(
        self,
        *,
        provider: str,
        model: str,
        outcome: str,
        duration_seconds: float,
    ) -> None:
        """Record an LLM planner invocation outcome (`verified`, `fallback`, `failed`) and latency."""
        clean_provider = provider.strip() or "unknown"
        clean_model = model.strip() or "unknown"
        clean_outcome = outcome.strip() or "unknown"
        duration = max(0.0, float(duration_seconds))
        call_key = (clean_provider, clean_model, clean_outcome)
        hist_key = (clean_provider, clean_model)
        with self._lock:
            self._llm_planner_calls[call_key] = self._llm_planner_calls.get(call_key, 0) + 1
            series = self._llm_planner_histograms.get(hist_key)
            if series is None:
                series = _HistogramSeries(bucket_counts=[0] * len(self._buckets))
                self._llm_planner_histograms[hist_key] = series
            series.total_count += 1
            series.total_sum += duration
            for idx, upper_bound in enumerate(self._buckets):
                if duration <= upper_bound:
                    series.bucket_counts[idx] += 1

    def record_llm_planner_rejection(
        self,
        *,
        provider: str,
        stage: str,
        reason: str,
    ) -> None:
        """Record a structured validation/security rejection reason from an LLM planner attempt."""
        key = (
            provider.strip() or "unknown",
            stage.strip() or "unknown",
            reason.strip() or "unknown",
        )
        with self._lock:
            self._llm_planner_rejections[key] = self._llm_planner_rejections.get(key, 0) + 1

    def get_llm_planner_summary(self) -> dict[str, Any]:
        """Return a thread-safe snapshot of LLM planner call counts, fallback rate, and rejection reasons."""
        with self._lock:
            calls = dict(self._llm_planner_calls)
            rejections = dict(self._llm_planner_rejections)
        total = sum(calls.values())
        fallbacks = sum(cnt for (_p, _m, out), cnt in calls.items() if out == "fallback")
        verified = sum(cnt for (_p, _m, out), cnt in calls.items() if out == "verified")
        failed = sum(cnt for (_p, _m, out), cnt in calls.items() if out == "failed")
        by_reason: dict[str, int] = {}
        for (_p, _s, reason), cnt in rejections.items():
            by_reason[reason] = by_reason.get(reason, 0) + cnt
        return {
            "total_calls": total,
            "verified_calls": verified,
            "fallback_calls": fallbacks,
            "failed_calls": failed,
            "fallback_rate": (fallbacks / total) if total > 0 else 0.0,
            "rejections_by_reason": by_reason,
        }

    def render_prometheus_text(self) -> str:
        """Render all collected metrics in valid Prometheus text exposition `0.0.4` format."""
        with self._lock:
            req_counts = sorted(self._request_counts.items())
            histograms = [
                (
                    k,
                    list(v.bucket_counts),
                    v.total_sum,
                    v.total_count,
                )
                for k, v in sorted(self._request_histograms.items())
            ]
            auth_rejections = sorted(self._auth_rejections.items())
            rate_rejections = sorted(self._rate_limit_rejections.items())
            llm_calls = sorted(self._llm_planner_calls.items())
            llm_histograms = [
                (
                    k,
                    list(v.bucket_counts),
                    v.total_sum,
                    v.total_count,
                )
                for k, v in sorted(self._llm_planner_histograms.items())
            ]
            llm_rejections = sorted(self._llm_planner_rejections.items())

        lines: list[str] = [
            "# HELP sonderance_http_requests_total Total HTTP requests handled by Sonderance API.",
            "# TYPE sonderance_http_requests_total counter",
        ]
        for (method, route, status), count in req_counts:
            lbls = _format_prom_labels((("method", method), ("route", route), ("status", status)))
            lines.append(f"sonderance_http_requests_total{lbls} {count}")

        lines.extend(
            [
                "# HELP sonderance_http_request_duration_seconds HTTP request latency histogram in seconds.",
                "# TYPE sonderance_http_request_duration_seconds histogram",
            ]
        )
        for (method, route), bucket_counts, total_sum, total_count in histograms:
            for upper_bound, bucket_count in zip(self._buckets, bucket_counts, strict=True):
                lbls = _format_prom_labels(
                    (("method", method), ("route", route), ("le", str(upper_bound)))
                )
                lines.append(f"sonderance_http_request_duration_seconds_bucket{lbls} {bucket_count}")
            inf_lbls = _format_prom_labels((("method", method), ("route", route), ("le", "+Inf")))
            lines.append(f"sonderance_http_request_duration_seconds_bucket{inf_lbls} {total_count}")
            base_lbls = _format_prom_labels((("method", method), ("route", route)))
            lines.append(f"sonderance_http_request_duration_seconds_sum{base_lbls} {total_sum:.6f}")
            lines.append(f"sonderance_http_request_duration_seconds_count{base_lbls} {total_count}")

        lines.extend(
            [
                "# HELP sonderance_auth_rejections_total Total authentication and RBAC authorization rejections.",
                "# TYPE sonderance_auth_rejections_total counter",
            ]
        )
        for (status, reason), count in auth_rejections:
            lbls = _format_prom_labels((("status", status), ("reason", reason)))
            lines.append(f"sonderance_auth_rejections_total{lbls} {count}")

        lines.extend(
            [
                "# HELP sonderance_rate_limit_rejections_total Total requests rejected by sliding-window rate limits.",
                "# TYPE sonderance_rate_limit_rejections_total counter",
            ]
        )
        for bucket, count in rate_rejections:
            lbls = _format_prom_labels((("bucket", bucket),))
            lines.append(f"sonderance_rate_limit_rejections_total{lbls} {count}")

        lines.extend(
            [
                "# HELP sonderance_llm_planner_calls_total Total Ring-2 LLM planner invocations by outcome.",
                "# TYPE sonderance_llm_planner_calls_total counter",
            ]
        )
        for (provider, model, outcome), count in llm_calls:
            lbls = _format_prom_labels(
                (("provider", provider), ("model", model), ("outcome", outcome))
            )
            lines.append(f"sonderance_llm_planner_calls_total{lbls} {count}")

        lines.extend(
            [
                "# HELP sonderance_llm_planner_duration_seconds Ring-2 LLM planner invocation latency in seconds.",
                "# TYPE sonderance_llm_planner_duration_seconds histogram",
            ]
        )
        for (provider, model), bucket_counts, total_sum, total_count in llm_histograms:
            for upper_bound, bucket_count in zip(self._buckets, bucket_counts, strict=True):
                lbls = _format_prom_labels(
                    (("provider", provider), ("model", model), ("le", str(upper_bound)))
                )
                lines.append(f"sonderance_llm_planner_duration_seconds_bucket{lbls} {bucket_count}")
            inf_lbls = _format_prom_labels(
                (("provider", provider), ("model", model), ("le", "+Inf"))
            )
            lines.append(f"sonderance_llm_planner_duration_seconds_bucket{inf_lbls} {total_count}")
            base_lbls = _format_prom_labels((("provider", provider), ("model", model)))
            lines.append(f"sonderance_llm_planner_duration_seconds_sum{base_lbls} {total_sum:.6f}")
            lines.append(f"sonderance_llm_planner_duration_seconds_count{base_lbls} {total_count}")

        lines.extend(
            [
                "# HELP sonderance_llm_planner_rejections_total Ring-2 LLM planner validation and safety rejections by reason.",
                "# TYPE sonderance_llm_planner_rejections_total counter",
            ]
        )
        for (provider, stage, reason), count in llm_rejections:
            lbls = _format_prom_labels(
                (("provider", provider), ("stage", stage), ("reason", reason))
            )
            lines.append(f"sonderance_llm_planner_rejections_total{lbls} {count}")

        return "\n".join(lines) + "\n"


def resolve_or_mint_request_id(raw_header: str | None) -> str:
    """Validate an incoming `X-Request-ID` header or mint a fresh 32-char hex correlation ID."""
    if raw_header is not None:
        cleaned = raw_header.strip()
        if REQUEST_ID_RE.match(cleaned):
            return cleaned
    return uuid.uuid4().hex


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """Starlette/FastAPI middleware providing correlation IDs, Prometheus request metrics,
    and secret-redacted structured JSON access logging.

    Never logs `Authorization`, `Cookie`, or query string values.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        metrics: MetricsRegistry | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        super().__init__(app)
        self._settings = settings
        self._metrics = metrics
        self._logger = logger if logger is not None else logging.getLogger("sonderance.access")

    def _emit_telemetry(
        self,
        request: Request,
        *,
        request_id: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        route_obj = request.scope.get("route")
        route_path = getattr(route_obj, "path", None)
        raw_route_for_metrics = route_path if isinstance(route_path, str) else request.url.path
        normalized_route = normalize_path_label(raw_route_for_metrics)

        if self._metrics is not None and self._settings.metrics_enabled:
            self._metrics.record_request(
                request.method,
                normalized_route,
                status_code,
                duration_seconds,
            )

        principal = getattr(request.state, "principal", None)
        actor_role = (
            principal.role.value
            if principal is not None and hasattr(principal, "role")
            else "ANONYMOUS"
        )
        client_ip = getattr(request.state, "client_ip", None)
        if not isinstance(client_ip, str) or not client_ip:
            client_ip = resolve_client_ip(
                request,
                trusted_proxy_hops=self._settings.trusted_proxy_hops,
            )

        access_payload = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "request_id": request_id,
            "method": request.method.upper(),
            "path": request.url.path,
            "status_code": status_code,
            "duration_ms": round(duration_seconds * 1000.0, 3),
            "actor_role": actor_role,
            "client_ip": client_ip,
        }
        self._logger.info(json.dumps(access_payload, separators=(",", ":"), sort_keys=True))

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        request_id = resolve_or_mint_request_id(request.headers.get("x-request-id"))
        request.state.request_id = request_id
        start_time = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            duration_seconds = time.perf_counter() - start_time
            self._emit_telemetry(
                request,
                request_id=request_id,
                status_code=500,
                duration_seconds=duration_seconds,
            )
            raise

        duration_seconds = time.perf_counter() - start_time
        response.headers["X-Request-ID"] = request_id
        self._emit_telemetry(
            request,
            request_id=request_id,
            status_code=response.status_code,
            duration_seconds=duration_seconds,
        )
        return response


def run_deep_readiness_check(
    engine: Engine,
    cas: ContentAddressedStore,
) -> tuple[bool, dict[str, Any]]:
    """Run deep infrastructure readiness checks against the database and CAS storage volume.

    1. Database probe: executes `SELECT 1` and reports `alembic_version` revision if present
       (or `"untracked_create_all"` when running without Alembic version tracking).
    2. CAS storage probe: verifies `cas.root_dir` exists and supports atomic create/write/unlink
       using a unique `.ready_probe_<uuid>` file that is always cleaned up.
    """
    db_ok = False
    db_error: str | None = None
    alembic_revision: str | None = None
    db_t0 = time.perf_counter()
    try:
        with engine.connect() as conn:
            ping = conn.execute(text("SELECT 1")).scalar()
            if ping != 1:
                raise RuntimeError(f"Database connectivity probe returned unexpected result: {ping!r}")
            inspector = sa_inspect(conn)
            if inspector.has_table("alembic_version"):
                revisions = list(
                    conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
                )
                alembic_revision = (
                    ",".join(str(r) for r in revisions) if revisions else "empty_alembic_version"
                )
            else:
                alembic_revision = "untracked_create_all"
            db_ok = True
    except Exception as exc:
        db_error = f"{type(exc).__name__}: {exc}"
    db_latency_ms = round((time.perf_counter() - db_t0) * 1000.0, 3)

    cas_ok = False
    cas_error: str | None = None
    cas_t0 = time.perf_counter()
    probe_path = cas.root_dir / f".ready_probe_{uuid.uuid4().hex}"
    try:
        if not cas.root_dir.exists() or not cas.root_dir.is_dir():
            raise FileNotFoundError(
                f"CAS root directory does not exist or is not a directory: {cas.root_dir}"
            )
        fd = os.open(probe_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, b"ok")
        finally:
            os.close(fd)
        cas_ok = True
    except OSError as exc:
        cas_error = f"{type(exc).__name__}: {exc}"
    finally:
        with contextlib.suppress(OSError):
            probe_path.unlink(missing_ok=True)
    cas_latency_ms = round((time.perf_counter() - cas_t0) * 1000.0, 3)

    is_ready = db_ok and cas_ok

    db_check: dict[str, Any] = {
        "ok": db_ok,
        "dialect": engine.dialect.name,
        "alembic_revision": alembic_revision,
        "latency_ms": db_latency_ms,
    }
    if db_error is not None:
        db_check["error"] = db_error

    cas_check: dict[str, Any] = {
        "ok": cas_ok,
        "root_dir": str(cas.root_dir),
        "writable": cas_ok,
        "latency_ms": cas_latency_ms,
    }
    if cas_error is not None:
        cas_check["error"] = cas_error

    payload: dict[str, Any] = {
        "status": "ready" if is_ready else "not_ready",
        "ready": is_ready,
        "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "checks": {
            "database": db_check,
            "cas": cas_check,
        },
    }
    return is_ready, payload


__all__ = [
    "DEFAULT_LATENCY_BUCKETS",
    "PROMETHEUS_CONTENT_TYPE",
    "REQUEST_ID_RE",
    "MetricsRegistry",
    "ObservabilityMiddleware",
    "normalize_path_label",
    "resolve_or_mint_request_id",
    "run_deep_readiness_check",
]
