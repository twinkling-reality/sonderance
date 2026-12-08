"""Base SourceAdapter protocol, sliding-window rate limiter, and CAS-backed source persistence."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.security import (
    assert_domain_permitted,
    inspect_and_sanitize_archival_text,
    redact_living_person_pii,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.lineage import register_lineage_node
from sonderance.kernel.models import SourceArtifact


class ArchivalUpstreamError(RuntimeError):
    """Raised when an external archival endpoint returns rate-limit blocks or unexpected HTML."""


@dataclass(frozen=True, slots=True)
class IngestedSourceBundle:
    """Normalized archival witness payload ready for immutable CAS + Kernel persistence."""

    uri: str
    title: str
    source_type: str
    raw_bytes: bytes
    raw_text: str | None = None
    holding_institution: str | None = None
    reported_edtf: str | None = None
    copyright_status_uri: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"
    tk_bc_labels: tuple[str, ...] = ()
    stewardship_communities: tuple[str, ...] = ()
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL
    language_code: str = "en"
    ocr_legibility_score: float | None = None
    provenance_chain_root_id: uuid.UUID | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    is_synthetic: bool = False
    record_id: uuid.UUID | None = None


@runtime_checkable
class SourceAdapter(Protocol):
    """Structural protocol implemented by verified Sonderance archival & statistical adapters."""

    adapter_name: str

    def fetch_bundles(self, query: str, *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Fetch public-domain / CC0 source bundles matching `query`."""
        ...


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter protecting archival host quotas (e.g., LoC <=15 rpm)."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float = 60.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_requests < 1:
            raise ValueError(f"max_requests must be >= 1, got {max_requests}")
        if window_seconds <= 0.0:
            raise ValueError(f"window_seconds must be > 0, got {window_seconds}")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._sleeper = sleeper
        self._timestamps: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """Acquire a request slot, sleeping if necessary; returns waited duration in seconds."""
        waited = 0.0
        with self._lock:
            now = self._clock()
            cutoff = now - self.window_seconds
            while self._timestamps and self._timestamps[0] <= cutoff:
                self._timestamps.popleft()

            if len(self._timestamps) >= self.max_requests:
                sleep_for = self.window_seconds - (now - self._timestamps[0])
                if sleep_for > 0.0:
                    self._sleeper(sleep_for)
                    waited = sleep_for
                now = self._clock()
                cutoff = now - self.window_seconds
                while self._timestamps and self._timestamps[0] <= cutoff:
                    self._timestamps.popleft()

            self._timestamps.append(now)
        return waited


def index_fts_document_if_available(
    session: Session,
    *,
    doc_kind: str,
    object_id: uuid.UUID,
    ark_id: str,
    title_or_predicate: str,
    body_text: str,
) -> bool:
    """Insert or refresh a lexical entry in `fts_knowledge_index` when SQLite FTS5 is initialized."""
    bind = session.get_bind()
    if bind.dialect.name != "sqlite":
        return False

    has_fts = session.execute(
        text(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'fts_knowledge_index'"
        )
    ).first()
    if has_fts is None:
        return False

    session.execute(
        text("DELETE FROM fts_knowledge_index WHERE doc_kind = :dk AND object_id = :oid"),
        {"dk": doc_kind, "oid": str(object_id)},
    )
    session.execute(
        text(
            "INSERT INTO fts_knowledge_index "
            "(doc_kind, object_id, ark_id, title_or_predicate, body_text) "
            "VALUES (:dk, :oid, :ark, :title, :body)"
        ),
        {
            "dk": doc_kind,
            "oid": str(object_id),
            "ark": ark_id,
            "title": title_or_predicate,
            "body": body_text,
        },
    )
    return True


