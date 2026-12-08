"""Salted Envelope Merkle Snapshots, COAR/DataCite Tombstones, and Multi-Format Citations."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.ids import (
    ArkObjectKind,
    mint_ark,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import propagate_stale_dependency
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionRevision,
    Entity,
    ForecastRegistration,
    LineageNode,
    PublicationSnapshot,
    SourceArtifact,
    StatisticalDataset,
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
    # Track which original leaves belong to each node at the current level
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
        ark_id=mint_ark(ArkObjectKind.SNAPSHOT, f"{edition_tag}-{str(snap_id)[:8]}", naan=naan, shoulder=shoulder),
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


def generate_citation_bundle(
    session: Session,
    *,
    ark_id: str,
) -> dict[str, Any]:
    """Generate CSL-JSON, BibTeX, APA-7th, and LOUD JSON-LD 1.1 citation representations by ARK."""
    # Check AssertionRevision first, then Assertion, Entity, Dataset, AnalyticalRun, Forecast, Snapshot, Source
    rev = session.scalar(select(AssertionRevision).where(AssertionRevision.ark_id == ark_id))
    if rev is not None:
        asrt = session.get(Assertion, rev.assertion_id)
        if asrt is not None and asrt.tombstoned_at is not None:
            return _tombstone_citation_response(
                ark_id=ark_id,
                title=f"Tombstoned Record ({asrt.ark_id})",
                tombstoned_at=asrt.tombstoned_at,
                reason=asrt.tombstone_reason or "REDACTED",
            )
        return _build_standard_citations(
            ark_id=rev.ark_id,
            item_type="entry-encyclopedia",
            title=f"Historical Assertion Revision v{rev.version_number}: {rev.summary_statement[:96]}",
            authors=[rev.created_by] + ([rev.reviewed_by] if rev.reviewed_by else []),
            issued_dt=rev.ingested_at,
            version=str(rev.version_number),
            sha256_digest=rev.canonical_sha256,
            methodology=f"ComprehensionMode={rev.comprehension_mode}; EvidentiaryStatus={rev.evidentiary_status}; ValidEDTF={rev.valid_edtf}",
        )

    asrt = session.scalar(select(Assertion).where(Assertion.ark_id == ark_id))
    if asrt is not None:
        if asrt.tombstoned_at is not None:
            return _tombstone_citation_response(
                ark_id=asrt.ark_id,
                title=f"Tombstoned Historical Assertion ({asrt.ark_id})",
                tombstoned_at=asrt.tombstoned_at,
                reason=asrt.tombstone_reason or "REDACTED",
            )
        cur_rev = (
            session.get(AssertionRevision, asrt.current_revision_id)
            if asrt.current_revision_id
            else None
        )
        summary = cur_rev.summary_statement if cur_rev else asrt.predicate
        digest = cur_rev.canonical_sha256 if cur_rev else ""
        author = cur_rev.created_by if cur_rev else "Sonderance Curatorial Collective"
        return _build_standard_citations(
            ark_id=asrt.ark_id,
            item_type="entry-encyclopedia",
            title=f"Historical Assertion: {summary[:96]}",
            authors=[author],
            issued_dt=asrt.created_at,
            version=str(asrt.latest_version_number),
            sha256_digest=digest,
            methodology=f"Predicate={asrt.predicate}; State={asrt.publication_state}",
        )

    ds = session.scalar(select(StatisticalDataset).where(StatisticalDataset.ark_id == ark_id))
    if ds is not None:
        return _build_standard_citations(
            ark_id=ds.ark_id,
            item_type="dataset",
            title=ds.title,
            authors=["Sonderance Societal Dynamics Infrastructure"],
            issued_dt=ds.created_at,
            version=ds.version,
            sha256_digest=ds.parquet_sha256,
            methodology=f"Unit={ds.unit_of_analysis}; Denominator={ds.denominator_methodology}; Missingness={ds.missingness_regime}",
        )

    run = session.scalar(select(AnalyticalRun).where(AnalyticalRun.ark_id == ark_id))
    if run is not None:
        return _build_standard_citations(
            ark_id=run.ark_id,
            item_type="report",
            title=f"Reproducible Analytical Run ({run.method_family}): {run.research_question[:80]}",
            authors=["Sonderance Societal Dynamics Engine"],
            issued_dt=run.created_at,
            version=run.code_version,
            sha256_digest=run.canonical_sha256,
            methodology=f"Method={run.method_family}; EpistemicRung={run.epistemic_rung}; SpecSHA256={run.spec_sha256}",
        )

    fc = session.scalar(select(ForecastRegistration).where(ForecastRegistration.ark_id == ark_id))
    if fc is not None:
        label = "Pre-Registered Probabilistic Forecast" if fc.eligibility_gate_passed else "Methodological Forecast Abstention & Bounds"
        return _build_standard_citations(
            ark_id=fc.ark_id,
            item_type="report",
            title=f"{label}: {fc.target_quantity} ({fc.geographic_scope})",
            authors=["Sonderance Forecasting & Partial-ID Registry"],
            issued_dt=fc.preregistered_at,
            version="1",
            sha256_digest=fc.preregistration_sha256,
            methodology=f"Training={fc.training_period}; Horizon={fc.horizon_periods}; GatePassed={fc.eligibility_gate_passed}",
        )

    snap = session.scalar(select(PublicationSnapshot).where(PublicationSnapshot.ark_id == ark_id))
    if snap is not None:
        return _build_standard_citations(
            ark_id=snap.ark_id,
            item_type="dataset",
            title=f"{snap.title} (Edition {snap.edition_tag})",
            authors=snap.responsible_contributors_json or ["Sonderance Editorial Collective"],
            issued_dt=snap.published_at,
            version=snap.edition_tag,
            sha256_digest=snap.merkle_root_sha256,
            methodology=f"Salted Envelope Merkle Root SHA-256={snap.merkle_root_sha256}",
        )

    ent = session.scalar(select(Entity).where(Entity.ark_id == ark_id))
    if ent is not None:
        return _build_standard_citations(
            ark_id=ent.ark_id,
            item_type="entry-encyclopedia",
            title=f"{ent.canonical_label} ({ent.entity_type})",
            authors=["Sonderance Historical Entity Registry"],
            issued_dt=ent.created_at,
            version="1",
            sha256_digest=hashlib.sha256(ent.ark_id.encode()).hexdigest(),
            methodology=f"EntityType={ent.entity_type}; Wikidata={ent.wikidata_qid or 'unlinked'}",
        )

    src = session.scalar(select(SourceArtifact).where(SourceArtifact.ark_id == ark_id))
    if src is not None:
        if src.tombstoned_at is not None:
            return _tombstone_citation_response(
                ark_id=src.ark_id,
                title=f"Tombstoned Archival Source ({src.ark_id})",
                tombstoned_at=src.tombstoned_at,
                reason=src.tombstone_reason or "REDACTED",
            )
        return _build_standard_citations(
            ark_id=src.ark_id,
            item_type="webpage",
            title=src.title,
            authors=[src.holding_institution or "Archival Custodian"],
            issued_dt=src.ingested_at,
            version="1",
            sha256_digest=src.content_sha256,
            methodology=f"SourceType={src.source_type}; ReportedEDTF={src.reported_edtf}; Rights={src.copyright_status_uri}",
        )

    raise KeyError(f"No citable Sonderance knowledge object found for ARK: {ark_id}")


def _tombstone_citation_response(
    *, ark_id: str, title: str, tombstoned_at: datetime, reason: str
) -> dict[str, Any]:
    return {
        "ark_id": ark_id,
        "status": "TOMBSTONED_REDACTED",
        "coar_tombstone": {
            "@context": "https://www.w3.org/ns/activitystreams",
            "type": "Tombstone",
            "id": f"https://sonderance.org/{ark_id}",
            "name": title,
            "deleted": tombstoned_at.astimezone(UTC).isoformat(),
            "summary": reason,
        },
        "apa_citation": f"{title}. [Record tombstoned on {tombstoned_at.date().isoformat()}: {reason}]. https://sonderance.org/{ark_id}",
    }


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
) -> dict[str, Any]:
    dt_utc = issued_dt.astimezone(UTC) if issued_dt.tzinfo else issued_dt.replace(tzinfo=UTC)
    year = dt_utc.year
    persistent_url = f"https://sonderance.org/{ark_id}"
    cite_key = "sonderance_" + hashlib.sha256(ark_id.encode()).hexdigest()[:10]

    csl_json = {
        "id": ark_id,
        "type": item_type,
        "title": title,
        "author": [{"literal": a} for a in authors],
        "issued": {"date-parts": [[dt_utc.year, dt_utc.month, dt_utc.day]]},
        "publisher": "Sonderance Public Historical Intelligence Infrastructure",
        "version": version,
        "URL": persistent_url,
        "note": f"{methodology}; Content-SHA256={sha256_digest[:16]}...",
    }

    author_bib = " and ".join(authors)
    bibtex = (
        f"@misc{{{cite_key},\n"
        f"  author = {{{author_bib}}},\n"
        f"  title = {{{title}}},\n"
        f"  year = {{{year}}},\n"
        f"  version = {{{version}}},\n"
        f"  publisher = {{Sonderance}},\n"
        f"  howpublished = {{\\url{{{persistent_url}}}}},\n"
        f"  note = {{ARK: {ark_id}; SHA256: {sha256_digest}}}\n"
        f"}}"
    )

    apa = (
        f"{', '.join(authors)} ({year}). {title} (Version {version}). "
        f"Sonderance. {persistent_url} (SHA-256: {sha256_digest[:12]})"
    )

    loud_jsonld = {
        "@context": [
            "https://www.w3.org/ns/anno.jsonld",
            {"prov": "http://www.w3.org/ns/prov#", "dcterms": "http://purl.org/dc/terms/"},
        ],
        "id": persistent_url,
        "type": "prov:Entity",
        "dcterms:identifier": ark_id,
        "dcterms:title": title,
        "dcterms:hasVersion": version,
        "prov:generatedAtTime": dt_utc.isoformat(),
        "prov:wasAttributedTo": authors,
        "content_sha256": sha256_digest,
        "methodology_summary": methodology,
    }

    return {
        "ark_id": ark_id,
        "status": "ACTIVE",
        "persistent_url": persistent_url,
        "version": version,
        "content_sha256": sha256_digest,
        "csl_json": csl_json,
        "bibtex": bibtex,
        "apa": apa,
        "loud_jsonld": loud_jsonld,
    }
