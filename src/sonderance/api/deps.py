"""Dependency injection, stewardship caller context, and structured error handlers."""

from __future__ import annotations

import secrets
from collections.abc import Generator
from dataclasses import dataclass, field

import httpx
from fastapi import Depends, FastAPI, Header, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from sonderance.api.observability import MetricsRegistry
from sonderance.api.security import AccessRole, AuthenticatedPrincipal, InMemoryRateLimiter
from sonderance.community.attestation import (
    OrcidValidationError,
    StewardAttestationError,
)
from sonderance.community.workflows import (
    ConflictOfInterestError,
    DuplicateReviewError,
    FabricationBlockedError,
    GovernanceWorkflowError,
    QuorumNotMetError,
    R3FirewallViolationError,
    SelfReviewForbiddenError,
)
from sonderance.config import Settings
from sonderance.discovery.connections import ConnectionEpistemicViolationError
from sonderance.discovery.prioritization import PriorityEthicsViolationError
from sonderance.dynamics.measurement import MSEUnidentifiableSparsityError
from sonderance.dynamics.specs import (
    DatasetValidationError,
    DenominatorMismatchError,
    EcologicalFallacyError,
    ProhibitedEstimandError,
)
from sonderance.ingestion.adapters import CourtListenerPrivacyFilterError
from sonderance.ingestion.batch_manifests import BatchManifestValidationError
from sonderance.ingestion.security import RestrictedSourcePolicyError
from sonderance.ingestion.spatial_crosswalks import SpatialCrosswalkValidationError
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import EDTFParseError
from sonderance.kernel.ids import SyntheticLeakageError
from sonderance.understanding.compiler import PlanVerificationError


@dataclass(slots=True)
class AppStateContainer:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    cas: ContentAddressedStore
    metrics: MetricsRegistry = field(default_factory=MetricsRegistry)
    rate_limiter: InMemoryRateLimiter = field(default_factory=InMemoryRateLimiter)
    orcid_http_client: httpx.Client | None = None
    dev_ephemeral_session_secret: str = field(default_factory=lambda: secrets.token_hex(32))


@dataclass(frozen=True, slots=True)
class CallerStewardshipContext:
    communities: frozenset[str]
    roles: frozenset[str]
    acknowledged_trauma_gate: bool


def get_request_principal(request: Request) -> AuthenticatedPrincipal:
    """Return the verified request principal attached by ProductionSecurityMiddleware."""
    principal = getattr(request.state, "principal", None)
    if isinstance(principal, AuthenticatedPrincipal):
        return principal
    return AuthenticatedPrincipal(
        actor_id="anonymous",
        role=AccessRole.PUBLIC_READER,
        auth_method="anonymous",
    )


def get_container(request: Request) -> AppStateContainer:
    container: AppStateContainer = request.app.state.container
    return container


def get_db_session(
    container: AppStateContainer = Depends(get_container),
) -> Generator[Session, None, None]:
    session = container.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_cas(container: AppStateContainer = Depends(get_container)) -> ContentAddressedStore:
    return container.cas