def persist_source_artifact(
    session: Session,
    cas: ContentAddressedStore,
    bundle: IngestedSourceBundle | None = None,
    *,
    uri: str | None = None,
    title: str | None = None,
    source_type: str = "ARCHIVAL_DOCUMENT",
    raw_bytes: bytes | None = None,
    raw_text: str | None = None,
    holding_institution: str | None = None,
    reported_edtf: str | None = None,
    copyright_status_uri: str = "http://rightsstatements.org/vocab/NoC-US/1.0/",
    tk_bc_labels: tuple[str, ...] | list[str] = (),
    stewardship_communities: tuple[str, ...] | list[str] = (),
    risk_tier: RiskTier | str = RiskTier.R0_PUBLIC_ARCHIVAL,
    language_code: str = "en",
    ocr_legibility_score: float | None = None,
    provenance_chain_root_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
    is_synthetic: bool = False,
    record_id: uuid.UUID | None = None,
    allow_synthetic: bool | None = None,
    naan: str | None = None,
    shoulder: str | None = None,
) -> SourceArtifact:
    """Persist an immutable archival witness into CAS, SQLAlchemy Kernel, Lineage DAG, and FTS5.

    Guarantees:
    1. Enforces Tier-3 restricted domain denylist (`assert_domain_permitted`).
    2. Enforces synthetic record isolation (`assert_synthetic_allowed`).
    3. Writes exact unmodified `raw_bytes` into `ContentAddressedStore`.
    4. Applies CaMeL prompt-injection inspection & R3 living-person PII redaction to the text view.
    5. Compiles `reported_edtf` via `parse_edtf` into 4-bound proleptic Gregorian ordinals.
    6. Registers `LineageNode(node_kind="SOURCE")` and indexes into `fts_knowledge_index` if present.
    """
    settings = get_settings()
    resolved_tier = RiskTier(risk_tier) if not isinstance(risk_tier, RiskTier) else risk_tier

    if bundle is None:
        if uri is None or title is None:
            raise ValueError("Either `bundle` or both `uri` and `title` must be provided.")
        effective_bytes = raw_bytes if raw_bytes is not None else (raw_text or "").encode("utf-8")
        bundle = IngestedSourceBundle(
            uri=uri,
            title=title,
            source_type=source_type,
            raw_bytes=effective_bytes,
            raw_text=raw_text,
            holding_institution=holding_institution,
            reported_edtf=reported_edtf,
            copyright_status_uri=copyright_status_uri,
            tk_bc_labels=tuple(tk_bc_labels),
            stewardship_communities=tuple(stewardship_communities),
            risk_tier=resolved_tier,
            language_code=language_code,
            ocr_legibility_score=ocr_legibility_score,
            provenance_chain_root_id=provenance_chain_root_id,
            metadata=dict(metadata or {}),
            is_synthetic=is_synthetic,
            record_id=record_id,
        )

    assert_domain_permitted(bundle.uri)

    effective_allow_syn = (
        settings.allow_synthetic_records if allow_synthetic is None else allow_synthetic
    )
    target_id = bundle.record_id or (
        synthetic_uuid(bundle.uri) if bundle.is_synthetic else new_uuid7()
    )
    assert_synthetic_allowed(
        is_synthetic=bundle.is_synthetic,
        uri=bundle.uri,
        record_id=target_id,
        allow_synthetic=effective_allow_syn,
    )

    existing = session.scalar(select(SourceArtifact).where(SourceArtifact.uri == bundle.uri))
    if existing is not None:
        register_lineage_node(
            session,
            node_kind="SOURCE",
            object_id=existing.id,
            ark_id=existing.ark_id,
            content_sha256=existing.content_sha256,
        )
        return existing

    # 1. Immutable diplomatic byte storage in CAS (never mutated by downstream text sanitization)
    content_sha256, cas_relpath = cas.put_bytes(bundle.raw_bytes)

    # 2. CaMeL security inspection & R3 living-person PII redaction for the searchable text layer
    enriched_meta: dict[str, Any] = dict(bundle.metadata)
    stored_text: str | None = None
    if bundle.raw_text is not None:
        scan = inspect_and_sanitize_archival_text(bundle.raw_text, risk_tier=bundle.risk_tier)
        stored_text = redact_living_person_pii(scan.sanitized_text, risk_tier=bundle.risk_tier)
        enriched_meta["archival_security_scan"] = {
            "injection_detected": scan.injection_detected,
            "matched_patterns": list(scan.matched_patterns),
            "living_pii_detected": scan.living_pii_detected,
        }

    # 3. Parse T2 reporting date via ISO 8601-2:2019 EDTF compiler
    reported_min_ord: int | None = None
    reported_max_ord: int | None = None
    if bundle.reported_edtf is not None:
        bounds = parse_edtf(bundle.reported_edtf)
        reported_min_ord = bounds.min_start
        reported_max_ord = bounds.max_end

    effective_naan = naan or settings.ark_naan
    effective_shoulder = shoulder or settings.ark_shoulder
    ark_id = mint_ark(
        ArkObjectKind.SOURCE,
        target_id,
        naan=effective_naan,
        shoulder=effective_shoulder,
    )

    artifact = SourceArtifact(
        id=target_id,
        ark_id=ark_id,
        uri=bundle.uri,
        title=bundle.title,
        source_type=bundle.source_type,
        holding_institution=bundle.holding_institution,
        provenance_chain_root_id=bundle.provenance_chain_root_id,
        copyright_status_uri=bundle.copyright_status_uri,
        tk_bc_labels_json=list(bundle.tk_bc_labels),
        stewardship_communities_json=list(bundle.stewardship_communities),
        risk_tier=bundle.risk_tier.value,
        reported_edtf=bundle.reported_edtf,
        reported_min_ord=reported_min_ord,
        reported_max_ord=reported_max_ord,
        content_sha256=content_sha256,
        cas_relpath=cas_relpath,
        raw_text=stored_text,
        language_code=bundle.language_code,
        ocr_legibility_score=bundle.ocr_legibility_score,
        metadata_json=enriched_meta,
        is_synthetic=bundle.is_synthetic,
    )
    session.add(artifact)
    session.flush()

    register_lineage_node(
        session,
        node_kind="SOURCE",
        object_id=artifact.id,
        ark_id=artifact.ark_id,
        content_sha256=content_sha256,
    )

    index_fts_document_if_available(
        session,
        doc_kind="SOURCE",
        object_id=artifact.id,
        ark_id=artifact.ark_id,
        title_or_predicate=artifact.title,
        body_text=stored_text or "",
    )
    session.flush()
    return artifact
