"""Deterministic content SHA-256 commitments for UnderstandingPlan DataBindingRefs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.ids import canonical_sha256
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionRevision,
    Entity,
    ForecastRegistration,
    HistoricalRelationship,
    StatisticalDataset,
)
from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_assertion_usable,
    _is_entity_usable,
    _published_assertions_for_entity_or_corpus,
)
from sonderance.understanding.compiler.types import PlanVerificationError
from sonderance.understanding.contracts import DataBindingSourceKind, FreshnessStatus


def _compute_binding_target_sha256(
    session: Session,
    *,
    source_kind: DataBindingSourceKind,
    target_artifact_id: UUID,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> str:
    """Compute canonical SHA-256 expected for a `DataBindingRef` target."""
    if source_kind == "statistical_dataset_version":
        ds = session.get(StatisticalDataset, target_artifact_id)
        if ds is None:
            raise PlanVerificationError(
                f"StatisticalDataset {target_artifact_id} does not exist."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        return ds.parquet_sha256

    if source_kind == "analytical_run_table":
        run = session.get(AnalyticalRun, target_artifact_id)
        if run is None:
            raise PlanVerificationError(f"AnalyticalRun {target_artifact_id} does not exist.")
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"AnalyticalRun {run.ark_id}",
            record_id=run.id,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        if run.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            raise PlanVerificationError(
                f"AnalyticalRun {run.ark_id} ({run.id}) is INVALIDATED_RETRACTED."
            )
        ds = session.get(StatisticalDataset, run.dataset_id)
        if ds is None:
            raise PlanVerificationError(
                f"AnalyticalRun {run.ark_id} references missing dataset {run.dataset_id}."
            )
        ds_syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if ds_syn_err:
            raise PlanVerificationError(ds_syn_err)
        return run.canonical_sha256

    if source_kind == "forecast_registration_bounds":
        fc = session.get(ForecastRegistration, target_artifact_id)
        if fc is None:
            raise PlanVerificationError(
                f"ForecastRegistration {target_artifact_id} does not exist."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"ForecastRegistration {fc.ark_id}",
            record_id=fc.id,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        if fc.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            raise PlanVerificationError(
                f"ForecastRegistration {fc.ark_id} ({fc.id}) is INVALIDATED_RETRACTED."
            )
        ds = session.get(StatisticalDataset, fc.dataset_id)
        if ds is None:
            raise PlanVerificationError(
                f"ForecastRegistration {fc.ark_id} references missing dataset {fc.dataset_id}."
            )
        ds_syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if ds_syn_err:
            raise PlanVerificationError(ds_syn_err)
        return fc.preregistration_sha256

    if source_kind in {
        "temporal_assertion_query",
        "spatial_assertion_query",
        "entity_lineage_subgraph",
    }:
        ent = session.get(Entity, target_artifact_id)
        if ent is None:
            raise PlanVerificationError(
                f"Entity {target_artifact_id} referenced by {source_kind} does not exist."
            )
        ok, err = _is_entity_usable(
            session,
            ent,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok:
            raise PlanVerificationError(err or f"Entity {target_artifact_id} unusable.")
        pairs = _published_assertions_for_entity_or_corpus(
            session,
            entity_id=ent.id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if source_kind == "entity_lineage_subgraph":
            rels = session.scalars(
                select(HistoricalRelationship).order_by(HistoricalRelationship.ark_id.asc())
            ).all()
            usable_rel_arks: list[str] = []
            for rel in rels:
                if rel.backing_assertion_id is not None:
                    b_asrt = session.get(Assertion, rel.backing_assertion_id)
                    if b_asrt is None:
                        continue
                    b_ok, _ = _is_assertion_usable(
                        session,
                        b_asrt,
                        caller_communities=caller_communities,
                        caller_roles=caller_roles,
                        allow_synthetic=allow_synthetic,
                    )
                    if not b_ok:
                        continue
                usable_rel_arks.append(rel.ark_id)
            return canonical_sha256(
                {
                    "entity_ark": ent.ark_id,
                    "source_kind": source_kind,
                    "assertion_revisions": [rev.canonical_sha256 for _, rev in pairs],
                    "relationship_arks": usable_rel_arks,
                }
            )
        return canonical_sha256(
            {
                "entity_ark": ent.ark_id,
                "source_kind": source_kind,
                "assertion_revisions": [rev.canonical_sha256 for _, rev in pairs],
            }
        )

    if source_kind == "contestation_evidence_matrix":
        asrt = session.get(Assertion, target_artifact_id)
        if asrt is not None:
            ok, err = _is_assertion_usable(
                session,
                asrt,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            if not ok or asrt.current_revision_id is None:
                raise PlanVerificationError(err or f"Assertion {target_artifact_id} unusable.")
            rev = session.get(AssertionRevision, asrt.current_revision_id)
            if rev is None:
                raise PlanVerificationError(
                    f"Assertion {asrt.ark_id} missing current AssertionRevision."
                )
            return rev.canonical_sha256

        ent = session.get(Entity, target_artifact_id)
        if ent is not None:
            ok, err = _is_entity_usable(
                session,
                ent,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            if not ok:
                raise PlanVerificationError(err or f"Entity {target_artifact_id} unusable.")
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=ent.id,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            return canonical_sha256(
                {
                    "entity_ark": ent.ark_id,
                    "source_kind": source_kind,
                    "assertion_revisions": [rev.canonical_sha256 for _, rev in pairs],
                }
            )
        raise PlanVerificationError(
            f"Target {target_artifact_id} for contestation_evidence_matrix does not exist."
        )

    raise PlanVerificationError(f"Unsupported DataBindingRef.source_kind: {source_kind!r}")

