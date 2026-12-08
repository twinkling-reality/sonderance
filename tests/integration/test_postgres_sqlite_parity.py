"""Integration tests verifying 100% behavioral parity between PostgreSQL 16/17 and SQLite 3.45+:
- Alembic schema migrations (`0001_initial_kernel` <-> `0002_postgres_search_and_job_leases`),
  idempotent lease column upgrades from legacy `0001` schemas, and PostgreSQL `pg_trgm` +
  English `to_tsvector` GIN functional indexes
- `DurableJob` atomic claiming, PostgreSQL `FOR UPDATE SKIP LOCKED` multi-worker concurrency,
  SQLite multi-threaded transactional claiming, stale-lease crash recovery, `max_attempts` cap,
  `renew_job_lease`, and lease clearing on completion/failure/cancellation
- Dialect-portable SQL `WITH RECURSIVE` cycle-safe multi-hop subgraph CTE
  (`_query_reachable_subgraph_cte`) and `explore_entity_subgraph` Two-Lattice stewardship parity
- Hybrid lexical + vector search (`hybrid_search`) combining SQLite FTS5 BM25 vs PostgreSQL
  `ts_rank_cd` + `pg_trgm` `word_similarity`, Quad-Temporal EDTF Allen filtering, spatial
  precision filtering, tombstone exclusion, and Two-Lattice stewardship parity.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from sonderance.discovery.search import (
    SpatialBoundingBox,
    _query_postgres_fts_trgm_scores,
    _query_reachable_subgraph_cte,
    explore_entity_subgraph,
    hybrid_search,
    sync_fts5_knowledge_index,
)
from sonderance.kernel.citations import TombstoneReasonCode, execute_assertion_tombstone
from sonderance.kernel.db import (
    POSTGRES_SEARCH_INDEX_SPECS,
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
    init_postgres_search_if_postgresql,
)
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    CorroborationProfile,
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_sha256,
    mint_ark,
    salted_envelope_commitment,
)
from sonderance.kernel.jobs import (
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
    renew_job_lease,
    request_job_cancellation,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityNarrativeLayer,
    CommunityStewardshipPolicy,
    DurableJob,
    Entity,
    EntityAlias,
    EvidenceSpan,
    HistoricalRelationship,
    Place,
    PlaceLocation,
    SourceArtifact,
)

DEFAULT_TEST_POSTGRES_URL = (
    "postgresql+psycopg://sonderance:sonderance@127.0.0.1:5432/sonderance_test"
)
REPO_ROOT = Path(__file__).resolve().parents[2]


def _get_postgres_url() -> str:
    return os.environ.get("SONDERANCE_TEST_POSTGRES_URL", DEFAULT_TEST_POSTGRES_URL).strip()


def _make_alembic_config() -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    cfg.attributes["configure_logger"] = False
    return cfg


@contextmanager
def _isolated_postgres_engine() -> Generator[tuple[Engine, str], None, None]:
    """Create a PostgreSQL Engine bound to a fresh isolated schema (`<schema>, public`)
    and drop the schema cleanly on teardown.
    """
    pg_url = _get_postgres_url()
    schema_name = f"test_sond_{uuid.uuid4().hex[:12]}"

    admin_engine = create_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
    finally:
        admin_engine.dispose()

    scoped_engine = create_engine(pg_url, future=True)

    @event.listens_for(scoped_engine, "connect")
    def _set_search_path(dbapi_conn: object, _conn_record: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute(f'SET search_path TO "{schema_name}", public')
        cur.close()

    try:
        yield scoped_engine, schema_name
    finally:
        scoped_engine.dispose()
        cleanup_engine = create_engine(pg_url, isolation_level="AUTOCOMMIT")
        try:
            with cleanup_engine.connect() as conn:
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        finally:
            cleanup_engine.dispose()


# ---------------------------------------------------------------------------
# 1. ALEMBIC MIGRATIONS & POSTGRESQL GIN TRIGRAM / TSVECTOR INDEXES
# ---------------------------------------------------------------------------


def test_alembic_migrations_and_postgres_search_indexes_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A. SQLite Alembic upgrade/downgrade via SONDERANCE_DATABASE_URL override
    sqlite_file = tmp_path / "alembic_parity.sqlite"
    sqlite_url = f"sqlite:///{sqlite_file}"
    monkeypatch.setenv("SONDERANCE_DATABASE_URL", sqlite_url)

    sqlite_cfg = _make_alembic_config()
    command.upgrade(sqlite_cfg, "head")

    sq_engine = build_engine(sqlite_url)
    try:
        sq_cols = {c["name"] for c in inspect(sq_engine).get_columns("durable_jobs")}
        assert {"max_attempts", "locked_by", "lease_expires_at"}.issubset(sq_cols)
        sq_ixes = {ix["name"] for ix in inspect(sq_engine).get_indexes("durable_jobs")}
        assert "ix_durable_jobs_lease_expires_at" in sq_ixes

        # Downgrade to 0001 -> removes lease columns cleanly
        command.downgrade(sqlite_cfg, "0001_initial_kernel")
        sq_cols_0001 = {c["name"] for c in inspect(sq_engine).get_columns("durable_jobs")}
        assert "locked_by" not in sq_cols_0001
        assert "lease_expires_at" not in sq_cols_0001

        # Re-upgrade from legacy 0001 schema (without lease columns) -> 0002 adds them idempotently!
        command.upgrade(sqlite_cfg, "head")
        sq_cols_reup = {c["name"] for c in inspect(sq_engine).get_columns("durable_jobs")}
        assert {"max_attempts", "locked_by", "lease_expires_at"}.issubset(sq_cols_reup)

        command.downgrade(sqlite_cfg, "base")
        assert "durable_jobs" not in set(inspect(sq_engine).get_table_names())
    finally:
        sq_engine.dispose()

    # B. Live PostgreSQL 16 Alembic upgrade/downgrade + pg_trgm & tsvector GIN indexes
    expected_pg_indexes = {spec[0] for spec in POSTGRES_SEARCH_INDEX_SPECS}
    assert len(expected_pg_indexes) == 8

    with _isolated_postgres_engine() as (pg_engine, schema_name), pg_engine.connect() as conn:
        pg_cfg = _make_alembic_config()
        pg_cfg.attributes["connection"] = conn
        command.upgrade(pg_cfg, "head")
        conn.commit()

        pg_cols = {c["name"] for c in inspect(conn).get_columns("durable_jobs")}
        assert {"max_attempts", "locked_by", "lease_expires_at"}.issubset(pg_cols)

        ext_present = conn.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")
        ).scalar()
        assert ext_present == 1

        schema_indexes = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = :schema"),
                {"schema": schema_name},
            ).all()
        }
        assert expected_pg_indexes.issubset(schema_indexes)
        assert "ix_durable_jobs_lease_expires_at" in schema_indexes

        # Downgrade 0002 -> 0001 removes Postgres GIN search indexes and lease columns
        command.downgrade(pg_cfg, "0001_initial_kernel")
        conn.commit()

        after_down_indexes = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = :schema"),
                {"schema": schema_name},
            ).all()
        }
        assert expected_pg_indexes.isdisjoint(after_down_indexes)
        cols_after_down = {c["name"] for c in inspect(conn).get_columns("durable_jobs")}
        assert "locked_by" not in cols_after_down
        assert "lease_expires_at" not in cols_after_down

        # Upgrade 0001 -> head restores lease columns & all 8 GIN indexes cleanly
        command.upgrade(pg_cfg, "head")
        conn.commit()

        restored_indexes = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = :schema"),
                {"schema": schema_name},
            ).all()
        }
        assert expected_pg_indexes.issubset(restored_indexes)

        command.downgrade(pg_cfg, "base")
        conn.commit()
        remaining_tables = {
            t for t in inspect(conn).get_table_names() if t != "alembic_version"
        }
        assert remaining_tables == set()

    # C. Verify `init_postgres_search_if_postgresql(engine)` direct auto_create_schema path
    with _isolated_postgres_engine() as (pg_auto_engine, auto_schema):
        Base.metadata.create_all(pg_auto_engine)
        init_postgres_search_if_postgresql(pg_auto_engine)
        with pg_auto_engine.connect() as conn:
            auto_indexes = {
                row[0]
                for row in conn.execute(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = :schema"),
                    {"schema": auto_schema},
                ).all()
            }
            assert expected_pg_indexes.issubset(auto_indexes)


# ---------------------------------------------------------------------------
# 2. DURABLE JOB ATOMIC CLAIMING, SKIP LOCKED, STALE LEASES & RENEWAL PARITY
# ---------------------------------------------------------------------------


def _exercise_job_lease_lifecycle(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as s:
        j1 = enqueue_job(
            s,
            job_type="analytical_run",
            payload={"idx": 1},
            dedup_key="lease-test-1",
            max_attempts=2,
        )
        j2 = enqueue_job(
            s,
            job_type="analytical_run",
            payload={"idx": 2},
            dedup_key="lease-test-2",
            max_attempts=2,
        )
        j1_id, j2_id = j1.id, j2.id
        s.commit()

    # Claim j1 and renew its lease
    with session_factory() as s:
        claimed = claim_next_job(s, worker_id="worker-alpha", lease_seconds=60)
        assert claimed is not None and claimed.id == j1_id
        assert claimed.status == "RUNNING"
        assert claimed.locked_by == "worker-alpha"
        assert claimed.attempts == 1
        assert claimed.lease_expires_at is not None
        first_lease = claimed.lease_expires_at

        renewed = renew_job_lease(s, job_id=j1_id, worker_id="worker-alpha", lease_seconds=300)
        assert renewed.lease_expires_at is not None
        assert renewed.lease_expires_at > first_lease

        # Wrong worker cannot hijack active lease renewal
        with pytest.raises(ValueError, match="locked by"):
            renew_job_lease(s, job_id=j1_id, worker_id="worker-intruder", lease_seconds=300)
        s.commit()

    # Simulate worker-alpha crash by backdating j1's lease_expires_at into the past
    with session_factory() as s:
        stale = s.get(DurableJob, j1_id)
        assert stale is not None
        stale.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        s.commit()

    # Next claim recovers abandoned j1 (older created_at than j2) and increments attempts -> 2
    with session_factory() as s:
        recovered = claim_next_job(s, worker_id="worker-beta", lease_seconds=120)
        assert recovered is not None and recovered.id == j1_id
        assert recovered.locked_by == "worker-beta"
        assert recovered.attempts == 2
        s.commit()

    # Simulate second crash on j1 when attempts (2) >= max_attempts (2): must NOT reclaim j1!
    with session_factory() as s:
        exhausted = s.get(DurableJob, j1_id)
        assert exhausted is not None
        exhausted.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        s.commit()

    with session_factory() as s:
        next_claimed = claim_next_job(s, worker_id="worker-gamma", lease_seconds=120)
        assert next_claimed is not None and next_claimed.id == j2_id
        assert next_claimed.locked_by == "worker-gamma"
        s.commit()

    # Verify complete_job, fail_job, and request_job_cancellation all clear lease_expires_at = None
    with session_factory() as s:
        completed = complete_job(s, job_id=j2_id, result={"ok": True})
        assert completed.status == "COMPLETED"
        assert completed.lease_expires_at is None
        assert completed.locked_by is None

        failed = fail_job(s, job_id=j1_id, error_message="Exhausted retries")
        assert failed.status == "FAILED"
        assert failed.lease_expires_at is None
        assert failed.locked_by is None

        j3 = enqueue_job(s, job_type="seed_curated_corpus", payload={})
        c3 = claim_next_job(s, worker_id="worker-delta", lease_seconds=120)
        assert c3 is not None and c3.lease_expires_at is not None
        cancelled = request_job_cancellation(s, job_id=j3.id)
        assert cancelled.cancel_requested is True
        assert cancelled.lease_expires_at is None
        s.commit()


def test_durable_job_atomic_leases_skip_locked_and_concurrency_parity(tmp_path: Path) -> None:
    # 1. SQLite lifecycle + multi-threaded concurrent claiming without double-claim
    sq_engine = build_engine(f"sqlite:///{tmp_path / 'concurrent_jobs.sqlite'}")
    Base.metadata.create_all(sq_engine)
    sq_sf = build_session_factory(sq_engine)
    try:
        _exercise_job_lease_lifecycle(sq_sf)

        with sq_sf() as s:
            for idx in range(12):
                enqueue_job(s, job_type="batch_test", payload={"n": idx})
            s.commit()

        def _sqlite_worker(w_idx: int) -> list[uuid.UUID]:
            claimed_ids: list[uuid.UUID] = []
            while True:
                with sq_sf() as s:
                    j = claim_next_job(
                        s,
                        job_types=["batch_test"],
                        worker_id=f"sq-thread-{w_idx}",
                        lease_seconds=60,
                    )
                    if j is None:
                        break
                    claimed_ids.append(j.id)
                    s.commit()
            return claimed_ids

        with ThreadPoolExecutor(max_workers=4) as pool:
            thread_results = list(pool.map(_sqlite_worker, range(4)))
        flat_sq = [jid for sub in thread_results for jid in sub]
        assert len(flat_sq) == 12
        assert len(set(flat_sq)) == 12  # Strictly zero double claims!
    finally:
        sq_engine.dispose()

    # 2. PostgreSQL 16 lifecycle + simultaneous open-transaction `FOR UPDATE SKIP LOCKED` verification
    with _isolated_postgres_engine() as (pg_engine, _schema):
        Base.metadata.create_all(pg_engine)
        pg_sf = build_session_factory(pg_engine)

        _exercise_job_lease_lifecycle(pg_sf)

        with pg_sf() as seed_s:
            p1 = enqueue_job(seed_s, job_type="skip_lock_job", payload={"slot": 1})
            p2 = enqueue_job(seed_s, job_type="skip_lock_job", payload={"slot": 2})
            p1_id, p2_id = p1.id, p2.id
            seed_s.commit()

        # Hold two independent uncommitted PostgreSQL transactions open at the EXACT same time!
        s_worker_1 = pg_sf()
        s_worker_2 = pg_sf()
        s_worker_3 = pg_sf()
        try:
            c1 = claim_next_job(
                s_worker_1,
                job_types=["skip_lock_job"],
                worker_id="pg-concurrent-1",
                lease_seconds=180,
            )
            assert c1 is not None and c1.id == p1_id

            # While s_worker_1 holds FOR UPDATE row lock on p1, s_worker_2 skips p1 without blocking!
            c2 = claim_next_job(
                s_worker_2,
                job_types=["skip_lock_job"],
                worker_id="pg-concurrent-2",
                lease_seconds=180,
            )
            assert c2 is not None and c2.id == p2_id

            # And s_worker_3 sees both rows locked and returns None immediately!
            c3 = claim_next_job(
                s_worker_3,
                job_types=["skip_lock_job"],
                worker_id="pg-concurrent-3",
                lease_seconds=180,
            )
            assert c3 is None

            s_worker_1.commit()
            s_worker_2.commit()
        finally:
            s_worker_1.close()
            s_worker_2.close()
            s_worker_3.close()


# ---------------------------------------------------------------------------
# 3. RECURSIVE CTE SUBGRAPH & HYBRID FTS / TRIGRAM SEARCH PARITY
# ---------------------------------------------------------------------------


def _seed_deterministic_parity_corpus(
    session: Session,
    ids: dict[str, uuid.UUID],
) -> None:
    """Seed identical UUID/ARK historical records into either SQLite or PostgreSQL."""
    # Stewardship policy
    session.add(
        CommunityStewardshipPolicy(
            id=ids["pol_tribal"],
            community_slug="sovereign-council-parity",
            community_name="Sovereign Archival Council",
            access_level="COMMUNITY_STEWARD_GATED",
            forbid_generative_training=True,
            required_attribution_notice="Governed under Sovereign Archival Council CARE protocol.",
        )
    )

    # Places & Locations
    pl_manzanar = Place(
        id=ids["pl_manzanar"],
        ark_id=mint_ark(ArkObjectKind.PLACE, "manzanar-parity"),
        canonical_name="Manzanar War Relocation Center",
    )
    pl_rock = Place(
        id=ids["pl_rock"],
        ark_id=mint_ark(ArkObjectKind.PLACE, "rock-springs-parity"),
        canonical_name="Rock Springs, Sweetwater County",
    )
    session.add_all([pl_manzanar, pl_rock])
    session.flush()

    session.add_all(
        [
            PlaceLocation(
                id=ids["loc_manzanar"],
                place_id=pl_manzanar.id,
                spatial_precision=SpatialPrecision.EXACT_PARCEL_OR_STRUCTURE.value,
                uncertainty_radius_meters=120.0,
                latitude=36.7278,
                longitude=-118.1545,
            ),
            PlaceLocation(
                id=ids["loc_rock"],
                place_id=pl_rock.id,
                spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID.value,
                uncertainty_radius_meters=2500.0,
                latitude=41.5875,
                longitude=-109.2029,
            ),
        ]
    )

    # 5 public graph entities E0..E4 + 2 gated entities (E_gated -> E_behind_gated) + 1 living private person
    e_nodes = [
        Entity(
            id=ids[f"e{i}"],
            ark_id=mint_ark(ArkObjectKind.ENTITY, f"parity-node-{i}"),
            entity_type="NEWSPAPER_ORGANIZATION" if i == 0 else "HISTORICAL_EVENT",
            canonical_label=(
                "Manzanar Free Press"
                if i == 0
                else ("Rock Springs Massacre" if i == 1 else f"Historical Node {i}")
            ),
            description=(
                "Camp newspaper published by incarcerated Japanese Americans at Manzanar"
                if i == 0
                else f"Documented historical referent {i}"
            ),
        )
        for i in range(5)
    ]
    e_gated = Entity(
        id=ids["e_gated"],
        ark_id=mint_ark(ArkObjectKind.ENTITY, "parity-gated-oral"),
        entity_type="CULTURAL_HERITAGE",
        canonical_label="Winter Ceremonial Song Cycle",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
        stewardship_communities_json=["sovereign-council-parity"],
    )
    e_behind_gated = Entity(
        id=ids["e_behind_gated"],
        ark_id=mint_ark(ArkObjectKind.ENTITY, "parity-behind-gated"),
        entity_type="HISTORICAL_ACTOR",
        canonical_label="Elder Lineage Narrator",
        stewardship_communities_json=["sovereign-council-parity"],
    )
    e_living = Entity(
        id=ids["e_living"],
        ark_id=mint_ark(ArkObjectKind.ENTITY, "parity-living-witness"),
        entity_type="PERSON",
        canonical_label="Living Private Witness Roe",
        is_living_person=True,
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
    )
    session.add_all([*e_nodes, e_gated, e_behind_gated, e_living])
    session.flush()

    session.add(
        EntityAlias(
            id=ids["alias_manzanar"],
            entity_id=e_nodes[0].id,
            name_variant="Manzanar Cooperative Camp Broadsheet",
            language_code="en",
        )
    )
    session.add(
        CommunityNarrativeLayer(
            id=ids["narrative_e0"],
            target_entity_id=e_nodes[0].id,
            community_slug="nikkei-heritage-archive",
            perspective_title="Incarcerated Journalists Perspective",
            contextual_narrative="Editorial autonomy negotiated under wartime camp censorship.",
            citing_assertion_ids_json=[str(ids["asrt_manzanar"])],
            steward_contributor_id="steward_nikkei_1",
            created_at=datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC),
        )
    )

    # Sources & EvidenceSpans
    src_mfp = SourceArtifact(
        id=ids["src_mfp"],
        ark_id=mint_ark(ArkObjectKind.SOURCE, "mfp-1943-parity"),
        uri="https://www.loc.gov/item/mfp-1943-06-15-parity",
        title="Manzanar Free Press Issue June 15, 1943",
        source_type="NEWSPAPER",
        reported_edtf="1943-06-15",
        content_sha256="1" * 64,
    )
    src_rs = SourceArtifact(
        id=ids["src_rs"],
        ark_id=mint_ark(ArkObjectKind.SOURCE, "qing-1885-parity"),
        uri="https://catalog.archives.gov/id/qing-1885-parity",
        title="Qing Diplomatic Memorial on Rock Springs (Nov 1885)",
        source_type="DIPLOMATIC_DISPATCH",
        reported_edtf="1885-11-18",
        content_sha256="2" * 64,
    )
    session.add_all([src_mfp, src_rs])
    session.flush()

    sp_mfp = EvidenceSpan(
        id=ids["sp_mfp"],
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-mfp-parity"),
        source_id=src_mfp.id,
        exact_quote="Editorial on Block 14 cooperative store governance at Manzanar.",
        span_sha256="3" * 64,
    )
    sp_rs_sup = EvidenceSpan(
        id=ids["sp_rs_sup"],
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-rs-sup-parity"),
        source_id=src_rs.id,
        exact_quote="Twenty-eight Chinese coal miners killed at Rock Springs on September 2, 1885.",
        span_sha256="4" * 64,
    )
    sp_rs_con = EvidenceSpan(
        id=ids["sp_rs_con"],
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-rs-con-parity"),
        source_id=src_rs.id,
        exact_quote="Territorial inquest claimed identities of rioters remained unknown.",
        span_sha256="5" * 64,
    )
    session.add_all([sp_mfp, sp_rs_sup, sp_rs_con])
    session.flush()

    def _add_asrt(
        *,
        aid: uuid.UUID,
        rid: uuid.UUID,
        subj: Entity,
        obj: Entity | None,
        place: Place | None,
        predicate: str,
        summary: str,
        edtf_str: str,
        pub_state: str = PublicationState.PUBLISHED.value,
        risk_tier: str = RiskTier.R0_PUBLIC_ARCHIVAL.value,
        communities: list[str] | None = None,
        vec: EpistemicStateVector | None = None,
        sup_spans: list[EvidenceSpan] | None = None,
        con_spans: list[EvidenceSpan] | None = None,
    ) -> Assertion:
        bounds = parse_edtf(edtf_str)
        e_vec = vec or EpistemicStateVector(
            evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
            corroboration_profile=CorroborationProfile(
                supporting_evidence_span_count=len(sup_spans or []),
                independent_provenance_chain_count=min(1, len(sup_spans or [])),
            ),
        )
        salt = "aa" * 32
        payload = {"aid": str(aid), "summary": summary, "edtf": edtf_str}
        digest = canonical_sha256(payload)
        commit = salted_envelope_commitment(salt, payload)

        asrt = Assertion(
            id=aid,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, aid),
            subject_entity_id=subj.id,
            object_entity_id=obj.id if obj else None,
            place_id=place.id if place else None,
            predicate=predicate,
            publication_state=pub_state,
            risk_tier=risk_tier,
            stewardship_communities_json=communities or [],
            record_salt_hex=salt,
        )
        session.add(asrt)
        session.flush()

        rev = AssertionRevision(
            id=rid,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, aid, version=1),
            assertion_id=aid,
            version_number=1,
            summary_statement=summary,
            valid_edtf=edtf_str,
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            comprehension_mode=e_vec.comprehension_mode.value,
            polarity=e_vec.polarity.value,
            evidentiary_status=e_vec.evidentiary_status.value,
            epistemic_vector_json=e_vec.model_dump(mode="json"),
            created_by="curator_parity",
            change_rationale="Parity fixture",
            canonical_sha256=digest,
            salted_commitment_hex=commit,
        )
        session.add(rev)
        session.flush()
        asrt.current_revision_id = rev.id

        for sp in sup_spans or []:
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=rev.id,
                    evidence_span_id=sp.id,
                    stance=EvidenceStance.SUPPORTS.value,
                )
            )
        for csp in con_spans or []:
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=rev.id,
                    evidence_span_id=csp.id,
                    stance=EvidenceStance.CONTRADICTS.value,
                )
            )
        session.flush()
        return asrt

    # Binary & unary assertions
    asrt_manzanar = _add_asrt(
        aid=ids["asrt_manzanar"],
        rid=ids["rev_manzanar"],
        subj=e_nodes[0],
        obj=e_nodes[1],
        place=pl_manzanar,
        predicate="documented_historical_precedent",
        summary="Manzanar Free Press documented cooperative governance on June 15, 1943.",
        edtf_str="1943-06-15",
        sup_spans=[sp_mfp],
        con_spans=[sp_rs_con],
    )
    asrt_competing = _add_asrt(
        aid=ids["asrt_competing"],
        rid=ids["rev_competing"],
        subj=e_nodes[0],
        obj=e_nodes[1],
        place=pl_manzanar,
        predicate="documented_historical_precedent",
        summary="Competing editorial framing disputing cooperative store founding date.",
        edtf_str="1943-08",
        vec=EpistemicStateVector(
            evidentiary_status=EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE
        ),
        sup_spans=[sp_rs_con],
    )
    _add_asrt(
        aid=ids["asrt_one_of_set"],
        rid=ids["rev_one_of_set"],
        subj=e_nodes[0],
        obj=None,
        place=pl_manzanar,
        predicate="printed_special_supplement",
        summary="Manzanar special supplement printed in one uncertain month [1942-02..1945-09].",
        edtf_str="[1942-02..1945-09]",
    )
    _add_asrt(
        aid=ids["asrt_rock"],
        rid=ids["rev_rock"],
        subj=e_nodes[1],
        obj=None,
        place=pl_rock,
        predicate="occurred_at",
        summary="Anti-Chinese labor violence occurred in Rock Springs on September 2, 1885.",
        edtf_str="1885-09-02",
        sup_spans=[sp_rs_sup],
    )
    _add_asrt(
        aid=ids["asrt_quarantine"],
        rid=ids["rev_quarantine"],
        subj=e_nodes[0],
        obj=None,
        place=pl_manzanar,
        predicate="machine_candidate",
        summary="Manzanar Free Press unverified machine candidate draft.",
        edtf_str="1943-06-15",
        pub_state=PublicationState.DRAFT_QUARANTINE.value,
        vec=EpistemicStateVector(
            evidentiary_status=EvidentiaryStatus.ALLEGED_UNVERIFIED,
            extraction_calibration=ExtractionCalibration(
                origin_mode=ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE,
                human_review_status=HumanReviewStatus.UNREVIEWED,
            ),
        ),
    )
    _add_asrt(
        aid=ids["asrt_gated"],
        rid=ids["rev_gated"],
        subj=e_gated,
        obj=None,
        place=None,
        predicate="documented_ceremony",
        summary="Winter Ceremonial Song Cycle preserved under community stewardship.",
        edtf_str="1935",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
        communities=["sovereign-council-parity"],
    )
    _add_asrt(
        aid=ids["asrt_living"],
        rid=ids["rev_living"],
        subj=e_living,
        obj=None,
        place=None,
        predicate="resided_in",
        summary="Living Private Witness Roe contemporary record.",
        edtf_str="2025-05-01",
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
    )
    asrt_tomb = _add_asrt(
        aid=ids["asrt_tomb"],
        rid=ids["rev_tomb"],
        subj=e_nodes[1],
        obj=None,
        place=pl_rock,
        predicate="withdrawn_claim",
        summary="Rock Springs withdrawn private letter claim.",
        edtf_str="1885-09-03",
    )
    execute_assertion_tombstone(
        session,
        assertion_id=asrt_tomb.id,
        reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
        public_tombstone_note="Withdrawn for parity tombstone check.",
    )

    # Cyclic multi-hop relationships:
    # Chain E0 -> E1 -> E2 -> E3 -> E4, plus cycles E1->E0, E3->E1, E4->E2,
    # plus gated branch E1 -> E_gated -> E_behind_gated!
    rel_specs = [
        ("rel_01", e_nodes[0], e_nodes[1], asrt_manzanar.id, asrt_competing.id),
        ("rel_12", e_nodes[1], e_nodes[2], None, None),
        ("rel_23", e_nodes[2], e_nodes[3], None, None),
        ("rel_34", e_nodes[3], e_nodes[4], None, None),
        ("rel_cycle_10", e_nodes[1], e_nodes[0], None, None),
        ("rel_cycle_31", e_nodes[3], e_nodes[1], None, None),
        ("rel_cycle_42", e_nodes[4], e_nodes[2], None, None),
        ("rel_1_gated", e_nodes[1], e_gated, None, None),
        ("rel_gated_behind", e_gated, e_behind_gated, None, None),
    ]
    for r_key, u_ent, v_ent, back_id, comp_id in rel_specs:
        session.add(
            HistoricalRelationship(
                id=ids[r_key],
                ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, f"parity-{r_key}"),
                from_entity_id=u_ent.id,
                to_entity_id=v_ent.id,
                relationship_semantics=(
                    RelationshipSemantics.DISPUTED_RELATIONSHIP.value
                    if comp_id
                    else RelationshipSemantics.DIRECTLY_DOCUMENTED.value
                ),
                relation_type="linked_in_archive",
                backing_assertion_id=back_id,
                competing_assertion_id=comp_id,
                epistemic_relation_type=(
                    EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value if comp_id else None
                ),
                rationale=f"Relationship {r_key}",
            )
        )
    session.commit()


def test_recursive_cte_subgraph_and_hybrid_search_postgres_sqlite_parity(tmp_path: Path) -> None:
    deterministic_ids = {
        key: uuid.uuid5(uuid.NAMESPACE_URL, f"https://sonderance.org/parity-test/{key}")
        for key in (
            "pol_tribal",
            "pl_manzanar",
            "pl_rock",
            "loc_manzanar",
            "loc_rock",
            "e0",
            "e1",
            "e2",
            "e3",
            "e4",
            "e_gated",
            "e_behind_gated",
            "e_living",
            "alias_manzanar",
            "narrative_e0",
            "src_mfp",
            "src_rs",
            "sp_mfp",
            "sp_rs_sup",
            "sp_rs_con",
            "asrt_manzanar",
            "rev_manzanar",
            "asrt_competing",
            "rev_competing",
            "asrt_one_of_set",
            "rev_one_of_set",
            "asrt_rock",
            "rev_rock",
            "asrt_quarantine",
            "rev_quarantine",
            "asrt_gated",
            "rev_gated",
            "asrt_living",
            "rev_living",
            "asrt_tomb",
            "rev_tomb",
            "rel_01",
            "rel_12",
            "rel_23",
            "rel_34",
            "rel_cycle_10",
            "rel_cycle_31",
            "rel_cycle_42",
            "rel_1_gated",
            "rel_gated_behind",
        )
    }

    sq_engine = build_engine(f"sqlite:///{tmp_path / 'parity_search_graph.sqlite'}")
    Base.metadata.create_all(sq_engine)
    init_fts5_if_sqlite(sq_engine)
    sq_sf = build_session_factory(sq_engine)

    try:
        with _isolated_postgres_engine() as (pg_engine, _schema):
            Base.metadata.create_all(pg_engine)
            init_postgres_search_if_postgresql(pg_engine)
            pg_sf = build_session_factory(pg_engine)

            with sq_sf() as sq_s, pg_sf() as pg_s:
                _seed_deterministic_parity_corpus(sq_s, deterministic_ids)
                _seed_deterministic_parity_corpus(pg_s, deterministic_ids)
                sync_fts5_knowledge_index(sq_s)
                sq_s.commit()

                # ---------------------------------------------------------------
                # A. Recursive CTE Cycle-Safe Multi-Hop Graph Traversal Parity
                # ---------------------------------------------------------------
                pub_set = {PublicationState.PUBLISHED.value}
                for hops in (1, 2, 3, 4):
                    cte_sq = _query_reachable_subgraph_cte(
                        sq_s, deterministic_ids["e0"], hops, pub_set
                    )
                    cte_pg = _query_reachable_subgraph_cte(
                        pg_s, deterministic_ids["e0"], hops, pub_set
                    )
                    assert cte_sq.min_hop_by_entity == cte_pg.min_hop_by_entity
                    assert cte_sq.relationship_ids == cte_pg.relationship_ids
                    assert cte_sq.assertion_ids == cte_pg.assertion_ids
                    assert cte_sq.sql_cycles_terminated == cte_pg.sql_cycles_terminated
                    if hops == 4:
                        assert cte_pg.sql_cycles_terminated >= 3

                    # Public caller: gated node AND node behind gated node are both blocked!
                    sub_sq_pub = explore_entity_subgraph(
                        sq_s,
                        seed_entity_id=deterministic_ids["e0"],
                        max_hops=hops,
                        caller_communities=set(),
                    )
                    sub_pg_pub = explore_entity_subgraph(
                        pg_s,
                        seed_entity_id=deterministic_ids["e0"],
                        max_hops=hops,
                        caller_communities=set(),
                    )
                    assert sub_sq_pub == sub_pg_pub
                    pub_node_ids = {n.entity_id for n in sub_pg_pub.nodes}
                    assert deterministic_ids["e_gated"] not in pub_node_ids
                    assert deterministic_ids["e_behind_gated"] not in pub_node_ids

                    # Accredited community steward: gated branch unlocks identically on both DBs!
                    sub_sq_stew = explore_entity_subgraph(
                        sq_s,
                        seed_entity_id=deterministic_ids["e0"],
                        max_hops=hops,
                        caller_communities={"sovereign-council-parity"},
                    )
                    sub_pg_stew = explore_entity_subgraph(
                        pg_s,
                        seed_entity_id=deterministic_ids["e0"],
                        max_hops=hops,
                        caller_communities={"sovereign-council-parity"},
                    )
                    assert sub_sq_stew == sub_pg_stew
                    if hops >= 3:
                        stew_node_ids = {n.entity_id for n in sub_pg_stew.nodes}
                        assert deterministic_ids["e_gated"] in stew_node_ids
                        assert deterministic_ids["e_behind_gated"] in stew_node_ids

                # ---------------------------------------------------------------
                # B. PostgreSQL ts_rank_cd + pg_trgm Scorer & Hybrid Search Parity
                # ---------------------------------------------------------------
                pg_direct_scores = _query_postgres_fts_trgm_scores(pg_s, "Manzanar Free Press")
                assert ("ENTITY", str(deterministic_ids["e0"])) in pg_direct_scores
                assert ("ASSERTION", str(deterministic_ids["asrt_manzanar"])) in pg_direct_scores
                assert ("EVIDENCE_SPAN", str(deterministic_ids["sp_mfp"])) in pg_direct_scores

                # pg_trgm word_similarity catches OCR-degraded query directly inside PostgreSQL
                pg_ocr_scores = _query_postgres_fts_trgm_scores(
                    pg_s, "Manzanar Frec Prcss cooperatlve"
                )
                assert ("ASSERTION", str(deterministic_ids["asrt_manzanar"])) in pg_ocr_scores

                # Compare hybrid_search across queries, temporal Allen filters, spatial & stewardship
                search_cases = [
                    {"query": "Manzanar Free Press"},
                    {"query": "Rock Springs coal miners"},
                    {"query": "Cooperative Camp Broadsheet"},
                    {
                        "query": "Manzanar Frec Prcss cooperatlve",
                        "doc_kinds": ("ASSERTION",),
                    },
                    {
                        "query": "Manzanar",
                        "doc_kinds": ("ASSERTION",),
                        "temporal_edtf": "1942-02/1945-09",
                        "allen_mode": "DEFINITELY_DURING",
                    },
                    {
                        "query": "Manzanar",
                        "doc_kinds": ("ASSERTION",),
                        "temporal_edtf": "1942-02/1945-09",
                        "allen_mode": "OVERLAPS",
                    },
                    {
                        "query": "",
                        "doc_kinds": ("ASSERTION",),
                        "temporal_edtf": "1900-01-01",
                        "allen_mode": "DEFINITELY_BEFORE",
                    },
                    {
                        "query": "",
                        "doc_kinds": ("ASSERTION",),
                        "bbox": SpatialBoundingBox(
                            min_lon=-119.0, min_lat=36.0, max_lon=-117.0, max_lat=37.5
                        ),
                        "allowed_spatial_precisions": [
                            SpatialPrecision.EXACT_PARCEL_OR_STRUCTURE
                        ],
                    },
                    {
                        "query": "Winter Ceremonial Song Cycle",
                        "doc_kinds": ("ASSERTION",),
                        "caller_communities": set(),
                    },
                    {
                        "query": "Winter Ceremonial Song Cycle",
                        "doc_kinds": ("ASSERTION",),
                        "caller_communities": {"sovereign-council-parity"},
                    },
                ]

                for kwargs in search_cases:
                    res_sq = hybrid_search(sq_s, **kwargs)  # type: ignore[arg-type]
                    res_pg = hybrid_search(pg_s, **kwargs)  # type: ignore[arg-type]

                    assert res_sq.total_hits == res_pg.total_hits, f"Mismatch for {kwargs}"
                    assert (
                        res_sq.filtered_by_stewardship_count
                        == res_pg.filtered_by_stewardship_count
                    ), f"Stewardship filter count mismatch for {kwargs}"
                    assert [h.ark_id for h in res_sq.hits] == [
                        h.ark_id for h in res_pg.hits
                    ], f"Hit ranking mismatch for {kwargs}"

                    returned_ids = {h.object_id for h in res_pg.hits}
                    assert deterministic_ids["asrt_quarantine"] not in returned_ids
                    assert deterministic_ids["asrt_tomb"] not in returned_ids
                    assert deterministic_ids["asrt_living"] not in returned_ids
    finally:
        sq_engine.dispose()
