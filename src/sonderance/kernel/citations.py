"""Salted Envelope Merkle Snapshots, COAR/DataCite Tombstones, FAIR Signposting, and Citations."""

from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.parse
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.epistemic import PublicationState, RiskTier
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    canonical_sha256,
    is_synthetic_uri,
    is_synthetic_uuid,
    mint_ark,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import propagate_stale_dependency
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    ContributionRecord,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    LineageNode,
    Place,
    PublicationSnapshot,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
    StewardIdentity,
    SynthesisArtifact,
)
from sonderance.kernel.stewardship import evaluate_two_lattice_stewardship

_ARK_MODEL_SPECS: tuple[tuple[ArkObjectKind, type[Any], str], ...] = (
    (ArkObjectKind.ASSERTION, AssertionRevision, "assertion_revision"),
    (ArkObjectKind.ASSERTION, Assertion, "assertion"),
    (ArkObjectKind.SOURCE, SourceArtifact, "source_artifact"),
    (ArkObjectKind.SPAN, EvidenceSpan, "evidence_span"),
    (ArkObjectKind.ENTITY, Entity, "entity"),
    (ArkObjectKind.PLACE, Place, "place"),
    (ArkObjectKind.VOCAB, SkosConcept, "skos_concept"),
    (ArkObjectKind.RELATIONSHIP, HistoricalRelationship, "historical_relationship"),
    (ArkObjectKind.HYPOTHESIS, ConnectionHypothesisRecord, "connection_hypothesis"),
    (ArkObjectKind.CASE_PROFILE, CaseClassificationProfile, "case_classification_profile"),
    (ArkObjectKind.DATASET, StatisticalDataset, "statistical_dataset"),
    (ArkObjectKind.ANALYTICAL_RUN, AnalyticalRun, "analytical_run"),
    (ArkObjectKind.FORECAST, ForecastRegistration, "forecast_registration"),
    (ArkObjectKind.TASK, ResearchTask, "research_task"),
    (ArkObjectKind.CONTRIBUTION, ContributionRecord, "contribution_record"),
    (ArkObjectKind.SNAPSHOT, PublicationSnapshot, "publication_snapshot"),
    (ArkObjectKind.PLAN, SynthesisArtifact, "synthesis_artifact"),
    (ArkObjectKind.DATASET, SpatialCrosswalk, "spatial_crosswalk"),
)

_DEFAULT_BASE_URL = "https://sonderance.org"
_DEFAULT_LICENSE_URI = "https://www.apache.org/licenses/LICENSE-2.0"
_PUBLISHER_NAME = "Sonderance Public Historical Intelligence Infrastructure"
_ARK_VARY_HEADER = "Accept, X-Steward-Communities, X-Steward-Roles, X-Acknowledge-Trauma-Gate"
_VERSION_PINNED_ARK_RE = re.compile(r"^(?P<base_ark>.+)/v(?P<version>[1-9]\d*)$")

_RISK_TIER_RANK: dict[str, int] = {
    RiskTier.R0_PUBLIC_ARCHIVAL.value: 0,
    RiskTier.R1_HISTORICAL_INTERPRETATION.value: 1,
    RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value: 2,
    RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value: 3,
}

_CSL_TO_RIS_TYPE: dict[str, str] = {
    "dataset": "DATA",
    "report": "RPRT",
    "entry-encyclopedia": "CHAP",
    "chapter": "CHAP",
    "manuscript": "CHAP",
    "webpage": "ELEC",
}

_FORMAT_OVERRIDE_TO_MEDIA_TYPE: dict[str, str] = {
    "json": "application/json",
    "application/json": "application/json",
    "jsonld": "application/ld+json",
    "json-ld": "application/ld+json",
    "loud": "application/ld+json",
    "application/ld+json": "application/ld+json",
    "csl": "application/vnd.citationstyles.csl+json",
    "csl-json": "application/vnd.citationstyles.csl+json",
    "csljson": "application/vnd.citationstyles.csl+json",
    "application/vnd.citationstyles.csl+json": "application/vnd.citationstyles.csl+json",
    "bibtex": "application/x-bibtex",
    "bib": "application/x-bibtex",
    "application/x-bibtex": "application/x-bibtex",
    "ris": "application/x-research-info-systems",
    "application/x-research-info-systems": "application/x-research-info-systems",
    "linkset": "application/linkset+json",
    "application/linkset+json": "application/linkset+json",
    "html": "text/html",
    "text/html": "text/html",
}

# Server negotiation preference order; application/json leads so empty or */* defaults to JSON.
_NEGOTIABLE_MEDIA_CANDIDATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("application/json", ("application/json",)),
    ("text/html", ("text/html", "application/xhtml+xml")),
    ("application/ld+json", ("application/ld+json",)),
    (
        "application/vnd.citationstyles.csl+json",
        ("application/vnd.citationstyles.csl+json", "application/citeproc+json"),
    ),
    ("application/x-bibtex", ("application/x-bibtex", "text/x-bibtex")),
    (
        "application/x-research-info-systems",
        ("application/x-research-info-systems", "application/ris", "text/ris"),
    ),
    ("application/linkset+json", ("application/linkset+json",)),
)


class TombstoneReasonCode(StrEnum):
    """COAR / DataCite aligned tombstone reason codes."""

    CONSENT_WITHDRAWN = "CONSENT_WITHDRAWN"
    LIVING_PERSON_PRIVACY_REDACTION = "LIVING_PERSON_PRIVACY_REDACTION"
    CULTURAL_PROTOCOL_RESTRICTION = "CULTURAL_PROTOCOL_RESTRICTION"
    PROVEN_FABRICATION_OR_DISINFORMATION = "PROVEN_FABRICATION_OR_DISINFORMATION"
    LEGAL_COMPLIANCE_REMOVAL = "LEGAL_COMPLIANCE_REMOVAL"


def _hash_pair(left_hex: str, right_hex: str) -> str:
    # Domain-separated internal node prefix (0x01) per RFC 6962 to prevent second-preimage attacks
    data = b"\x01" + bytes.fromhex(left_hex) + bytes.fromhex(right_hex)
    return hashlib.sha256(data).hexdigest()


def _hash_leaf(commitment_hex: str) -> str:
    # Domain-separated leaf prefix (0x00) per RFC 6962
    return hashlib.sha256(b"\x00" + bytes.fromhex(commitment_hex)).hexdigest()


@dataclass(frozen=True, slots=True)
class MerkleProofStep:
    sibling_hash: str
    position: str  # "left" or "right"


@dataclass(frozen=True, slots=True)
class ResolvedArkPayload:
    """Content-negotiated HTTP representation for persistent ARK resolution."""

    ark_id: str
    status_code: int
    media_type: str
    body: str | dict[str, Any]
    headers: dict[str, str]


@dataclass(frozen=True, slots=True)
class _ResolvedCitableTarget:
    """Internal unified metadata and governance envelope for any citable ORM record."""

    ark_id: str
    is_tombstoned: bool
    tombstone_title: str
    tombstoned_at: datetime | None
    tombstone_reason: str
    item_type: str
    title: str
    authors: list[str]
    issued_dt: datetime
    version: str
    sha256_digest: str
    methodology: str
    license_uri: str | None
    synthetic_checks: list[tuple[bool, str | None, uuid.UUID | None]]
    stewardship_communities: list[str]
    tk_bc_labels: list[str]
    risk_tier: str
    source_type: str | None
    is_living_private_person: bool
    extra_trauma_gate: bool


def compute_merkle_root_and_proofs(
    leaf_commitments: list[str],
) -> tuple[str, list[list[MerkleProofStep]]]:
    """Build an RFC 6962 domain-separated binary Merkle tree over salted leaf commitments."""
    if not leaf_commitments:
        empty_root = hashlib.sha256(b"SONDERANCE_EMPTY_SNAPSHOT").hexdigest()
        return empty_root, []

    n = len(leaf_commitments)
    current_level = [_hash_leaf(c) for c in leaf_commitments]
    proofs: list[list[MerkleProofStep]] = [[] for _ in range(n)]
    # Record which original leaves belong to each node at the current level
    node_members: list[list[int]] = [[i] for i in range(n)]

    while len(current_level) > 1:
        next_level: list[str] = []
        next_members: list[list[int]] = []
        for idx in range(0, len(current_level), 2):
            if idx + 1 < len(current_level):
                left_h = current_level[idx]
                right_h = current_level[idx + 1]
                for leaf_i in node_members[idx]:
                    proofs[leaf_i].append(MerkleProofStep(sibling_hash=right_h, position="right"))
                for leaf_i in node_members[idx + 1]:
                    proofs[leaf_i].append(MerkleProofStep(sibling_hash=left_h, position="left"))
                next_level.append(_hash_pair(left_h, right_h))
                next_members.append(node_members[idx] + node_members[idx + 1])
            else:
                # Odd node promoted directly without self-duplication ambiguity
                next_level.append(current_level[idx])
                next_members.append(node_members[idx])
        current_level = next_level
        node_members = next_members

    return current_level[0], proofs


def verify_merkle_inclusion(
    *,
    record_salt_hex: str,
    canonical_payload: Any,
    proof: list[MerkleProofStep],
    expected_root_hex: str,
) -> bool:
    """Verify that `(record_salt_hex, canonical_payload)` belongs to `expected_root_hex`."""
    commitment = salted_envelope_commitment(record_salt_hex, canonical_payload)
    curr = _hash_leaf(commitment)
    for step in proof:
        if step.position == "right":
            curr = _hash_pair(curr, step.sibling_hash)
        elif step.position == "left":
            curr = _hash_pair(step.sibling_hash, curr)
        else:
            raise ValueError(f"Invalid Merkle proof step position: {step.position}")
    return curr == expected_root_hex


