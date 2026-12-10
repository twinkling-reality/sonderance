"""Sonderance FastAPI v1 Modular-Monolith Composition Root.

Composes middleware (CORS, Observability, ProductionSecurity), Ring-0 SQL/CAS container,
structured exception handlers, and domain `APIRouter` modules under `sonderance.api.routers`.
"""

from __future__ import annotations

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sonderance import __version__
from sonderance.api.deps import AppStateContainer, register_exception_handlers
from sonderance.api.observability import MetricsRegistry, ObservabilityMiddleware
from sonderance.api.routers import ALL_ROUTERS
from sonderance.api.security import InMemoryRateLimiter, ProductionSecurityMiddleware
from sonderance.config import Settings, get_settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import (
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
    init_postgres_search_if_postgresql,
)


def create_app(
    settings: Settings | None = None,
    *,
    auto_create_schema: bool = True,
    orcid_http_client: httpx.Client | None = None,
) -> FastAPI:
    """Instantiate the Sonderance FastAPI v1 modular-monolith backend."""
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    if auto_create_schema:
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
        init_postgres_search_if_postgresql(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cfg.cas_dir)
    metrics = MetricsRegistry()
    rate_limiter = InMemoryRateLimiter()

    app = FastAPI(
        title="Sonderance Public Historical Intelligence & Societal Dynamics API",
        version=__version__,
        description=(
            "Versioned, evidence-grounded historical knowledge, societal dynamics, "
            "partial-identification econometrics, and polycentric community stewardship."
        ),
    )
    # Middleware order (Starlette wraps LIFO: last added is outermost):
    # 1. ProductionSecurityMiddleware (innermost): body cap, rate limit, RBAC, security headers
    # 2. ObservabilityMiddleware (middle): X-Request-ID, Prometheus metrics, JSON access logs
    # 3. CORSMiddleware (outermost): preflight OPTIONS and browser CORS headers on all responses
    app.add_middleware(
        ProductionSecurityMiddleware,
        settings=cfg,
        rate_limiter=rate_limiter,
        metrics=metrics,
    )
    app.add_middleware(
        ObservabilityMiddleware,
        settings=cfg,
        metrics=metrics,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials="*" not in cfg.cors_origins,
        allow_methods=["GET", "HEAD", "POST", "OPTIONS"],
        allow_headers=[
            "*",
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Steward-Communities",
            "X-Steward-Roles",
            "X-Acknowledge-Trauma-Gate",
        ],
        expose_headers=[
            "ETag",
            "Link",
            "Vary",
            "X-Request-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
        ],
    )
    app.state.container = AppStateContainer(
        settings=cfg,
        engine=engine,
        session_factory=session_factory,
        cas=cas,
        metrics=metrics,
        rate_limiter=rate_limiter,
        orcid_http_client=orcid_http_client,
    )
    register_exception_handlers(app)

    for router in ALL_ROUTERS:
        app.include_router(router)

    return app