def get_caller_context(
    x_steward_communities: str | None = Header(default=None),
    x_steward_roles: str | None = Header(default=None),
    x_acknowledge_trauma_gate: str | None = Header(default="true"),
) -> CallerStewardshipContext:
    comms = frozenset(
        c.strip() for c in (x_steward_communities or "").split(",") if c.strip()
    )
    roles = frozenset(
        r.strip().upper() for r in (x_steward_roles or "").split(",") if r.strip()
    )
    ack = str(x_acknowledge_trauma_gate or "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "ack",
    }
    return CallerStewardshipContext(
        communities=comms,
        roles=roles,
        acknowledged_trauma_gate=ack,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Map domain-level epistemic, ethical, and safety violations to structured JSON envelopes."""

    def _json_err(status_code: int, error_code: str, detail: str) -> JSONResponse:
        return JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": error_code,
                    "message": detail,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation_err(
        req: Request, exc: RequestValidationError
    ) -> JSONResponse:
        for err in exc.errors():
            ctx = err.get("ctx")
            if isinstance(ctx, dict):
                orig = ctx.get("error")
                if isinstance(orig, ProhibitedEstimandError):
                    return _json_err(422, "PROHIBITED_ESTIMAND", str(orig))
                if isinstance(orig, EcologicalFallacyError):
                    return _json_err(422, "ECOLOGICAL_FALLACY_VIOLATION", str(orig))
                if isinstance(orig, SpatialCrosswalkValidationError):
                    return _json_err(422, "SPATIAL_CROSSWALK_INVALID", str(orig))
                if isinstance(orig, BatchManifestValidationError):
                    return _json_err(422, "BATCH_MANIFEST_INVALID", str(orig))
                if isinstance(orig, R3FirewallViolationError):
                    return _json_err(422, "R3_CONTEMPORARY_CASE_FIREWALL_VIOLATION", str(orig))
                if isinstance(orig, DatasetValidationError):
                    return _json_err(422, "DATASET_VALIDATION_ERROR", str(orig))
                if isinstance(orig, OrcidValidationError):
                    return _json_err(422, "ORCID_VALIDATION_ERROR", str(orig))
                if isinstance(orig, StewardAttestationError):
                    return _json_err(403, "STEWARD_ATTESTATION_FAILED", str(orig))
        return await request_validation_exception_handler(req, exc)

    @app.exception_handler(ProhibitedEstimandError)
    async def _handle_prohibited_estimand(_req: Request, exc: ProhibitedEstimandError) -> JSONResponse:
        return _json_err(422, "PROHIBITED_ESTIMAND", str(exc))

    @app.exception_handler(EcologicalFallacyError)
    async def _handle_ecological_fallacy(_req: Request, exc: EcologicalFallacyError) -> JSONResponse:
        return _json_err(422, "ECOLOGICAL_FALLACY_VIOLATION", str(exc))

    @app.exception_handler(RestrictedSourcePolicyError)
    async def _handle_restricted_source(_req: Request, exc: RestrictedSourcePolicyError) -> JSONResponse:
        return _json_err(403, "RESTRICTED_TIER3_SOURCE_DENIED", str(exc))

    @app.exception_handler(SyntheticLeakageError)
    async def _handle_synthetic_leakage(_req: Request, exc: SyntheticLeakageError) -> JSONResponse:
        return _json_err(403, "SYNTHETIC_ISOLATION_VIOLATION", str(exc))

    @app.exception_handler(SelfReviewForbiddenError)
    async def _handle_self_review(_req: Request, exc: SelfReviewForbiddenError) -> JSONResponse:
        return _json_err(403, "SELF_REVIEW_FORBIDDEN", str(exc))

    @app.exception_handler(ConflictOfInterestError)
    async def _handle_coi(_req: Request, exc: ConflictOfInterestError) -> JSONResponse:
        return _json_err(403, "CONFLICT_OF_INTEREST_BLOCKED", str(exc))

    @app.exception_handler(DuplicateReviewError)
    async def _handle_dup_review(_req: Request, exc: DuplicateReviewError) -> JSONResponse:
        return _json_err(409, "DUPLICATE_REVIEW", str(exc))

    @app.exception_handler(QuorumNotMetError)
    async def _handle_quorum(_req: Request, exc: QuorumNotMetError) -> JSONResponse:
        return _json_err(409, "REVIEW_QUORUM_NOT_MET", str(exc))

    @app.exception_handler(FabricationBlockedError)
    async def _handle_fabrication(_req: Request, exc: FabricationBlockedError) -> JSONResponse:
        return _json_err(422, "EVIDENTIARY_OR_FABRICATION_BLOCK", str(exc))

    @app.exception_handler(R3FirewallViolationError)
    async def _handle_r3_firewall(_req: Request, exc: R3FirewallViolationError) -> JSONResponse:
        return _json_err(422, "R3_CONTEMPORARY_CASE_FIREWALL_VIOLATION", str(exc))

    @app.exception_handler(StewardAttestationError)
    async def _handle_steward_att_err(_req: Request, exc: StewardAttestationError) -> JSONResponse:
        return _json_err(403, "STEWARD_ATTESTATION_FAILED", str(exc))

    @app.exception_handler(OrcidValidationError)
    async def _handle_orcid_err(_req: Request, exc: OrcidValidationError) -> JSONResponse:
        return _json_err(422, "ORCID_VALIDATION_ERROR", str(exc))

    @app.exception_handler(GovernanceWorkflowError)
    async def _handle_gov_err(_req: Request, exc: GovernanceWorkflowError) -> JSONResponse:
        return _json_err(422, "GOVERNANCE_WORKFLOW_ERROR", str(exc))

    @app.exception_handler(CourtListenerPrivacyFilterError)
    async def _handle_cl_privacy_err(
        _req: Request, exc: CourtListenerPrivacyFilterError
    ) -> JSONResponse:
        return _json_err(403, "COURTLISTENER_PRIVACY_FILTER_BLOCKED", str(exc))

    @app.exception_handler(BatchManifestValidationError)
    async def _handle_manifest_err(
        _req: Request, exc: BatchManifestValidationError
    ) -> JSONResponse:
        return _json_err(422, "BATCH_MANIFEST_INVALID", str(exc))

    @app.exception_handler(SpatialCrosswalkValidationError)
    async def _handle_xwalk_err(
        _req: Request, exc: SpatialCrosswalkValidationError
    ) -> JSONResponse:
        return _json_err(422, "SPATIAL_CROSSWALK_INVALID", str(exc))

    @app.exception_handler(ConnectionEpistemicViolationError)
    async def _handle_conn_err(_req: Request, exc: ConnectionEpistemicViolationError) -> JSONResponse:
        return _json_err(422, "CONNECTION_EPISTEMIC_VIOLATION", str(exc))

    @app.exception_handler(PriorityEthicsViolationError)
    async def _handle_prio_err(_req: Request, exc: PriorityEthicsViolationError) -> JSONResponse:
        return _json_err(422, "PRIORITY_ETHICS_VIOLATION", str(exc))

    @app.exception_handler(PlanVerificationError)
    async def _handle_plan_err(_req: Request, exc: PlanVerificationError) -> JSONResponse:
        return _json_err(422, "UNDERSTANDING_PLAN_VERIFICATION_FAILED", str(exc))

    @app.exception_handler(MSEUnidentifiableSparsityError)
    async def _handle_mse_err(_req: Request, exc: MSEUnidentifiableSparsityError) -> JSONResponse:
        return _json_err(422, "MSE_UNIDENTIFIABLE_SPARSITY", str(exc))

    @app.exception_handler(DenominatorMismatchError)
    async def _handle_denom_err(_req: Request, exc: DenominatorMismatchError) -> JSONResponse:
        return _json_err(422, "DENOMINATOR_MISMATCH_VIOLATION", str(exc))

    @app.exception_handler(DatasetValidationError)
    async def _handle_ds_err(_req: Request, exc: DatasetValidationError) -> JSONResponse:
        return _json_err(422, "DATASET_VALIDATION_ERROR", str(exc))

    @app.exception_handler(EDTFParseError)
    async def _handle_edtf_err(_req: Request, exc: EDTFParseError) -> JSONResponse:
        return _json_err(400, "INVALID_EDTF_EXPRESSION", str(exc))

    @app.exception_handler(KeyError)
    async def _handle_key_err(_req: Request, exc: KeyError) -> JSONResponse:
        return _json_err(404, "OBJECT_NOT_FOUND", str(exc))