def create_publication_snapshot(
    session: Session,
    *,
    edition_tag: str,
    title: str,
    assertion_ids: list[uuid.UUID],
    responsible_contributors: list[str],
    naan: str = "99999",
    shoulder: str = "sond",
) -> PublicationSnapshot:
    """Mint a tamper-evident Salted Envelope Merkle Tree snapshot over published assertions."""
    leaves_meta: list[dict[str, Any]] = []
    commitments: list[str] = []

    for asrt_id in sorted(assertion_ids, key=lambda u: str(u)):
        asrt = session.get(Assertion, asrt_id)
        if asrt is None or asrt.current_revision_id is None:
            raise ValueError(f"Cannot snapshot missing or uninitialized assertion {asrt_id}")
        if asrt.publication_state != PublicationState.PUBLISHED.value:
            raise ValueError(
                f"Assertion {asrt.ark_id} must be PUBLISHED to enter snapshot (got {asrt.publication_state})"
            )
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            raise ValueError(f"Missing current revision for assertion {asrt.ark_id}")
        commitments.append(rev.salted_commitment_hex)
        leaves_meta.append(
            {
                "assertion_id": str(asrt.id),
                "assertion_ark": asrt.ark_id,
                "revision_ark": rev.ark_id,
                "version_number": rev.version_number,
                "salted_commitment_hex": rev.salted_commitment_hex,
            }
        )

    root_hex, proofs = compute_merkle_root_and_proofs(commitments)
    for idx, item in enumerate(leaves_meta):
        item["merkle_proof"] = [
            {"sibling_hash": s.sibling_hash, "position": s.position} for s in proofs[idx]
        ]

    snap_id = uuid.uuid4()
    snap = PublicationSnapshot(
        id=snap_id,
        ark_id=mint_ark(
            ArkObjectKind.SNAPSHOT,
            f"{edition_tag}-{str(snap_id)[:8]}",
            naan=naan,
            shoulder=shoulder,
        ),
        edition_tag=edition_tag,
        title=title,
        merkle_root_sha256=root_hex,
        leaf_commitments_json=leaves_meta,
        responsible_contributors_json=responsible_contributors,
    )
    session.add(snap)
    session.flush()
    return snap


def execute_assertion_tombstone(
    session: Session,
    *,
    assertion_id: uuid.UUID,
    reason_code: TombstoneReasonCode,
    public_tombstone_note: str,
) -> dict[str, Any]:
    """Crypto-shred an assertion's salt & sensitive fields while preserving Merkle & citation tombstones."""
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise KeyError(f"Assertion {assertion_id} not found")

    now = datetime.now(UTC)
    # 1. Shred 256-bit salt so HMAC leaf commitment in published snapshots is irreversible against rainbow tables
    asrt.record_salt_hex = None
    asrt.object_value_json = None
    asrt.publication_state = PublicationState.TOMBSTONED_REDACTED.value
    asrt.tombstoned_at = now
    asrt.tombstone_reason = f"{reason_code.value}: {public_tombstone_note}"

    # 2. Redact revision summary statements while keeping structural revision history & commitment hash
    revisions = session.scalars(
        select(AssertionRevision).where(AssertionRevision.assertion_id == assertion_id)
    ).all()
    for rev in revisions:
        rev.summary_statement = f"[TOMBSTONED ({reason_code.value}) — {public_tombstone_note}]"

    # 3. Propagate INVALIDATED_RETRACTED to any downstream analytical runs or syntheses
    lnode = session.scalar(
        select(LineageNode).where(
            LineageNode.node_kind == "ASSERTION",
            LineageNode.object_id == assertion_id,
        )
    )
    invalidated_downstream: list[uuid.UUID] = []
    if lnode is not None:
        lnode.freshness_status = "INVALIDATED_RETRACTED"
        invalidated_downstream = propagate_stale_dependency(
            session,
            trigger_node_id=lnode.id,
            reason_code=reason_code.value,
            reason_detail=public_tombstone_note,
            new_status="INVALIDATED_RETRACTED",
        )

    session.flush()
    return {
        "ark_id": asrt.ark_id,
        "status": "TOMBSTONED_REDACTED",
        "reason_code": reason_code.value,
        "tombstoned_at": now.isoformat(),
        "salt_shredded": True,
        "invalidated_downstream_count": len(invalidated_downstream),
    }


def execute_source_tombstone(
    session: Session,
    cas: ContentAddressedStore,
    *,
    source_id: uuid.UUID,
    reason_code: TombstoneReasonCode,
    public_tombstone_note: str,
) -> dict[str, Any]:
    """Shred raw CAS blob & raw_text of a restricted source while preserving COAR tombstone metadata."""
    src = session.get(SourceArtifact, source_id)
    if src is None:
        raise KeyError(f"SourceArtifact {source_id} not found")
    shredded = cas.shred_blob(src.content_sha256)
    src.raw_text = None
    src.tombstoned_at = datetime.now(UTC)
    src.tombstone_reason = f"{reason_code.value}: {public_tombstone_note}"
    session.flush()
    return {
        "ark_id": src.ark_id,
        "tombstoned": True,
        "cas_blob_shredded": shredded,
        "reason_code": reason_code.value,
    }


def _normalize_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    return cleaned or _DEFAULT_BASE_URL


def _normalize_ark_id(ark_id: str) -> str:
    return ark_id.strip().lstrip("/")


def _dedup_preserve_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        val = item.strip()
        if val and val not in seen:
            seen.add(val)
            ordered.append(val)
    return ordered


def _max_risk_tier(tiers: Iterable[str]) -> str:
    best = RiskTier.R0_PUBLIC_ARCHIVAL.value
    best_rank = 0
    for tier in tiers:
        rank = _RISK_TIER_RANK.get(tier, 0)
        if rank > best_rank:
            best = tier
            best_rank = rank
    return best


def _extract_uuid7_or_default_dt(record_id: uuid.UUID) -> datetime:
    if record_id.version == 7:
        ts_ms = (record_id.int >> 80) & ((1 << 48) - 1)
        if ts_ms > 0:
            return datetime.fromtimestamp(ts_ms / 1000.0, tz=UTC)
    return datetime(2026, 1, 1, tzinfo=UTC)


def _format_orcid_uri(raw_orcid: str) -> str:
    cleaned = raw_orcid.strip()
    for prefix in ("https://orcid.org/", "http://orcid.org/"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip("/")
            break
    return f"https://orcid.org/{cleaned}"


def _resolve_orcid_author_uris(session: Session, authors: list[str]) -> list[str]:
    if not authors:
        return []
    rows = session.scalars(
        select(StewardIdentity).where(
            StewardIdentity.actor_id.in_(authors),
            StewardIdentity.revoked_at.is_(None),
            StewardIdentity.orcid_id.is_not(None),
        )
    ).all()
    orcid_by_actor = {
        row.actor_id: _format_orcid_uri(row.orcid_id)
        for row in rows
        if row.orcid_id and row.orcid_id.strip()
    }
    uris: list[str] = []
    for author in authors:
        uri = orcid_by_actor.get(author)
        if uri and uri not in uris:
            uris.append(uri)
    return uris


def _collect_entity_governance(
    session: Session,
    entity_ids: Iterable[uuid.UUID | None],
) -> tuple[
    list[str],
    list[str],
    bool,
    list[tuple[bool, str | None, uuid.UUID | None]],
]:
    communities: list[str] = []
    risk_tiers: list[str] = []
    is_living_private = False
    syn_checks: list[tuple[bool, str | None, uuid.UUID | None]] = []
    for eid in entity_ids:
        if eid is None:
            continue
        ent = session.get(Entity, eid)
        if ent is None:
            continue
        syn_checks.append((ent.is_synthetic, None, ent.id))
        risk_tiers.append(ent.risk_tier)
        if ent.is_living_person and ent.entity_type != "PUBLIC_OFFICIAL":
            is_living_private = True
        for comm in ent.stewardship_communities_json or []:
            if comm not in communities:
                communities.append(comm)
    return communities, risk_tiers, is_living_private, syn_checks


def _collect_assertion_governance(
    session: Session,
    asrt: Assertion,
    rev: AssertionRevision | None,
) -> tuple[
    list[str],
    list[str],
    str,
    str | None,
    bool,
    bool,
    list[tuple[bool, str | None, uuid.UUID | None]],
]:
    communities: list[str] = list(asrt.stewardship_communities_json or [])
    tk_labels: list[str] = []
    risk_tiers: list[str] = [asrt.risk_tier]
    source_types: set[str] = set()
    extra_trauma = False
    syn_checks: list[tuple[bool, str | None, uuid.UUID | None]] = [
        (asrt.is_synthetic, None, asrt.id)
    ]
    if rev is not None:
        syn_checks.append((asrt.is_synthetic, None, rev.id))

    ent_comms, ent_tiers, is_living_private, ent_syn = _collect_entity_governance(
        session, (asrt.subject_entity_id, asrt.object_entity_id)
    )
    for comm in ent_comms:
        if comm not in communities:
            communities.append(comm)
    risk_tiers.extend(ent_tiers)
    syn_checks.extend(ent_syn)

    if rev is not None:
        links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev.id
            )
        ).all()
        for lnk in links:
            sp = session.get(EvidenceSpan, lnk.evidence_span_id)
            if sp is None:
                continue
            if sp.contains_harmful_historical_language:
                extra_trauma = True
            src = session.get(SourceArtifact, sp.source_id)
            if src is None:
                continue
            syn_checks.append((src.is_synthetic, src.uri, src.id))
            if src.tombstoned_at is not None:
                continue
            risk_tiers.append(src.risk_tier)
            source_types.add(src.source_type)
            for lbl in src.tk_bc_labels_json or []:
                if lbl not in tk_labels:
                    tk_labels.append(lbl)
            for comm in src.stewardship_communities_json or []:
                if comm not in communities:
                    communities.append(comm)

    eff_source_type = next(iter(source_types)) if len(source_types) == 1 else None
    return (
        communities,
        tk_labels,
        _max_risk_tier(risk_tiers),
        eff_source_type,
        is_living_private,
        extra_trauma,
        syn_checks,
    )


