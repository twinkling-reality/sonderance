"""FastAPI domain router: health auth."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sonderance import __version__
from sonderance.api.deps import (
    AppStateContainer,
    get_container,
    get_db_session,
    get_request_principal,
)
from sonderance.api.observability import (
    PROMETHEUS_CONTENT_TYPE,
    run_deep_readiness_check,
)
from sonderance.api.security import (
    OAUTH_PKCE_COOKIE_NAME,
    AccessRole,
    AuthenticatedPrincipal,
    build_orcid_authorize_url_with_pkce,
    clear_oauth_pkce_cookie,
    clear_session_cookie,
    exchange_orcid_callback_code,
    mint_signed_session_token,
    set_oauth_pkce_cookie,
    set_session_cookie,
    verify_oauth_pkce_cookie_token,
)
from sonderance.community.attestation import OrcidValidationError, StewardAttestationError
from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    GovernanceAuditEvent,
    Place,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
    StewardIdentity,
)

router = APIRouter()


@router.get("/api/v1/health")
def health_check(container: AppStateContainer = Depends(get_container)) -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "env": container.settings.env,
        "auth_mode": container.settings.effective_auth_mode,
        "edition_tag": container.settings.edition_tag,
        "database_dialect": container.engine.dialect.name,
        "llm_provider": container.settings.llm_provider,
        "zero_llm_read_path": True,
        "allow_synthetic_records": container.settings.allow_synthetic_records,
    }


@router.get("/api/v1/ready")
def readiness_check(container: AppStateContainer = Depends(get_container)) -> JSONResponse:
    is_ready, payload = run_deep_readiness_check(container.engine, container.cas)
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content=payload,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/api/v1/metrics", response_class=PlainTextResponse)
def prometheus_metrics(container: AppStateContainer = Depends(get_container)) -> PlainTextResponse:
    if not container.settings.metrics_enabled:
        raise HTTPException(status_code=404, detail="Metrics endpoint is disabled.")
    return PlainTextResponse(
        content=container.metrics.render_prometheus_text(),
        media_type=PROMETHEUS_CONTENT_TYPE,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/api/v1/auth/me")
def auth_me(
    principal: AuthenticatedPrincipal = Depends(get_request_principal),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    cfg_cur = container.settings
    orcid_configured = bool(
        (cfg_cur.orcid_client_id or "").strip()
        and (cfg_cur.orcid_redirect_uri or "").strip()
        and (cfg_cur.session_signing_secret or "").strip()
    )
    dev_steward_available = (
        cfg_cur.env in {"development", "testing"}
        and cfg_cur.effective_auth_mode == "open_local"
        and not orcid_configured
    )
    return {
        **principal.to_dict(),
        "effective_auth_mode": cfg_cur.effective_auth_mode,
        "orcid_oauth_configured": orcid_configured,
        "dev_steward_session_available": dev_steward_available,
    }


@router.post("/api/v1/auth/dev-session")
def auth_dev_steward_session(
    actor_id: str = Query(default="local_steward", min_length=2, max_length=128),
    role: str = Query(default="STEWARD"),
    container: AppStateContainer = Depends(get_container),
) -> JSONResponse:
    """Graceful dev/test steward session sign-in when ORCID OAuth credentials are unset.

    Fail-closed (HTTP 403) in staging/production, enforced auth mode, or when ORCID is configured.
    """
    cfg_cur = container.settings
    orcid_configured = bool(
        (cfg_cur.orcid_client_id or "").strip()
        and (cfg_cur.orcid_redirect_uri or "").strip()
        and (cfg_cur.session_signing_secret or "").strip()
    )
    if (
        cfg_cur.env not in {"development", "testing"}
        or cfg_cur.effective_auth_mode != "open_local"
        or orcid_configured
    ):
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "DEV_SESSION_DISABLED",
                    "message": "Dev steward session mode is disabled in enforced/ORCID/production environments.",
                }
            },
            headers={"Cache-Control": "no-store"},
        )
    normalized_role = role.strip().upper()
    resolved_role = (
        AccessRole.ADMIN
        if normalized_role == "ADMIN"
        else (AccessRole.PUBLIC_READER if normalized_role == "PUBLIC_READER" else AccessRole.STEWARD)
    )
    principal = AuthenticatedPrincipal(
        actor_id=actor_id.strip(),
        role=resolved_role,
        auth_method="dev_steward_session",
    )
    resp = JSONResponse(
        status_code=200,
        content={"authenticated": True, "principal": principal.to_dict()},
        headers={"Cache-Control": "no-store"},
    )
    signing_secret = (
        cfg_cur.session_signing_secret or ""
    ).strip() or container.dev_ephemeral_session_secret
    token = mint_signed_session_token(
        principal,
        secret=signing_secret,
        ttl_seconds=cfg_cur.session_ttl_seconds,
    )
    set_session_cookie(resp, token, cfg_cur)
    return resp


@router.get("/api/v1/auth/orcid/login")
def auth_orcid_login(container: AppStateContainer = Depends(get_container)) -> JSONResponse:
    try:
        authorize_url, state, code_verifier = build_orcid_authorize_url_with_pkce(
            container.settings
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "ORCID_OAUTH_NOT_CONFIGURED",
                    "message": str(exc),
                }
            },
            headers={"Cache-Control": "no-store"},
        )
    resp = JSONResponse(
        status_code=200,
        content={
            "authorize_url": authorize_url,
            "state": state,
            "pkce_method": "S256",
        },
        headers={"Cache-Control": "no-store"},
    )
    set_oauth_pkce_cookie(
        resp,
        state=state,
        code_verifier=code_verifier,
        settings=container.settings,
    )
    return resp


@router.get("/api/v1/auth/orcid/callback")
def auth_orcid_callback(
    request: Request,
    code: str = Query(..., min_length=1),
    state: str = Query(..., min_length=1),
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> JSONResponse:
    pkce_cookie = request.cookies.get(OAUTH_PKCE_COOKIE_NAME)
    expected_state: str | None = None
    code_verifier: str | None = None
    if pkce_cookie:
        verified_pkce = verify_oauth_pkce_cookie_token(
            pkce_cookie,
            secret=(container.settings.session_signing_secret or "").strip(),
        )
        if verified_pkce is None:
            resp_err = JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "ORCID_PKCE_COOKIE_INVALID",
                        "message": "Invalid or expired ORCID OAuth PKCE cookie.",
                    }
                },
                headers={"Cache-Control": "no-store"},
            )
            clear_oauth_pkce_cookie(resp_err, container.settings)
            return resp_err
        expected_state, code_verifier = verified_pkce

    try:
        principal, signed_token = exchange_orcid_callback_code(
            session,
            container.settings,
            code=code,
            state=state,
            code_verifier=code_verifier,
            expected_state=expected_state,
            http_client=container.orcid_http_client,
        )
    except PermissionError as exc:
        resp_err = JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "ORCID_AUTH_DENIED",
                    "message": str(exc),
                }
            },
            headers={"Cache-Control": "no-store"},
        )
        clear_oauth_pkce_cookie(resp_err, container.settings)
        return resp_err
    except (StewardAttestationError, OrcidValidationError) as exc:
        resp_err = JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "ORCID_EXCHANGE_FAILED",
                    "message": str(exc),
                }
            },
            headers={"Cache-Control": "no-store"},
        )
        clear_oauth_pkce_cookie(resp_err, container.settings)
        return resp_err
    except ValueError as exc:
        resp_err = JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "ORCID_OAUTH_NOT_CONFIGURED",
                    "message": str(exc),
                }
            },
            headers={"Cache-Control": "no-store"},
        )
        clear_oauth_pkce_cookie(resp_err, container.settings)
        return resp_err

    resp = JSONResponse(
        status_code=200,
        content={
            "authenticated": True,
            "principal": principal.to_dict(),
            "session_token": signed_token,
        },
        headers={"Cache-Control": "no-store"},
    )
    clear_oauth_pkce_cookie(resp, container.settings)
    set_session_cookie(resp, signed_token, container.settings)
    return resp


@router.post("/api/v1/auth/logout")
def auth_logout(container: AppStateContainer = Depends(get_container)) -> JSONResponse:
    resp = JSONResponse(
        status_code=200,
        content={"authenticated": False, "logged_out": True},
        headers={"Cache-Control": "no-store"},
    )
    clear_oauth_pkce_cookie(resp, container.settings)
    clear_session_cookie(resp, container.settings)
    return resp


@router.get("/api/v1/edition/summary")
def get_edition_summary(
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    pub_assertions = int(
        session.scalar(
            select(func.count(Assertion.id)).where(
                Assertion.publication_state == PublicationState.PUBLISHED.value,
                Assertion.tombstoned_at.is_(None),
            )
        )
        or 0
    )
    sources_count = int(
        session.scalar(
            select(func.count(SourceArtifact.id)).where(SourceArtifact.tombstoned_at.is_(None))
        )
        or 0
    )
    spans_count = int(session.scalar(select(func.count(EvidenceSpan.id))) or 0)
    entities_count = int(
        session.scalar(select(func.count(Entity.id)).where(Entity.tombstoned_at.is_(None)))
        or 0
    )
    places_count = int(session.scalar(select(func.count(Place.id))) or 0)
    case_profiles_count = int(
        session.scalar(
            select(func.count(CaseClassificationProfile.id))
            .join(Entity, Entity.id == CaseClassificationProfile.event_entity_id)
            .where(Entity.tombstoned_at.is_(None))
        )
        or 0
    )
    r3_envelopes_count = int(
        session.scalar(select(func.count(R3ContemporaryCaseEnvelope.id))) or 0
    )
    datasets_count = int(session.scalar(select(func.count(StatisticalDataset.id))) or 0)
    runs_count = int(session.scalar(select(func.count(AnalyticalRun.id))) or 0)
    forecasts_count = int(session.scalar(select(func.count(ForecastRegistration.id))) or 0)
    hypotheses_count = int(
        session.scalar(select(func.count(ConnectionHypothesisRecord.id))) or 0
    )
    open_tasks_count = int(
        session.scalar(
            select(func.count(ResearchTask.id)).where(ResearchTask.status == "OPEN")
        )
        or 0
    )
    crosswalks_count = int(session.scalar(select(func.count(SpatialCrosswalk.id))) or 0)
    stewards_count = int(
        session.scalar(
            select(func.count(StewardIdentity.id)).where(StewardIdentity.revoked_at.is_(None))
        )
        or 0
    )
    audit_events_count = int(
        session.scalar(select(func.count(GovernanceAuditEvent.id))) or 0
    )
    return {
        "edition_tag": container.settings.edition_tag,
        "llm_provider": container.settings.llm_provider,
        "database_dialect": container.engine.dialect.name,
        "counts": {
            "sources": sources_count,
            "evidence_spans": spans_count,
            "entities": entities_count,
            "places": places_count,
            "published_assertions": pub_assertions,
            "case_profiles": case_profiles_count,
            "r3_case_envelopes": r3_envelopes_count,
            "statistical_datasets": datasets_count,
            "spatial_crosswalks": crosswalks_count,
            "analytical_runs": runs_count,
            "forecast_registrations": forecasts_count,
            "connection_hypotheses": hypotheses_count,
            "open_research_tasks": open_tasks_count,
            "steward_identities": stewards_count,
            "governance_audit_events": audit_events_count,
        },
    }

