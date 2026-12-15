"""Idempotent offline full-catalog seeding, 11-manifest execution, and Merkle snapshot verification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sonderance.config import Settings, get_settings
from sonderance.discovery.catalog_hypotheses import materialize_cross_community_hypotheses
from sonderance.discovery.documentary_extractors import run_documentary_connection_extractors
from sonderance.discovery.prioritization import scan_knowledge_gaps_and_prioritize_tasks
from sonderance.discovery.search import sync_fts5_knowledge_index
from sonderance.dynamics.catalog_analyses import materialize_catalog_analytical_runs
from sonderance.ingestion.adapters.curated_corpus import load_foundational_public_domain_corpus
from sonderance.ingestion.batch_manifests import (
    execute_batch_manifest,
    list_bundled_manifests,
    load_manifest_file,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import compute_merkle_root_and_proofs, create_publication_snapshot
from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    Entity,
    ForecastRegistration,
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
)


@dataclass(frozen=True, slots=True)
class FullCatalogSeedReport:
    """Structured receipt from idempotent full-catalog offline execution."""

    curated_seeded: bool
    manifests_executed_count: int
    manifest_slugs: tuple[str, ...]
    manifest_items_total: int
    manifest_items_ingested: int
    manifest_items_skipped: int
    manifest_items_quarantined: int
    analytical_runs_created_count: int
    analytical_runs_reused_count: int
    forecasts_created_count: int
    forecasts_reused_count: int
    hypotheses_created_count: int
    hypotheses_reused_count: int
    fts_indexed_count: int
    snapshot_ark_id: str | None
    snapshot_merkle_root_sha256: str | None
    snapshot_merkle_verified: bool
    table_counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "curated_seeded": self.curated_seeded,
            "manifests_executed_count": self.manifests_executed_count,
            "manifest_slugs": list(self.manifest_slugs),
            "manifest_items_total": self.manifest_items_total,
            "manifest_items_ingested": self.manifest_items_ingested,
            "manifest_items_skipped": self.manifest_items_skipped,
            "manifest_items_quarantined": self.manifest_items_quarantined,
            "analytical_runs_created_count": self.analytical_runs_created_count,
            "analytical_runs_reused_count": self.analytical_runs_reused_count,
            "forecasts_created_count": self.forecasts_created_count,
            "forecasts_reused_count": self.forecasts_reused_count,
            "hypotheses_created_count": self.hypotheses_created_count,
            "hypotheses_reused_count": self.hypotheses_reused_count,
            "fts_indexed_count": self.fts_indexed_count,
            "snapshot_ark_id": self.snapshot_ark_id,
            "snapshot_merkle_root_sha256": self.snapshot_merkle_root_sha256,
            "snapshot_merkle_verified": self.snapshot_merkle_verified,
            "table_counts": dict(self.table_counts),
        }


def collect_catalog_table_counts(session: Session) -> dict[str, int]:
    """Return exact row counts across core catalog tables for idempotency auditing."""
    return {
        "sources": int(session.scalar(select(func.count(SourceArtifact.id))) or 0),
        "entities": int(session.scalar(select(func.count(Entity.id))) or 0),
        "assertions": int(session.scalar(select(func.count(Assertion.id))) or 0),
        "datasets": int(session.scalar(select(func.count(StatisticalDataset.id))) or 0),
        "analytical_runs": int(session.scalar(select(func.count(AnalyticalRun.id))) or 0),
        "forecasts": int(session.scalar(select(func.count(ForecastRegistration.id))) or 0),
        "hypotheses": int(session.scalar(select(func.count(ConnectionHypothesisRecord.id))) or 0),
        "crosswalks": int(session.scalar(select(func.count(SpatialCrosswalk.id))) or 0),
        "case_profiles": int(session.scalar(select(func.count(CaseClassificationProfile.id))) or 0),
        "r3_cases": int(session.scalar(select(func.count(R3ContemporaryCaseEnvelope.id))) or 0),
        "snapshots": int(session.scalar(select(func.count(PublicationSnapshot.id))) or 0),
    }


def _ensure_verified_catalog_snapshot(
    session: Session,
    *,
    settings: Settings,
) -> tuple[str | None, str | None, bool]:
    """Idempotently ensure a salted RFC 6962 Merkle PublicationSnapshot covers all published assertions."""
    published_ids = list(
        session.scalars(
            select(Assertion.id)
            .where(
                Assertion.publication_state == PublicationState.PUBLISHED.value,
                Assertion.tombstoned_at.is_(None),
                Assertion.is_synthetic.is_(False),
            )
            .order_by(Assertion.ark_id.asc())
        ).all()
    )
    if not published_ids:
        return None, None, False

    # Check if latest snapshot for this edition_tag already matches exact assertion set
    target_id_set = {str(aid) for aid in published_ids}
    existing_snaps = session.scalars(
        select(PublicationSnapshot)
        .where(PublicationSnapshot.edition_tag == settings.edition_tag)
        .order_by(PublicationSnapshot.published_at.desc())
    ).all()
    for snap in existing_snaps:
        snap_ids = {str(item.get("assertion_id")) for item in (snap.leaf_commitments_json or [])}
        if snap_ids == target_id_set:
            commitments = [
                str(item.get("salted_commitment_hex") or item["commitment_hex"])
                for item in snap.leaf_commitments_json
            ]
            recomputed, _ = compute_merkle_root_and_proofs(commitments)
            return snap.ark_id, snap.merkle_root_sha256, recomputed == snap.merkle_root_sha256

    snap = create_publication_snapshot(
        session,
        edition_tag=settings.edition_tag,
        title=f"Sonderance Full Catalog Edition ({settings.edition_tag})",
        assertion_ids=published_ids,
        responsible_contributors=["sonderance:full_catalog_pipeline"],
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )
    commitments = [
        str(item.get("salted_commitment_hex") or item["commitment_hex"])
        for item in snap.leaf_commitments_json
    ]
    recomputed, _ = compute_merkle_root_and_proofs(commitments)
    return snap.ark_id, snap.merkle_root_sha256, recomputed == snap.merkle_root_sha256


def seed_full_catalog(
    session: Session,
    cas: ContentAddressedStore,
    *,
    settings: Settings | None = None,
    include_curated: bool = True,
    include_manifests: bool = True,
    include_analyses: bool = True,
    include_hypotheses: bool = True,
    include_tasks: bool = True,
    mint_snapshot: bool = True,
    allow_synthetic: bool | None = None,
) -> FullCatalogSeedReport:
    """Deterministically execute the full offline catalog pipeline with zero network calls.

    Idempotently seeds curated corpus, executes all 11 bundled YAML manifests with committed
    Parquet sidecars + CAS caching, materializes catalog analyses/forecasts and cross-community
    hypotheses, prioritizes research tasks, syncs FTS5, and verifies the RFC 6962 Merkle snapshot.
    """
    cfg = settings or get_settings()
    syn_ok = cfg.allow_synthetic_records if allow_synthetic is None else allow_synthetic

    curated_seeded = False
    if include_curated:
        load_foundational_public_domain_corpus(session, cas)
        curated_seeded = True

    manifest_slugs: list[str] = []
    manifest_items_total = 0
    manifest_items_ingested = 0
    manifest_items_skipped = 0
    manifest_items_quarantined = 0

    if include_manifests:
        for m_path in list_bundled_manifests():
            spec = load_manifest_file(m_path)
            rep = execute_batch_manifest(
                session,
                cas,
                spec,
                resume=True,
                allow_synthetic=syn_ok,
            )
            manifest_slugs.append(rep.manifest_slug)
            manifest_items_total += rep.total_items
            manifest_items_ingested += rep.ingested_count
            manifest_items_skipped += rep.skipped_idempotent_count
            manifest_items_quarantined += rep.quarantined_count

    runs_created = 0
    runs_reused = 0
    forecasts_created = 0
    forecasts_reused = 0
    if include_analyses:
        runs_rep = materialize_catalog_analytical_runs(session, cas)
        runs_created = len(runs_rep.created_keys)
        runs_reused = len(runs_rep.reused_keys)
        forecasts_created = len(runs_rep.created_forecast_keys)
        forecasts_reused = len(runs_rep.reused_forecast_keys)

    hyp_created = 0
    hyp_reused = 0
    if include_hypotheses:
        run_documentary_connection_extractors(session)
        hyp_rep = materialize_cross_community_hypotheses(
            session,
            naan=cfg.ark_naan,
            shoulder=cfg.ark_shoulder,
        )
        hyp_created = hyp_rep.created_count
        hyp_reused = hyp_rep.reused_count

    if include_tasks:
        scan_knowledge_gaps_and_prioritize_tasks(
            session,
            naan=cfg.ark_naan,
            shoulder=cfg.ark_shoulder,
        )

    fts_count = sync_fts5_knowledge_index(session)

    snap_ark: str | None = None
    snap_root: str | None = None
    snap_verified = False
    if mint_snapshot:
        snap_ark, snap_root, snap_verified = _ensure_verified_catalog_snapshot(
            session,
            settings=cfg,
        )

    return FullCatalogSeedReport(
        curated_seeded=curated_seeded,
        manifests_executed_count=len(manifest_slugs),
        manifest_slugs=tuple(manifest_slugs),
        manifest_items_total=manifest_items_total,
        manifest_items_ingested=manifest_items_ingested,
        manifest_items_skipped=manifest_items_skipped,
        manifest_items_quarantined=manifest_items_quarantined,
        analytical_runs_created_count=runs_created,
        analytical_runs_reused_count=runs_reused,
        forecasts_created_count=forecasts_created,
        forecasts_reused_count=forecasts_reused,
        hypotheses_created_count=hyp_created,
        hypotheses_reused_count=hyp_reused,
        fts_indexed_count=fts_count,
        snapshot_ark_id=snap_ark,
        snapshot_merkle_root_sha256=snap_root,
        snapshot_merkle_verified=snap_verified,
        table_counts=collect_catalog_table_counts(session),
    )