def _lookup_citable_target(session: Session, ark_id: str) -> _ResolvedCitableTarget:
    """Resolve an ARK across all 17 citable Sonderance ORM tables."""
    clean_ark = _normalize_ark_id(ark_id)

    # 1. AssertionRevision (direct ARK match or version-pinned /v{n} suffix)
    rev = session.scalar(select(AssertionRevision).where(AssertionRevision.ark_id == clean_ark))
    if rev is None:
        ver_match = _VERSION_PINNED_ARK_RE.match(clean_ark)
        if ver_match is not None:
            base_ark = ver_match.group("base_ark")
            pinned_ver = int(ver_match.group("version"))
            parent_asrt = session.scalar(select(Assertion).where(Assertion.ark_id == base_ark))
            if parent_asrt is not None:
                rev = session.scalar(
                    select(AssertionRevision).where(
                        AssertionRevision.assertion_id == parent_asrt.id,
                        AssertionRevision.version_number == pinned_ver,
                    )
                )

    if rev is not None:
        asrt = session.get(Assertion, rev.assertion_id)
        is_tomb = asrt is not None and (
            asrt.tombstoned_at is not None
            or asrt.publication_state == PublicationState.TOMBSTONED_REDACTED.value
        )
        if asrt is not None:
            comms, tk_lbls, eff_risk, eff_src_type, living_priv, extra_tr, syn_checks = (
                _collect_assertion_governance(session, asrt, rev)
            )
        else:
            comms, tk_lbls, eff_risk, eff_src_type, living_priv, extra_tr, syn_checks = (
                [],
                [],
                RiskTier.R0_PUBLIC_ARCHIVAL.value,
                None,
                False,
                False,
                [(is_synthetic_uuid(rev.id), None, rev.id)],
            )
        authors = _dedup_preserve_order(
            [rev.created_by, *([rev.reviewed_by] if rev.reviewed_by else [])]
        )
        return _ResolvedCitableTarget(
            ark_id=clean_ark,
            is_tombstoned=is_tomb,
            tombstone_title=f"Tombstoned Record ({asrt.ark_id if asrt else clean_ark})",
            tombstoned_at=(asrt.tombstoned_at if asrt else None) or rev.ingested_at,
            tombstone_reason=(asrt.tombstone_reason if asrt and asrt.tombstone_reason else "REDACTED"),
            item_type="entry-encyclopedia",
            title=f"Historical Assertion Revision v{rev.version_number}: {rev.summary_statement[:96]}",
            authors=authors,
            issued_dt=rev.ingested_at,
            version=str(rev.version_number),
            sha256_digest=rev.canonical_sha256,
            methodology=(
                f"ComprehensionMode={rev.comprehension_mode}; "
                f"EvidentiaryStatus={rev.evidentiary_status}; ValidEDTF={rev.valid_edtf}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=syn_checks,
            stewardship_communities=comms,
            tk_bc_labels=tk_lbls,
            risk_tier=eff_risk,
            source_type=eff_src_type,
            is_living_private_person=living_priv,
            extra_trauma_gate=extra_tr,
        )

    # 2. Assertion (latest active revision)
    asrt = session.scalar(select(Assertion).where(Assertion.ark_id == clean_ark))
    if asrt is not None:
        cur_rev = (
            session.get(AssertionRevision, asrt.current_revision_id)
            if asrt.current_revision_id
            else None
        )
        if cur_rev is None:
            cur_rev = session.scalar(
                select(AssertionRevision)
                .where(AssertionRevision.assertion_id == asrt.id)
                .order_by(AssertionRevision.version_number.desc())
            )
        is_tomb = (
            asrt.tombstoned_at is not None
            or asrt.publication_state == PublicationState.TOMBSTONED_REDACTED.value
        )
        comms, tk_lbls, eff_risk, eff_src_type, living_priv, extra_tr, syn_checks = (
            _collect_assertion_governance(session, asrt, cur_rev)
        )
        summary = cur_rev.summary_statement if cur_rev else asrt.predicate
        digest = (
            cur_rev.canonical_sha256
            if cur_rev
            else hashlib.sha256(asrt.ark_id.encode("utf-8")).hexdigest()
        )
        authors = (
            _dedup_preserve_order(
                [cur_rev.created_by, *([cur_rev.reviewed_by] if cur_rev.reviewed_by else [])]
            )
            if cur_rev
            else ["Sonderance Curatorial Collective"]
        )
        return _ResolvedCitableTarget(
            ark_id=asrt.ark_id,
            is_tombstoned=is_tomb,
            tombstone_title=f"Tombstoned Historical Assertion ({asrt.ark_id})",
            tombstoned_at=asrt.tombstoned_at or asrt.created_at,
            tombstone_reason=asrt.tombstone_reason or "REDACTED",
            item_type="entry-encyclopedia",
            title=f"Historical Assertion: {summary[:96]}",
            authors=authors,
            issued_dt=asrt.created_at,
            version=str(asrt.latest_version_number),
            sha256_digest=digest,
            methodology=f"Predicate={asrt.predicate}; State={asrt.publication_state}",
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=syn_checks,
            stewardship_communities=comms,
            tk_bc_labels=tk_lbls,
            risk_tier=eff_risk,
            source_type=eff_src_type,
            is_living_private_person=living_priv,
            extra_trauma_gate=extra_tr,
        )

    # 3. SourceArtifact
    src = session.scalar(select(SourceArtifact).where(SourceArtifact.ark_id == clean_ark))
    if src is not None:
        return _ResolvedCitableTarget(
            ark_id=src.ark_id,
            is_tombstoned=src.tombstoned_at is not None,
            tombstone_title=f"Tombstoned Archival Source ({src.ark_id})",
            tombstoned_at=src.tombstoned_at,
            tombstone_reason=src.tombstone_reason or "REDACTED",
            item_type="webpage",
            title=src.title,
            authors=[src.holding_institution or "Archival Custodian"],
            issued_dt=src.ingested_at,
            version="1",
            sha256_digest=src.content_sha256,
            methodology=(
                f"SourceType={src.source_type}; ReportedEDTF={src.reported_edtf}; "
                f"Rights={src.copyright_status_uri}"
            ),
            license_uri=src.copyright_status_uri or _DEFAULT_LICENSE_URI,
            synthetic_checks=[(src.is_synthetic, src.uri, src.id)],
            stewardship_communities=list(src.stewardship_communities_json or []),
            tk_bc_labels=list(src.tk_bc_labels_json or []),
            risk_tier=src.risk_tier,
            source_type=src.source_type,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 4. EvidenceSpan (inherits stewardship & tombstoning from parent SourceArtifact)
    span = session.scalar(select(EvidenceSpan).where(EvidenceSpan.ark_id == clean_ark))
    if span is not None:
        parent_src = session.get(SourceArtifact, span.source_id)
        is_tomb = parent_src is not None and parent_src.tombstoned_at is not None
        if span.char_start is not None and span.char_end is not None:
            locator = f"chars {span.char_start}..{span.char_end}"
        elif span.iiif_xywh:
            locator = f"IIIF xywh={span.iiif_xywh}"
        else:
            locator = f"sha256:{span.span_sha256[:12]}"
        src_title = parent_src.title if parent_src else "Archival Source"
        syn_checks_span: list[tuple[bool, str | None, uuid.UUID | None]] = (
            [(parent_src.is_synthetic, parent_src.uri, parent_src.id), (parent_src.is_synthetic, None, span.id)]
            if parent_src is not None
            else [(is_synthetic_uuid(span.id), None, span.id)]
        )
        return _ResolvedCitableTarget(
            ark_id=span.ark_id,
            is_tombstoned=is_tomb,
            tombstone_title=f"Tombstoned Archival Evidence Span ({span.ark_id})",
            tombstoned_at=parent_src.tombstoned_at if parent_src else None,
            tombstone_reason=(
                parent_src.tombstone_reason
                if parent_src and parent_src.tombstone_reason
                else "REDACTED"
            ),
            item_type="chapter",
            title=f"Primary Witness Span ({locator}) in {src_title}",
            authors=[parent_src.holding_institution or "Archival Custodian"]
            if parent_src
            else ["Archival Custodian"],
            issued_dt=span.created_at,
            version="1",
            sha256_digest=span.span_sha256,
            methodology=(
                f"SourceARK={parent_src.ark_id if parent_src else 'unknown'}; "
                f"CharOffsets={span.char_start}..{span.char_end}; IIIF={span.iiif_xywh or 'none'}"
            ),
            license_uri=(parent_src.copyright_status_uri if parent_src and parent_src.copyright_status_uri else None)
            or _DEFAULT_LICENSE_URI,
            synthetic_checks=syn_checks_span,
            stewardship_communities=list(parent_src.stewardship_communities_json or [])
            if parent_src
            else [],
            tk_bc_labels=list(parent_src.tk_bc_labels_json or []) if parent_src else [],
            risk_tier=parent_src.risk_tier if parent_src else RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=parent_src.source_type if parent_src else None,
            is_living_private_person=False,
            extra_trauma_gate=bool(span.contains_harmful_historical_language),
        )

    # 5. Entity
    ent = session.scalar(select(Entity).where(Entity.ark_id == clean_ark))
    if ent is not None:
        return _ResolvedCitableTarget(
            ark_id=ent.ark_id,
            is_tombstoned=ent.tombstoned_at is not None,
            tombstone_title=f"Tombstoned Historical Entity ({ent.ark_id})",
            tombstoned_at=ent.tombstoned_at,
            tombstone_reason=ent.tombstone_reason or "REDACTED",
            item_type="entry-encyclopedia",
            title=f"{ent.canonical_label} ({ent.entity_type})",
            authors=["Sonderance Historical Entity Registry"],
            issued_dt=ent.created_at,
            version="1",
            sha256_digest=hashlib.sha256(ent.ark_id.encode("utf-8")).hexdigest(),
            methodology=f"EntityType={ent.entity_type}; Wikidata={ent.wikidata_qid or 'unlinked'}",
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(ent.is_synthetic, None, ent.id)],
            stewardship_communities=list(ent.stewardship_communities_json or []),
            tk_bc_labels=[],
            risk_tier=ent.risk_tier,
            source_type=None,
            is_living_private_person=bool(
                ent.is_living_person and ent.entity_type != "PUBLIC_OFFICIAL"
            ),
            extra_trauma_gate=False,
        )

    # 6. Place
    place = session.scalar(select(Place).where(Place.ark_id == clean_ark))
    if place is not None:
        return _ResolvedCitableTarget(
            ark_id=place.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="entry-encyclopedia",
            title=f"Historical Gazetteer Place: {place.canonical_name} (Class {place.feature_class})",
            authors=["Sonderance Historical Gazetteer"],
            issued_dt=place.created_at,
            version="1",
            sha256_digest=canonical_sha256(
                {
                    "ark_id": place.ark_id,
                    "canonical_name": place.canonical_name,
                    "feature_class": place.feature_class,
                }
            ),
            methodology=(
                f"FeatureClass={place.feature_class}; "
                f"AttestedNames={len(place.attested_names_json or [])}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(place.id), None, place.id)],
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 7. SkosConcept
    concept = session.scalar(select(SkosConcept).where(SkosConcept.ark_id == clean_ark))
    if concept is not None:
        return _ResolvedCitableTarget(
            ark_id=concept.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="entry-encyclopedia",
            title=(
                f"Controlled Vocabulary Concept: {concept.pref_label_en} "
                f"[{concept.scheme_code}:{concept.concept_slug}]"
            ),
            authors=["Sonderance SKOS-XL Terminology Stewardship"],
            issued_dt=_extract_uuid7_or_default_dt(concept.id),
            version="1",
            sha256_digest=canonical_sha256(
                {
                    "ark_id": concept.ark_id,
                    "scheme_code": concept.scheme_code,
                    "concept_slug": concept.concept_slug,
                    "pref_label_en": concept.pref_label_en,
                }
            ),
            methodology=(
                f"Scheme={concept.scheme_code}; Slug={concept.concept_slug}; "
                f"LabelsXL={len(concept.labels_xl_json or [])}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(concept.id), None, concept.id)],
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 8. HistoricalRelationship
    rel = session.scalar(
        select(HistoricalRelationship).where(HistoricalRelationship.ark_id == clean_ark)
    )
    if rel is not None:
        from_ent = session.get(Entity, rel.from_entity_id)
        to_ent = session.get(Entity, rel.to_entity_id)
        from_lbl = from_ent.canonical_label if from_ent else str(rel.from_entity_id)
        to_lbl = to_ent.canonical_label if to_ent else str(rel.to_entity_id)
        ent_comms, ent_tiers, living_priv, ent_syn = _collect_entity_governance(
            session, (rel.from_entity_id, rel.to_entity_id)
        )
        return _ResolvedCitableTarget(
            ark_id=rel.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="entry-encyclopedia",
            title=f"Historical Relationship ({rel.relation_type}): {from_lbl} -> {to_lbl}",
            authors=["Sonderance Relational Knowledge Graph"],
            issued_dt=rel.created_at,
            version="1",
            sha256_digest=canonical_sha256(
                {
                    "ark_id": rel.ark_id,
                    "relation_type": rel.relation_type,
                    "semantics": rel.relationship_semantics,
                    "rationale": rel.rationale,
                }
            ),
            methodology=(
                f"Semantics={rel.relationship_semantics}; "
                f"ValidEDTF={rel.valid_edtf or 'unspecified'}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(rel.id), None, rel.id), *ent_syn],
            stewardship_communities=ent_comms,
            tk_bc_labels=[],
            risk_tier=_max_risk_tier(ent_tiers),
            source_type=None,
            is_living_private_person=living_priv,
            extra_trauma_gate=False,
        )

    # 9. ConnectionHypothesisRecord
    hyp = session.scalar(
        select(ConnectionHypothesisRecord).where(ConnectionHypothesisRecord.ark_id == clean_ark)
    )
    if hyp is not None:
        ent_comms, ent_tiers, living_priv, ent_syn = _collect_entity_governance(
            session, (hyp.from_entity_id, hyp.to_entity_id)
        )
        return _ResolvedCitableTarget(
            ark_id=hyp.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="report",
            title=f"Connection Hypothesis ({hyp.connection_class}): {hyp.title}",
            authors=["Sonderance Connection Discovery Engine"],
            issued_dt=hyp.created_at,
            version="1",
            sha256_digest=canonical_sha256(
                {
                    "ark_id": hyp.ark_id,
                    "connection_class": hyp.connection_class,
                    "title": hyp.title,
                    "falsification_criteria": hyp.falsification_criteria,
                }
            ),
            methodology=(
                f"Class={hyp.connection_class}; Status={hyp.status}; "
                f"Divergences={len(hyp.structural_divergences_json or [])}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(hyp.id), None, hyp.id), *ent_syn],
            stewardship_communities=ent_comms,
            tk_bc_labels=[],
            risk_tier=_max_risk_tier(ent_tiers),
            source_type=None,
            is_living_private_person=living_priv,
            extra_trauma_gate=False,
        )

    # 10. StatisticalDataset
    ds = session.scalar(select(StatisticalDataset).where(StatisticalDataset.ark_id == clean_ark))
    if ds is not None:
        return _ResolvedCitableTarget(
            ark_id=ds.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="dataset",
            title=ds.title,
            authors=["Sonderance Societal Dynamics Infrastructure"],
            issued_dt=ds.created_at,
            version=ds.version,
            sha256_digest=ds.parquet_sha256,
            methodology=(
                f"Unit={ds.unit_of_analysis}; Denominator={ds.denominator_methodology}; "
                f"Missingness={ds.missingness_regime}"
            ),
            license_uri=ds.license_uri or _DEFAULT_LICENSE_URI,
            synthetic_checks=[(ds.is_synthetic, None, ds.id)],
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 11. AnalyticalRun
    run = session.scalar(select(AnalyticalRun).where(AnalyticalRun.ark_id == clean_ark))
    if run is not None:
        parent_ds = session.get(StatisticalDataset, run.dataset_id)
        run_syn: list[tuple[bool, str | None, uuid.UUID | None]] = [
            (is_synthetic_uuid(run.id), None, run.id)
        ]
        if parent_ds is not None:
            run_syn.append((parent_ds.is_synthetic, None, parent_ds.id))
        return _ResolvedCitableTarget(
            ark_id=run.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="report",
            title=f"Reproducible Analytical Run ({run.method_family}): {run.research_question[:80]}",
            authors=["Sonderance Societal Dynamics Engine"],
            issued_dt=run.created_at,
            version=run.code_version,
            sha256_digest=run.canonical_sha256,
            methodology=(
                f"Method={run.method_family}; EpistemicRung={run.epistemic_rung}; "
                f"SpecSHA256={run.spec_sha256}"
            ),
            license_uri=(parent_ds.license_uri if parent_ds and parent_ds.license_uri else None)
            or _DEFAULT_LICENSE_URI,
            synthetic_checks=run_syn,
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 12. ForecastRegistration
    fc = session.scalar(
        select(ForecastRegistration).where(ForecastRegistration.ark_id == clean_ark)
    )
    if fc is not None:
        parent_ds = session.get(StatisticalDataset, fc.dataset_id)
        fc_syn: list[tuple[bool, str | None, uuid.UUID | None]] = [
            (is_synthetic_uuid(fc.id), None, fc.id)
        ]
        if parent_ds is not None:
            fc_syn.append((parent_ds.is_synthetic, None, parent_ds.id))
        label = (
            "Pre-Registered Probabilistic Forecast"
            if fc.eligibility_gate_passed
            else "Methodological Forecast Abstention & Bounds"
        )
        return _ResolvedCitableTarget(
            ark_id=fc.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="report",
            title=f"{label}: {fc.target_quantity} ({fc.geographic_scope})",
            authors=["Sonderance Forecasting & Partial-ID Registry"],
            issued_dt=fc.preregistered_at,
            version="1",
            sha256_digest=fc.preregistration_sha256,
            methodology=(
                f"Training={fc.training_period}; Horizon={fc.horizon_periods}; "
                f"GatePassed={fc.eligibility_gate_passed}"
            ),
            license_uri=(parent_ds.license_uri if parent_ds and parent_ds.license_uri else None)
            or _DEFAULT_LICENSE_URI,
            synthetic_checks=fc_syn,
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 13. ResearchTask
    task = session.scalar(select(ResearchTask).where(ResearchTask.ark_id == clean_ark))
    if task is not None:
        ent_comms, ent_tiers, living_priv, ent_syn = _collect_entity_governance(
            session, (task.target_entity_id,)
        )
        return _ResolvedCitableTarget(
            ark_id=task.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="report",
            title=f"Open Historical Research Task ({task.gap_category}): {task.title}",
            authors=["Sonderance Active Discovery Queue"],
            issued_dt=task.created_at,
            version="1",
            sha256_digest=canonical_sha256(
                {
                    "ark_id": task.ark_id,
                    "gap_category": task.gap_category,
                    "title": task.title,
                }
            ),
            methodology=(
                f"GapCategory={task.gap_category}; Status={task.status}; "
                f"PriorityScore={task.priority_score:.4f}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(task.id), None, task.id), *ent_syn],
            stewardship_communities=ent_comms,
            tk_bc_labels=[],
            risk_tier=_max_risk_tier(ent_tiers),
            source_type=None,
            is_living_private_person=living_priv,
            extra_trauma_gate=False,
        )

    # 14. ContributionRecord (CommunityContribution)
    contrib = session.scalar(
        select(ContributionRecord).where(ContributionRecord.ark_id == clean_ark)
    )
    if contrib is not None:
        payload = contrib.payload_json if isinstance(contrib.payload_json, dict) else {}
        summary_hint = str(
            payload.get("title") or payload.get("summary_statement") or contrib.ark_id
        )[:80]
        raw_comms = payload.get("stewardship_communities")
        contrib_comms = [str(c) for c in raw_comms] if isinstance(raw_comms, list) else []
        raw_tk = payload.get("tk_bc_labels")
        contrib_tk = [str(lbl) for lbl in raw_tk] if isinstance(raw_tk, list) else []
        return _ResolvedCitableTarget(
            ark_id=contrib.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="report",
            title=f"Community Contribution ({contrib.contribution_type}): {summary_hint}",
            authors=[contrib.contributor_id],
            issued_dt=contrib.submitted_at,
            version="1",
            sha256_digest=canonical_sha256(
                {
                    "ark_id": contrib.ark_id,
                    "contribution_type": contrib.contribution_type,
                    "contributor_id": contrib.contributor_id,
                    "payload": payload,
                }
            ),
            methodology=(
                f"ContributionType={contrib.contribution_type}; Status={contrib.status}; "
                f"RiskTier={contrib.risk_tier}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(contrib.id), None, contrib.id)],
            stewardship_communities=contrib_comms,
            tk_bc_labels=contrib_tk,
            risk_tier=contrib.risk_tier,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 15. PublicationSnapshot
    snap = session.scalar(
        select(PublicationSnapshot).where(PublicationSnapshot.ark_id == clean_ark)
    )
    if snap is not None:
        return _ResolvedCitableTarget(
            ark_id=snap.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="dataset",
            title=f"{snap.title} (Edition {snap.edition_tag})",
            authors=list(snap.responsible_contributors_json or ["Sonderance Editorial Collective"]),
            issued_dt=snap.published_at,
            version=snap.edition_tag,
            sha256_digest=snap.merkle_root_sha256,
            methodology=f"Salted Envelope Merkle Root SHA-256={snap.merkle_root_sha256}",
            license_uri=snap.license_uri or _DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(snap.id), None, snap.id)],
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 16. SynthesisArtifact
    syn = session.scalar(select(SynthesisArtifact).where(SynthesisArtifact.ark_id == clean_ark))
    if syn is not None:
        return _ResolvedCitableTarget(
            ark_id=syn.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="report",
            title=f"{syn.title} ({syn.modality})",
            authors=["Sonderance Understanding Compiler"],
            issued_dt=syn.created_at,
            version="1",
            sha256_digest=syn.canonical_sha256,
            methodology=f"Modality={syn.modality}; Freshness={syn.freshness_status}",
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(is_synthetic_uuid(syn.id), None, syn.id)],
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 17. SpatialCrosswalk
    xwalk = session.scalar(select(SpatialCrosswalk).where(SpatialCrosswalk.ark_id == clean_ark))
    if xwalk is not None:
        xwalk_uri = (
            xwalk.source_uri
            if (not xwalk.is_synthetic or is_synthetic_uri(xwalk.source_uri))
            else None
        )
        return _ResolvedCitableTarget(
            ark_id=xwalk.ark_id,
            is_tombstoned=False,
            tombstone_title="",
            tombstoned_at=None,
            tombstone_reason="",
            item_type="dataset",
            title=xwalk.title,
            authors=["Sonderance Spatial Boundary Crosswalk Registry"],
            issued_dt=xwalk.created_at,
            version=xwalk.version,
            sha256_digest=xwalk.canonical_sha256,
            methodology=(
                f"SourceRegime={xwalk.source_geography_regime}; "
                f"TargetRegime={xwalk.target_geography_regime}; "
                f"Weighting={xwalk.weighting_method}; ValidEDTF={xwalk.valid_edtf}"
            ),
            license_uri=xwalk.license_uri or _DEFAULT_LICENSE_URI,
            synthetic_checks=[(xwalk.is_synthetic, xwalk_uri, xwalk.id)],
            stewardship_communities=[],
            tk_bc_labels=[],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type=None,
            is_living_private_person=False,
            extra_trauma_gate=False,
        )

    # 18. CaseClassificationProfile
    cprof = session.scalar(
        select(CaseClassificationProfile).where(CaseClassificationProfile.ark_id == clean_ark)
    )
    if cprof is not None:
        parent_ent = session.get(Entity, cprof.event_entity_id)
        ent_label = parent_ent.canonical_label if parent_ent else str(cprof.event_entity_id)
        is_tomb = parent_ent is not None and parent_ent.tombstoned_at is not None
        ent_comms, ent_tiers, living_priv, ent_syn = _collect_entity_governance(
            session, (cprof.event_entity_id,)
        )
        return _ResolvedCitableTarget(
            ark_id=cprof.ark_id,
            is_tombstoned=is_tomb,
            tombstone_title=f"Tombstoned Case Classification Profile ({cprof.ark_id})",
            tombstoned_at=parent_ent.tombstoned_at if parent_ent else None,
            tombstone_reason=(
                parent_ent.tombstone_reason
                if parent_ent and parent_ent.tombstone_reason
                else "REDACTED"
            ),
            item_type="report",
            title=(
                f"Multi-Factor Case Classification Profile: {ent_label} "
                f"[{cprof.scale_stratum} · {cprof.media_salience_tier}]"
            ),
            authors=["Sonderance Case Taxonomy & Completeness Registry"],
            issued_dt=cprof.created_at,
            version="1",
            sha256_digest=cprof.canonical_sha256,
            methodology=(
                f"Scale={cprof.scale_stratum}; LegalPosture={cprof.legal_track_posture}; "
                f"Salience={cprof.media_salience_tier}; Missingness={cprof.missingness_regime}; "
                f"CaptureSig={cprof.capture_signature}; "
                f"ObservedRatio={cprof.observed_dimension_ratio:.4f}; "
                f"EntropyBits={cprof.record_uncertainty_entropy_bits:.4f}"
            ),
            license_uri=_DEFAULT_LICENSE_URI,
            synthetic_checks=[(cprof.is_synthetic, None, cprof.id), *ent_syn],
            stewardship_communities=ent_comms,
            tk_bc_labels=[],
            risk_tier=_max_risk_tier(ent_tiers),
            source_type=None,
            is_living_private_person=living_priv,
            extra_trauma_gate=False,
        )

    raise KeyError(f"No citable Sonderance knowledge object found for ARK: {clean_ark}")


def generate_citation_bundle(
    session: Session,
    *,
    ark_id: str,
    base_url: str = _DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Generate CSL-JSON, BibTeX, RIS, APA-7th, COinS, and LOUD JSON-LD 1.1 citations by ARK."""
    clean_base = _normalize_base_url(base_url)
    target = _lookup_citable_target(session, ark_id)
    if target.is_tombstoned:
        return _tombstone_citation_response(
            ark_id=target.ark_id,
            title=target.tombstone_title,
            tombstoned_at=target.tombstoned_at or datetime.now(UTC),
            reason=target.tombstone_reason,
            base_url=clean_base,
        )

    orcid_uris = _resolve_orcid_author_uris(session, target.authors)
    return _build_standard_citations(
        ark_id=target.ark_id,
        item_type=target.item_type,
        title=target.title,
        authors=target.authors,
        issued_dt=target.issued_dt,
        version=target.version,
        sha256_digest=target.sha256_digest,
        methodology=target.methodology,
        base_url=clean_base,
        license_uri=target.license_uri,
        orcid_author_uris=orcid_uris,
    )


def _tombstone_citation_response(
    *,
    ark_id: str,
    title: str,
    tombstoned_at: datetime,
    reason: str,
    base_url: str = _DEFAULT_BASE_URL,
) -> dict[str, Any]:
    clean_base = _normalize_base_url(base_url)
    dt_utc = (
        tombstoned_at.astimezone(UTC)
        if tombstoned_at.tzinfo
        else tombstoned_at.replace(tzinfo=UTC)
    )
    persistent_url = f"{clean_base}/{ark_id}"
    return {
        "ark_id": ark_id,
        "status": "TOMBSTONED_REDACTED",
        "coar_tombstone": {
            "@context": "https://www.w3.org/ns/activitystreams",
            "type": "Tombstone",
            "id": persistent_url,
            "name": title,
            "deleted": dt_utc.isoformat(),
            "summary": reason,
        },
        "apa_citation": (
            f"{title}. [Record tombstoned on {dt_utc.date().isoformat()}: {reason}]. "
            f"{persistent_url}"
        ),
    }


def _sanitize_single_line(text: str) -> str:
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())


def _build_coins_context_object(
    *,
    ark_id: str,
    persistent_url: str,
    title: str,
    authors: list[str],
    issued_iso: str,
    item_type: str,
    license_uri: str | None,
) -> str:
    """Build URL-encoded NISO Z39.88-2004 OpenURL ContextObject for Zotero COinS."""
    pairs: list[tuple[str, str]] = [
        ("ctx_ver", "Z39.88-2004"),
        ("rft_val_fmt", "info:ofi/fmt:kev:mtx:dc"),
        ("rfr_id", "info:sid/sonderance.org"),
        ("rft.title", title),
    ]
    for author in authors:
        pairs.append(("rft.creator", author))
    pairs.extend(
        [
            ("rft.publisher", _PUBLISHER_NAME),
            ("rft.date", issued_iso),
            ("rft.type", item_type),
            ("rft.identifier", persistent_url),
            ("rft.identifier", ark_id),
        ]
    )
    if license_uri:
        pairs.append(("rft.rights", license_uri))
    return urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote)


def _build_standard_citations(
    *,
    ark_id: str,
    item_type: str,
    title: str,
    authors: list[str],
    issued_dt: datetime,
    version: str,
    sha256_digest: str,
    methodology: str,
    base_url: str = _DEFAULT_BASE_URL,
    license_uri: str | None = _DEFAULT_LICENSE_URI,
    orcid_author_uris: list[str] | None = None,
) -> dict[str, Any]:
    clean_base = _normalize_base_url(base_url)
    dt_utc = issued_dt.astimezone(UTC) if issued_dt.tzinfo else issued_dt.replace(tzinfo=UTC)
    year = dt_utc.year
    issued_iso = dt_utc.date().isoformat()
    persistent_url = f"{clean_base}/{ark_id}"
    clean_title = _sanitize_single_line(title)
    clean_authors = [_sanitize_single_line(a) for a in authors if a.strip()] or [
        "Sonderance Curatorial Collective"
    ]
    resolved_orcids = list(orcid_author_uris or [])
    cite_key = "sonderance_" + hashlib.sha256(ark_id.encode("utf-8")).hexdigest()[:10]

    csl_json = {
        "id": ark_id,
        "type": item_type,
        "title": clean_title,
        "author": [{"literal": a} for a in clean_authors],
        "issued": {"date-parts": [[dt_utc.year, dt_utc.month, dt_utc.day]]},
        "publisher": _PUBLISHER_NAME,
        "version": version,
        "URL": persistent_url,
        "note": f"{methodology}; Content-SHA256={sha256_digest[:16]}...",
    }

    author_bib = " and ".join(clean_authors)
    bibtex = (
        f"@misc{{{cite_key},\n"
        f"  author = {{{author_bib}}},\n"
        f"  title = {{{clean_title}}},\n"
        f"  year = {{{year}}},\n"
        f"  version = {{{version}}},\n"
        f"  publisher = {{Sonderance}},\n"
        f"  howpublished = {{\\url{{{persistent_url}}}}},\n"
        f"  note = {{ARK: {ark_id}; SHA256: {sha256_digest}}}\n"
        f"}}"
    )

    ris_type = _CSL_TO_RIS_TYPE.get(item_type, "ELEC")
    ris_lines = [
        f"TY  - {ris_type}",
        f"TI  - {clean_title}",
        *[f"AU  - {a}" for a in clean_authors],
        f"PY  - {year}",
        f"DA  - {dt_utc.strftime('%Y/%m/%d')}",
        f"PB  - {_PUBLISHER_NAME}",
        f"ET  - {version}",
        f"UR  - {persistent_url}",
        f"N1  - ARK: {ark_id}; SHA256: {sha256_digest}",
        "ER  - ",
    ]
    ris = "\n".join(ris_lines)

    apa = (
        f"{', '.join(clean_authors)} ({year}). {clean_title} (Version {version}). "
        f"Sonderance. {persistent_url} (SHA-256: {sha256_digest[:12]})"
    )

    loud_jsonld: dict[str, Any] = {
        "@context": [
            "https://www.w3.org/ns/anno.jsonld",
            {"prov": "http://www.w3.org/ns/prov#", "dcterms": "http://purl.org/dc/terms/"},
        ],
        "id": persistent_url,
        "type": "prov:Entity",
        "dcterms:identifier": ark_id,
        "dcterms:title": clean_title,
        "dcterms:hasVersion": version,
        "prov:generatedAtTime": dt_utc.isoformat(),
        "prov:wasAttributedTo": clean_authors,
        "content_sha256": sha256_digest,
        "methodology_summary": methodology,
    }
    if license_uri:
        loud_jsonld["dcterms:license"] = license_uri

    coins_ctx = _build_coins_context_object(
        ark_id=ark_id,
        persistent_url=persistent_url,
        title=clean_title,
        authors=clean_authors,
        issued_iso=issued_iso,
        item_type=item_type,
        license_uri=license_uri,
    )

    return {
        "ark_id": ark_id,
        "status": "ACTIVE",
        "persistent_url": persistent_url,
        "item_type": item_type,
        "title": clean_title,
        "authors": clean_authors,
        "issued_iso": issued_iso,
        "license_uri": license_uri,
        "orcid_author_uris": resolved_orcids,
        "version": version,
        "content_sha256": sha256_digest,
        "csl_json": csl_json,
        "bibtex": bibtex,
        "ris": ris,
        "apa": apa,
        "loud_jsonld": loud_jsonld,
        "coins_context_object": coins_ctx,
    }


def build_fair_signposting_links(
    bundle: dict[str, Any],
    *,
    base_url: str = _DEFAULT_BASE_URL,
) -> tuple[str, dict[str, Any]]:
    """Build FAIR Signposting Level 1 RFC 8574 HTTP `Link` header & Level 2 RFC 9264 Linkset."""
    clean_base = _normalize_base_url(base_url)
    ark_id = _normalize_ark_id(str(bundle["ark_id"]))
    if base_url != _DEFAULT_BASE_URL or not bundle.get("persistent_url"):
        persistent_url = f"{clean_base}/{ark_id}"
    else:
        persistent_url = str(bundle["persistent_url"]).rstrip("/")

    item_type = str(bundle.get("item_type") or "")
    schema_type_uri = (
        "https://schema.org/Dataset"
        if item_type == "dataset"
        else "https://schema.org/CreativeWork"
    )
    prov_type_uri = "http://www.w3.org/ns/prov#Entity"

    describedby_targets: list[dict[str, str]] = [
        {
            "href": f"{persistent_url}?format=csl",
            "type": "application/vnd.citationstyles.csl+json",
        },
        {
            "href": f"{persistent_url}?format=bibtex",
            "type": "application/x-bibtex",
        },
        {
            "href": f"{persistent_url}?format=ris",
            "type": "application/x-research-info-systems",
        },
        {
            "href": f"{persistent_url}?format=jsonld",
            "type": "application/ld+json",
        },
    ]
    linkset_href = f"{persistent_url}?format=linkset"

    header_parts: list[str] = [
        f'<{persistent_url}>; rel="cite-as"',
        f'<{schema_type_uri}>; rel="type"',
        f'<{prov_type_uri}>; rel="type"',
    ]
    for desc in describedby_targets:
        header_parts.append(
            f'<{desc["href"]}>; rel="describedby"; type="{desc["type"]}"'
        )
    header_parts.append(f'<{linkset_href}>; rel="linkset"; type="application/linkset+json"')

    orcid_uris = [str(u) for u in (bundle.get("orcid_author_uris") or []) if str(u).strip()]
    for orcid_uri in orcid_uris:
        header_parts.append(f'<{orcid_uri}>; rel="author"')

    license_uri_raw = bundle.get("license_uri")
    license_uri = str(license_uri_raw).strip() if license_uri_raw else ""
    if license_uri:
        header_parts.append(f'<{license_uri}>; rel="license"')

    linkset_entry: dict[str, Any] = {
        "anchor": persistent_url,
        "cite-as": [{"href": persistent_url}],
        "type": [{"href": schema_type_uri}, {"href": prov_type_uri}],
        "describedby": describedby_targets,
        "linkset": [{"href": linkset_href, "type": "application/linkset+json"}],
    }
    if orcid_uris:
        linkset_entry["author"] = [{"href": u} for u in orcid_uris]
    if license_uri:
        linkset_entry["license"] = [{"href": license_uri}]

    return ", ".join(header_parts), {"linkset": [linkset_entry]}


def negotiate_ark_media_type(
    accept_header: str | None = None,
    format_override: str | None = None,
) -> str:
    """Negotiate canonical ARK representation media type from `?format=` override or HTTP `Accept`."""
    if format_override is not None and format_override.strip():
        key = format_override.strip().lower()
        resolved = _FORMAT_OVERRIDE_TO_MEDIA_TYPE.get(key)
        if resolved is None:
            raise ValueError(f"Unsupported ARK format override: {format_override!r}")
        return resolved

    if accept_header is None or not accept_header.strip():
        return "application/json"

    parsed_ranges: list[tuple[str, str, int, float]] = []
    for raw_clause in accept_header.split(","):
        clause = raw_clause.strip()
        if not clause:
            continue
        segments = [seg.strip() for seg in clause.split(";")]
        media_range = segments[0].lower()
        if "/" not in media_range:
            continue
        r_type, r_sub = media_range.split("/", 1)
        r_type = r_type.strip()
        r_sub = r_sub.strip()

        q_val = 1.0
        for param in segments[1:]:
            if param.lower().startswith("q="):
                try:
                    q_val = float(param[2:].strip())
                except ValueError:
                    q_val = 0.0
                break
        if q_val < 0.0:
            q_val = 0.0
        elif q_val > 1.0:
            q_val = 1.0

        if r_type == "*" and r_sub == "*":
            specificity = 0
        elif r_sub == "*":
            specificity = 1
        else:
            specificity = 2
        parsed_ranges.append((r_type, r_sub, specificity, q_val))

    if not parsed_ranges:
        return "application/json"

    best_media: str | None = None
    best_score: tuple[float, int, int] = (-1.0, -1, 1)

    for pref_idx, (canonical_media, aliases) in enumerate(_NEGOTIABLE_MEDIA_CANDIDATES):
        cand_best_match: tuple[int, float] | None = None
        for alias in aliases:
            c_type, c_sub = alias.split("/", 1)
            for r_type, r_sub, specificity, q_val in parsed_ranges:
                matches = (
                    (r_type == "*" and r_sub == "*")
                    or (r_type == c_type and r_sub == "*")
                    or (r_type == c_type and r_sub == c_sub)
                )
                if not matches:
                    continue
                match_key = (specificity, q_val)
                if cand_best_match is None or match_key > cand_best_match:
                    cand_best_match = match_key

        if cand_best_match is not None:
            matched_spec, matched_q = cand_best_match
            if matched_q > 0.0:
                score = (matched_q, matched_spec, -pref_idx)
                if score > best_score:
                    best_score = score
                    best_media = canonical_media

    return best_media or "application/json"


def _safe_jsonld_for_html_script(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    return raw.replace("</", "<\\/").replace("<!--", "<\\!--")


def _render_tombstone_html(tombstone_bundle: dict[str, Any]) -> str:
    ark_id = str(tombstone_bundle["ark_id"])
    coar = dict(tombstone_bundle["coar_tombstone"])
    apa_citation = str(tombstone_bundle["apa_citation"])

    esc_ark = html.escape(ark_id, quote=True)
    esc_name = html.escape(str(coar.get("name", f"Tombstoned Record ({ark_id})")), quote=True)
    esc_id = html.escape(str(coar.get("id", "")), quote=True)
    esc_deleted = html.escape(str(coar.get("deleted", "")), quote=True)
    esc_summary = html.escape(str(coar.get("summary", "REDACTED")), quote=True)
    esc_apa = html.escape(apa_citation, quote=True)
    script_jsonld = _safe_jsonld_for_html_script(coar)

    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <meta name="robots" content="noindex">\n'
        f"  <title>{esc_name} — 410 Gone (COAR Tombstone)</title>\n"
        "  <style>\n"
        "    body { font-family: Georgia, serif; max-width: 48rem; margin: 2.5rem auto; "
        "padding: 0 1.25rem; color: #1f2421; background: #faf9f6; line-height: 1.6; }\n"
        "    .folio { border: 1px solid #cfc9be; background: #ffffff; padding: 1.75rem 2rem; }\n"
        "    .badge { display: inline-block; font-family: monospace; font-size: 0.85rem; "
        "background: #5c1f1f; color: #ffffff; padding: 0.2rem 0.55rem; }\n"
        "    dt { font-weight: bold; margin-top: 0.75rem; }\n"
        "    dd { margin-left: 0; font-family: monospace; word-break: break-all; }\n"
        "  </style>\n"
        '  <script type="application/ld+json">\n'
        f"{script_jsonld}\n"
        "  </script>\n"
        "</head>\n"
        "<body>\n"
        '  <main class="folio">\n'
        '    <span class="badge">HTTP 410 GONE — COAR TOMBSTONE</span>\n'
        f"    <h1>{esc_name}</h1>\n"
        "    <p>This persistent archival identifier resolves to a formal cryptographic tombstone. "
        "Underlying restricted or withdrawn content has been shredded in accordance with "
        "archival ethics, privacy, or community stewardship governance.</p>\n"
        "    <dl>\n"
        "      <dt>Persistent ARK</dt>\n"
        f"      <dd>{esc_ark}</dd>\n"
        "      <dt>Canonical URI</dt>\n"
        f"      <dd>{esc_id}</dd>\n"
        "      <dt>Tombstoned Timestamp (UTC)</dt>\n"
        f"      <dd>{esc_deleted}</dd>\n"
        "      <dt>Governance Reason</dt>\n"
        f"      <dd>{esc_summary}</dd>\n"
        "      <dt>Archival Tombstone Citation</dt>\n"
        f"      <dd>{esc_apa}</dd>\n"
        "    </dl>\n"
        "  </main>\n"
        "</body>\n"
        "</html>\n"
    )


def _render_scholarly_folio_html(
    bundle: dict[str, Any],
    *,
    attribution_notices: tuple[str, ...] = (),
) -> str:
    ark_id = str(bundle["ark_id"])
    persistent_url = str(bundle["persistent_url"])
    title = str(bundle["title"])
    item_type = str(bundle["item_type"])
    authors = [str(a) for a in (bundle.get("authors") or [])]
    issued_iso = str(bundle["issued_iso"])
    version = str(bundle["version"])
    content_sha256 = str(bundle["content_sha256"])
    license_uri = str(bundle.get("license_uri") or "")
    orcid_uris = [str(u) for u in (bundle.get("orcid_author_uris") or [])]
    apa = str(bundle["apa"])
    bibtex = str(bundle["bibtex"])
    ris = str(bundle["ris"])
    coins_ctx = str(bundle["coins_context_object"])
    loud_jsonld = dict(bundle["loud_jsonld"])

    esc_ark = html.escape(ark_id, quote=True)
    esc_url = html.escape(persistent_url, quote=True)
    esc_title = html.escape(title, quote=True)
    esc_type = html.escape(item_type, quote=True)
    esc_date = html.escape(issued_iso, quote=True)
    esc_ver = html.escape(version, quote=True)
    esc_sha = html.escape(content_sha256, quote=True)
    esc_license = html.escape(license_uri, quote=True)
    esc_pub = html.escape(_PUBLISHER_NAME, quote=True)
    esc_apa = html.escape(apa, quote=True)
    esc_bib = html.escape(bibtex, quote=True)
    esc_ris = html.escape(ris, quote=True)
    esc_coins = html.escape(coins_ctx, quote=True)

    citation_author_metas = "\n".join(
        f'  <meta name="citation_author" content="{html.escape(a, quote=True)}">'
        for a in authors
    )
    dc_creator_metas = "\n".join(
        f'  <meta name="DC.creator" content="{html.escape(a, quote=True)}">'
        for a in authors
    )
    orcid_head_links = "\n".join(
        f'  <link rel="author" href="{html.escape(u, quote=True)}">' for u in orcid_uris
    )
    license_head_link = (
        f'  <link rel="license" href="{esc_license}">\n' if license_uri else ""
    )
    dc_rights_meta = (
        f'  <meta name="DC.rights" content="{esc_license}">\n' if license_uri else ""
    )

    authors_display = ", ".join(html.escape(a, quote=True) for a in authors)
    orcid_body_html = ""
    if orcid_uris:
        orcid_items = "".join(
            f'<li><a href="{html.escape(u, quote=True)}">{html.escape(u, quote=True)}</a></li>'
            for u in orcid_uris
        )
        orcid_body_html = f"      <dt>Verified Steward ORCID iDs</dt>\n      <dd><ul>{orcid_items}</ul></dd>\n"

    notices_html = ""
    if attribution_notices:
        notice_items = "".join(
            f"<li>{html.escape(n, quote=True)}</li>" for n in attribution_notices
        )
        notices_html = (
            '    <section class="notices" aria-label="Community Stewardship Notices">\n'
            "      <h2>Community Stewardship &amp; Attribution</h2>\n"
            f"      <ul>{notice_items}</ul>\n"
            "    </section>\n"
        )

    script_jsonld = _safe_jsonld_for_html_script(loud_jsonld)

    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"  <title>{esc_title} — Sonderance Persistent ARK Folio</title>\n"
        f'  <meta name="citation_title" content="{esc_title}">\n'
        f"{citation_author_metas}\n"
        f'  <meta name="citation_publication_date" content="{esc_date}">\n'
        f'  <meta name="citation_online_date" content="{esc_date}">\n'
        f'  <meta name="citation_technical_report_institution" content="{esc_pub}">\n'
        f'  <meta name="citation_publisher" content="{esc_pub}">\n'
        f'  <meta name="citation_public_url" content="{esc_url}">\n'
        f'  <meta name="DC.identifier" content="{esc_ark}">\n'
        f'  <meta name="DC.title" content="{esc_title}">\n'
        f"{dc_creator_metas}\n"
        f'  <meta name="DC.date" content="{esc_date}">\n'
        f'  <meta name="DC.type" content="{esc_type}">\n'
        f"{dc_rights_meta}"
        f'  <link rel="cite-as" href="{esc_url}">\n'
        f'  <link rel="describedby" type="application/vnd.citationstyles.csl+json" href="{esc_url}?format=csl">\n'
        f'  <link rel="describedby" type="application/x-bibtex" href="{esc_url}?format=bibtex">\n'
        f'  <link rel="describedby" type="application/x-research-info-systems" href="{esc_url}?format=ris">\n'
        f'  <link rel="describedby" type="application/ld+json" href="{esc_url}?format=jsonld">\n'
        f'  <link rel="linkset" type="application/linkset+json" href="{esc_url}?format=linkset">\n'
        f"{orcid_head_links + chr(10) if orcid_head_links else ''}"
        f"{license_head_link}"
        "  <style>\n"
        "    body { font-family: Georgia, serif; max-width: 52rem; margin: 2.5rem auto; "
        "padding: 0 1.25rem; color: #1b201e; background: #f8f7f3; line-height: 1.6; }\n"
        "    .folio { border: 1px solid #d4cec3; background: #ffffff; padding: 2rem; }\n"
        "    .kicker { font-family: monospace; font-size: 0.85rem; color: #4a5550; "
        "text-transform: uppercase; letter-spacing: 0.04em; }\n"
        "    h1 { font-size: 1.55rem; margin: 0.4rem 0 1rem; }\n"
        "    h2 { font-size: 1.1rem; margin-top: 1.6rem; border-bottom: 1px solid #e5e0d5; "
        "padding-bottom: 0.25rem; }\n"
        "    dt { font-weight: bold; margin-top: 0.65rem; }\n"
        "    dd { margin-left: 0; }\n"
        "    .mono, pre { font-family: monospace; font-size: 0.88rem; }\n"
        "    pre { background: #f4f2ec; padding: 0.85rem; overflow-x: auto; border: 1px solid #e2ddd2; }\n"
        "    .notices { background: #fbf6ea; border-left: 4px solid #8c6d2f; padding: 0.75rem 1rem; margin: 1rem 0; }\n"
        "  </style>\n"
        '  <script type="application/ld+json">\n'
        f"{script_jsonld}\n"
        "  </script>\n"
        "</head>\n"
        "<body>\n"
        '  <main class="folio">\n'
        f'    <div class="kicker">Sonderance Bibliographic Folio &middot; {esc_type}</div>\n'
        f"    <h1>{esc_title}</h1>\n"
        f"{notices_html}"
        "    <section aria-label=\"Cryptographic Verification Receipt\">\n"
        "      <h2>Cryptographic Verification Receipt</h2>\n"
        "      <dl>\n"
        "        <dt>Persistent ARK Identifier</dt>\n"
        f'        <dd class="mono">{esc_ark}</dd>\n'
        "        <dt>Canonical Persistent URL</dt>\n"
        f'        <dd class="mono"><a href="{esc_url}">{esc_url}</a></dd>\n'
        "        <dt>Responsible Authors / Custodians</dt>\n"
        f"        <dd>{authors_display}</dd>\n"
        f"{orcid_body_html}"
        "        <dt>Version / Edition</dt>\n"
        f'        <dd class="mono">{esc_ver}</dd>\n'
        "        <dt>Issued Date (ISO-8601)</dt>\n"
        f'        <dd class="mono">{esc_date}</dd>\n'
        "        <dt>Content SHA-256 Digest</dt>\n"
        f'        <dd class="mono">{esc_sha}</dd>\n'
        "        <dt>Rights / License URI</dt>\n"
        f'        <dd class="mono">{esc_license or "Unspecified"}</dd>\n'
        "      </dl>\n"
        "    </section>\n"
        "    <section aria-label=\"Formatted Citations\">\n"
        "      <h2>Scholarly Citations</h2>\n"
        "      <dt>APA (7th Edition)</dt>\n"
        f"      <p>{esc_apa}</p>\n"
        "      <dt>BibTeX</dt>\n"
        f"      <pre>{esc_bib}</pre>\n"
        "      <dt>RIS (Zotero / Reference Manager)</dt>\n"
        f"      <pre>{esc_ris}</pre>\n"
        "    </section>\n"
        f'    <span class="Z3988" title="{esc_coins}"></span>\n'
        "  </main>\n"
        "</body>\n"
        "</html>\n"
    )


def resolve_ark_representation(
    session: Session,
    *,
    ark_id: str,
    accept_header: str | None = None,
    format_override: str | None = None,
    base_url: str = _DEFAULT_BASE_URL,
    caller_communities: frozenset[str] = frozenset(),
    caller_roles: frozenset[str] = frozenset(),
    acknowledged_trauma_gate: bool = True,
    allow_synthetic: bool = True,
) -> ResolvedArkPayload:
    """Resolve an ARK into a content-negotiated representation enforcing Ring 0 governance."""
    clean_base = _normalize_base_url(base_url)
    target = _lookup_citable_target(session, ark_id)

    # 1. Synthetic isolation guard (blocks synthetic fixtures when allow_synthetic=False)
    for is_syn, uri_val, rec_id in target.synthetic_checks:
        assert_synthetic_allowed(
            is_synthetic=is_syn,
            uri=uri_val,
            record_id=rec_id,
            allow_synthetic=allow_synthetic,
        )

    negotiated_media = negotiate_ark_media_type(
        accept_header=accept_header,
        format_override=format_override,
    )

    # 2. Tombstone check (410 Gone per COAR Tombstone specification; zero raw payload retained)
    if target.is_tombstoned:
        tomb_bundle = _tombstone_citation_response(
            ark_id=target.ark_id,
            title=target.tombstone_title,
            tombstoned_at=target.tombstoned_at or datetime.now(UTC),
            reason=target.tombstone_reason,
            base_url=clean_base,
        )
        if negotiated_media == "text/html":
            return ResolvedArkPayload(
                ark_id=target.ark_id,
                status_code=410,
                media_type="text/html",
                body=_render_tombstone_html(tomb_bundle),
                headers={
                    "Vary": _ARK_VARY_HEADER,
                    "X-Robots-Tag": "noindex",
                },
            )
        coar_obj = dict(tomb_bundle["coar_tombstone"])
        tomb_json_body: dict[str, Any] = {
            **coar_obj,
            "ark_id": target.ark_id,
            "status": "TOMBSTONED_REDACTED",
            "coar_tombstone": coar_obj,
            "apa_citation": tomb_bundle["apa_citation"],
        }
        out_media = (
            "application/ld+json"
            if negotiated_media == "application/ld+json"
            else "application/json"
        )
        return ResolvedArkPayload(
            ark_id=target.ark_id,
            status_code=410,
            media_type=out_media,
            body=tomb_json_body,
            headers={
                "Vary": _ARK_VARY_HEADER,
                "X-Robots-Tag": "noindex",
            },
        )

    # 3. Cultural stewardship (Lattice A) & opt-in R2 trauma-content gate enforcement
    steward_decision = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=target.stewardship_communities,
        tk_bc_labels=target.tk_bc_labels,
        risk_tier=target.risk_tier,
        source_type=target.source_type,
        is_living_private_person=target.is_living_private_person,
        caller_communities=set(caller_communities),
        caller_roles=set(caller_roles),
        caller_acknowledged_trauma_gate=True,
    )
    if not steward_decision.allowed_for_caller:
        return ResolvedArkPayload(
            ark_id=target.ark_id,
            status_code=403,
            media_type="application/json",
            body={
                "error": {
                    "code": "CULTURAL_STEWARDSHIP_RESTRICTED",
                    "message": (
                        steward_decision.denial_reason
                        or "Restricted under cultural stewardship protocol."
                    ),
                    "ark_id": target.ark_id,
                }
            },
            headers={
                "Vary": _ARK_VARY_HEADER,
                "Cache-Control": "no-store",
            },
        )

    requires_trauma_gate = (
        steward_decision.requires_trauma_content_gate or target.extra_trauma_gate
    )
    if requires_trauma_gate and not acknowledged_trauma_gate:
        return ResolvedArkPayload(
            ark_id=target.ark_id,
            status_code=403,
            media_type="application/json",
            body={
                "error": {
                    "code": "TRAUMA_CONTENT_GATE_REQUIRED",
                    "message": (
                        "Opt-in trauma content acknowledgment (X-Acknowledge-Trauma-Gate: true) "
                        "is required before resolving primary witness content."
                    ),
                    "ark_id": target.ark_id,
                }
            },
            headers={
                "Vary": _ARK_VARY_HEADER,
                "Cache-Control": "no-store",
            },
        )

    # 4. Active record: build bundle, FAIR Signposting Level 1 & Level 2, and negotiated payload
    orcid_uris = _resolve_orcid_author_uris(session, target.authors)
    bundle = _build_standard_citations(
        ark_id=target.ark_id,
        item_type=target.item_type,
        title=target.title,
        authors=target.authors,
        issued_dt=target.issued_dt,
        version=target.version,
        sha256_digest=target.sha256_digest,
        methodology=target.methodology,
        base_url=clean_base,
        license_uri=target.license_uri,
        orcid_author_uris=orcid_uris,
    )
    link_header, linkset_dict = build_fair_signposting_links(bundle, base_url=clean_base)
    active_headers = {
        "Link": link_header,
        "Vary": _ARK_VARY_HEADER,
    }

    if negotiated_media == "application/vnd.citationstyles.csl+json":
        body: str | dict[str, Any] = dict(bundle["csl_json"])
    elif negotiated_media == "application/x-bibtex":
        body = str(bundle["bibtex"])
    elif negotiated_media == "application/x-research-info-systems":
        body = str(bundle["ris"])
    elif negotiated_media == "application/ld+json":
        body = dict(bundle["loud_jsonld"])
    elif negotiated_media == "application/linkset+json":
        body = linkset_dict
    elif negotiated_media == "text/html":
        body = _render_scholarly_folio_html(
            bundle,
            attribution_notices=steward_decision.combined_attribution_notices,
        )
    else:
        body = bundle

    return ResolvedArkPayload(
        ark_id=target.ark_id,
        status_code=200,
        media_type=negotiated_media,
        body=body,
        headers=active_headers,
    )


def resolve_ark_record(
    session: Session,
    ark_id: str,
    *,
    accept_header: str | None = None,
    format_override: str | None = None,
    base_url: str = _DEFAULT_BASE_URL,
    caller_communities: frozenset[str] = frozenset(),
    caller_roles: frozenset[str] = frozenset(),
    acknowledged_trauma_gate: bool = True,
    allow_synthetic: bool = True,
) -> ResolvedArkPayload:
    """Resolve any persistent Sonderance ARK identifier (including `CaseClassificationProfile`)
    into its governance-checked, FAIR-Signposted `ResolvedArkPayload`.
    """
    return resolve_ark_representation(
        session,
        ark_id=ark_id,
        accept_header=accept_header,
        format_override=format_override,
        base_url=base_url,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        acknowledged_trauma_gate=acknowledged_trauma_gate,
        allow_synthetic=allow_synthetic,
    )

