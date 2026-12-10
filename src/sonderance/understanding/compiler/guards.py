"""Synthetic isolation and two-lattice stewardship usability guards for Ring-0 compilation."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.ids import is_synthetic_uri, is_synthetic_uuid
from sonderance.kernel.models import Assertion, AssertionRevision, Entity, SourceArtifact
from sonderance.kernel.stewardship import evaluate_two_lattice_stewardship


def _check_synthetic_guard(
    *,
    allow_synthetic: bool,
    record_label: str,
    record_id: UUID,
    is_synthetic_flag: bool = False,
    uri: str | None = None,
) -> str | None:
    if allow_synthetic:
        return None
    if is_synthetic_flag or is_synthetic_uuid(record_id) or (uri and is_synthetic_uri(uri)):
        return f"{record_label} ({record_id}) is marked synthetic and blocked in production mode."
    return None


def _is_assertion_usable(
    session: Session,
    asrt: Assertion,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[bool, str | None]:
    syn_err = _check_synthetic_guard(
        allow_synthetic=allow_synthetic,
        record_label=f"Assertion {asrt.ark_id}",
        record_id=asrt.id,
        is_synthetic_flag=asrt.is_synthetic,
    )
    if syn_err:
        return False, syn_err
    if (
        asrt.tombstoned_at is not None
        or asrt.publication_state == PublicationState.TOMBSTONED_REDACTED.value
    ):
        return (
            False,
            f"Assertion {asrt.ark_id} ({asrt.id}) is TOMBSTONED_REDACTED and cannot be cited.",
        )
    if asrt.publication_state != PublicationState.PUBLISHED.value:
        return (
            False,
            f"Assertion {asrt.ark_id} ({asrt.id}) has publication_state={asrt.publication_state!r} "
            "(must be 'PUBLISHED').",
        )
    if asrt.current_revision_id is None:
        return False, f"Assertion {asrt.ark_id} ({asrt.id}) has no current_revision_id."
    rev = session.get(AssertionRevision, asrt.current_revision_id)
    if rev is None:
        return False, f"Assertion {asrt.ark_id} ({asrt.id}) is missing current AssertionRevision."
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(asrt.stewardship_communities_json or []),
        risk_tier=asrt.risk_tier,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    if not dec.allowed_for_caller:
        return (
            False,
            f"Assertion {asrt.ark_id} ({asrt.id}) restricted by stewardship: {dec.denial_reason}",
        )
    return True, None


def _is_entity_usable(
    session: Session,
    ent: Entity,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[bool, str | None]:
    syn_err = _check_synthetic_guard(
        allow_synthetic=allow_synthetic,
        record_label=f"Entity {ent.ark_id}",
        record_id=ent.id,
        is_synthetic_flag=ent.is_synthetic,
    )
    if syn_err:
        return False, syn_err
    if ent.tombstoned_at is not None:
        return False, f"Entity {ent.ark_id} ({ent.id}) is tombstoned."
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(ent.stewardship_communities_json or []),
        risk_tier=ent.risk_tier,
        is_living_private_person=ent.is_living_person,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    if not dec.allowed_for_caller:
        return (
            False,
            f"Entity {ent.ark_id} ({ent.id}) restricted by stewardship: {dec.denial_reason}",
        )
    return True, None


def _is_source_usable(
    session: Session,
    src: SourceArtifact,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[bool, str | None]:
    syn_err = _check_synthetic_guard(
        allow_synthetic=allow_synthetic,
        record_label=f"SourceArtifact {src.ark_id}",
        record_id=src.id,
        is_synthetic_flag=src.is_synthetic,
        uri=src.uri,
    )
    if syn_err:
        return False, syn_err
    if src.tombstoned_at is not None:
        return False, f"SourceArtifact {src.ark_id} ({src.id}) is tombstoned."
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(src.stewardship_communities_json or []),
        tk_bc_labels=list(src.tk_bc_labels_json or []),
        risk_tier=src.risk_tier,
        source_type=src.source_type,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    if not dec.allowed_for_caller:
        return (
            False,
            f"SourceArtifact {src.ark_id} ({src.id}) restricted by stewardship: {dec.denial_reason}",
        )
    return True, None


def _published_assertions_for_entity_or_corpus(
    session: Session,
    *,
    entity_id: UUID | None,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> list[tuple[Assertion, AssertionRevision]]:
    all_asrts = session.scalars(
        select(Assertion)
        .where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
        )
        .order_by(Assertion.ark_id.asc())
    ).all()

    usable: list[tuple[Assertion, AssertionRevision]] = []
    entity_scoped: list[tuple[Assertion, AssertionRevision]] = []
    for asrt in all_asrts:
        ok, _ = _is_assertion_usable(
            session,
            asrt,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok or asrt.current_revision_id is None:
            continue
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            continue
        usable.append((asrt, rev))
        if entity_id is not None and (
            asrt.subject_entity_id == entity_id or asrt.object_entity_id == entity_id
        ):
            entity_scoped.append((asrt, rev))

    return entity_scoped if (entity_id is not None and entity_scoped) else usable

