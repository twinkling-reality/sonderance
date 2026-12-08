"""Unit tests for the Multi-Region Municipal Bias Panel (11th bundled manifest)
and the Cross-Community Falsifiable Hypothesis Discovery engine.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pyarrow.parquet as pq
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.discovery import (
    CatalogHypothesisMaterializationReport,
    materialize_cross_community_hypotheses,
)
from sonderance.discovery.catalog_hypotheses import CROSS_COMMUNITY_HYPOTHESIS_BLUEPRINTS
from sonderance.discovery.connections import ConnectionClass
from sonderance.dynamics.specs import MissingnessRegime, SourceModality
from sonderance.ingestion.adapters.curated_corpus import load_foundational_public_domain_corpus
from sonderance.ingestion.batch_manifests import (
    execute_batch_manifest,
    list_bundled_manifests,
    load_manifest_file,
)
from sonderance.ingestion.security import (
    TIER_3_RESTRICTED_DOMAINS,
    inspect_and_sanitize_archival_text,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import EvidentiaryStatus, PublicationState
from sonderance.kernel.lineage import count_independent_provenance_chains
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    Entity,
    HistoricalRelationship,
    LineageEdge,
    LineageNode,
    R3ContemporaryCaseEnvelope,
    SourceArtifact,
    StatisticalDataset,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFESTS_DIR = REPO_ROOT / "src" / "sonderance" / "ingestion" / "manifests"
MULTI_REGION_MANIFEST = MANIFESTS_DIR / "us_multi_region_municipal_bias_panels_2016_2026.yaml"
CONTEMPORARY_R3_MANIFEST = (
    MANIFESTS_DIR / "contemporary_multi_track_and_r3_cases_2001_2026.yaml"
)
MULTI_REGION_PARQUET = (
    MANIFESTS_DIR / "data" / "us_multi_region_municipal_bias_panels_2016_2026.parquet"
)
CENSUS_COUNTY_PARQUET = (
    MANIFESTS_DIR / "data" / "us_county_decennial_denominators_2010_2020.parquet"
)

EXPECTED_COLUMNS: tuple[str, ...] = (
    "jurisdiction_key",
    "census_region",
    "subregion",
    "county_fips",
    "jurisdiction_name",
    "reporting_scope_regime",
    "year",
    "is_partial_year_right_truncated",
    "bias_category_normalized",
    "incident_count",
    "county_total_population_2020",
    "county_asian_alone_pop_2020",
    "county_black_alone_pop_2020",
    "county_hispanic_pop_2020",
)

FORBIDDEN_PII_COLUMN_TOKENS: frozenset[str] = frozenset(
    {
        "id",
        "incident_number",
        "case_number",
        "incident_date",
        "date_of_incident",
        "date",
        "address",
        "street",
        "zip",
        "zipcode",
        "zip_code",
        "victim",
        "suspect",
        "offender",
        "district",
        "sector",
        "precinct",
        "name",
    }
)

ALLOWED_BIAS_CATEGORIES: frozenset[str] = frozenset(
    {
        "ANTI_JEWISH",
        "ANTI_BLACK",
        "ANTI_ASIAN",
        "ANTI_HISPANIC_LATINO",
        "ANTI_LGBTQ",
        "ANTI_ISLAMIC_ARAB_SIKH",
        "ANTI_WHITE",
        "ANTI_OTHER_OR_MULTI_BIAS",
    }
)


@pytest.fixture()
def db_and_cas(tmp_path: Path) -> tuple[sessionmaker[Session], ContentAddressedStore]:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    factory = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")
    return factory, cas


# ===========================================================================
# PART A: MULTI-REGION MUNICIPAL BIAS PANEL PARQUET & 11th YAML MANIFEST
# ===========================================================================


def test_multi_region_parquet_schema_zero_pii_and_census_denominators() -> None:
    assert MULTI_REGION_PARQUET.is_file()
    pf = pq.ParquetFile(MULTI_REGION_PARQUET)
    assert pf.metadata.num_row_groups >= 1
    assert pf.metadata.row_group(0).column(0).compression == "ZSTD"

    table = pf.read()
    assert tuple(table.column_names) == EXPECTED_COLUMNS
    assert table.num_rows > 0

    # Strict zero-PII column check
    for col in table.column_names:
        norm = col.strip().lower()
        assert norm not in FORBIDDEN_PII_COLUMN_TOKENS, f"Forbidden PII column found: {col!r}"
        assert table[col].null_count == 0, f"Unexpected null value in column {col!r}"

    rows = table.to_pylist()

    # Deterministic sort order by (jurisdiction_key, year, bias_category_normalized)
    sort_keys = [
        (r["jurisdiction_key"], r["year"], r["bias_category_normalized"]) for r in rows
    ]
    assert sort_keys == sorted(sort_keys)
    assert len(set(sort_keys)) == len(sort_keys), "Duplicate (jurisdiction, year, bias) keys found"

    # Expected 3 jurisdictions, regions, subregions, FIPS, and explicit scope regimes
    jurisdiction_meta = {
        (
            r["jurisdiction_key"],
            r["census_region"],
            r["subregion"],
            r["county_fips"],
            r["reporting_scope_regime"],
        )
        for r in rows
    }
    assert jurisdiction_meta == {
        (
            "montgomery_county_md",
            "South",
            "Mid-Atlantic",
            "24031",
            "MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS",
        ),
        (
            "austin_travis_county_tx",
            "South",
            "West South Central",
            "48453",
            "APD_CRIMINAL_HATE_CRIMES_ONLY",
        ),
        (
            "bloomington_monroe_county_in",
            "Midwest",
            "East North Central",
            "18105",
            "BPD_CRIMINAL_HATE_CRIMES_ONLY",
        ),
    }

    # Load 2020 Decennial Census denominators directly from bundled county Parquet sidecar
    census_rows = pq.read_table(CENSUS_COUNTY_PARQUET).to_pylist()
    census_2020_by_fips = {
        r["county_fips"]: r
        for r in census_rows
        if r["census_year"] == 2020 and r["county_fips"] in {"24031", "48453", "18105"}
    }
    assert set(census_2020_by_fips.keys()) == {"24031", "48453", "18105"}

    for row in rows:
        assert 2016 <= row["year"] <= 2026
        assert row["is_partial_year_right_truncated"] is (row["year"] == 2026)
        assert row["bias_category_normalized"] in ALLOWED_BIAS_CATEGORIES
        assert row["incident_count"] > 0

        # Strictly positive Census 2020 denominators matching bundled county table verbatim
        expected_census = census_2020_by_fips[row["county_fips"]]
        assert row["county_total_population_2020"] == expected_census["total_population"]
        assert row["county_asian_alone_pop_2020"] == expected_census["asian_alone_pop"]
        assert row["county_black_alone_pop_2020"] == expected_census["black_alone_pop"]
        assert row["county_hispanic_pop_2020"] == expected_census["hispanic_or_latino_pop"]
        assert row["county_total_population_2020"] > 0
        assert row["county_asian_alone_pop_2020"] > 0
        assert row["county_black_alone_pop_2020"] > 0
        assert row["county_hispanic_pop_2020"] > 0

    # Confirm 2026 partial-year right-truncation flag is active on 2026 rows
    rows_2026 = [r for r in rows if r["year"] == 2026]
    assert len(rows_2026) > 0
    assert all(r["is_partial_year_right_truncated"] is True for r in rows_2026)


def test_multi_region_manifest_sha256_receipts_and_idempotent_ingestion(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas
    assert MULTI_REGION_MANIFEST.is_file()

    # Verify live HarvestReceipt[1..3] comments with 64-hex SHA-256 digests in YAML header
    raw_yaml = MULTI_REGION_MANIFEST.read_text(encoding="utf-8")
    for idx in (1, 2, 3):
        pattern = (
            rf"# HarvestReceipt\[{idx}\]:.*http_status=200.*"
            r"response_sha256=[0-9a-f]{64}.*request_uri=https://"
        )
        assert re.search(pattern, raw_yaml), f"Missing or malformed HarvestReceipt[{idx}] header"

    # Parse manifest via load_manifest_file and verify exact Parquet SHA-256 & metadata
    manifest = load_manifest_file(MULTI_REGION_MANIFEST)
    assert manifest.manifest_slug == "us-multi-region-municipal-bias-panels-2016-2026"
    assert manifest.manifest_version == "1.0.0"
    assert len(manifest.statistical_datasets) == 1

    ds_spec = manifest.statistical_datasets[0]
    assert ds_spec.slug == "us_multi_region_municipal_bias_panels_2016_2026"
    assert ds_spec.version == "1.0.0"
    assert ds_spec.source_modality == SourceModality.ADMINISTRATIVE_POLICE
    assert ds_spec.missingness_regime == MissingnessRegime.MNAR
    assert ds_spec.rows_parquet_file == "data/us_multi_region_municipal_bias_panels_2016_2026.parquet"

    actual_sha256 = hashlib.sha256(MULTI_REGION_PARQUET.read_bytes()).hexdigest()
    assert ds_spec.rows_parquet_sha256 == actual_sha256

    assert list(ds_spec.population_cols) == [
        "county_total_population_2020",
        "county_asian_alone_pop_2020",
        "county_black_alone_pop_2020",
        "county_hispanic_pop_2020",
    ]
    assert list(ds_spec.count_cols) == ["incident_count"]

    break_codes = {b.get("code") for b in ds_spec.known_measurement_breaks}
    assert "REPORTING_SCOPE_REGIME_INCOMPARABILITY_MCPD_VS_APD_BPD" in break_codes
    assert "2026_PARTIAL_YEAR_RIGHT_TRUNCATION" in break_codes

    expected_rows = pq.read_table(MULTI_REGION_PARQUET).num_rows

    # Execute manifest end-to-end in SQLite and verify idempotency on second pass
    with session_factory() as session:
        rep_first = execute_batch_manifest(session, cas, MULTI_REGION_MANIFEST)
        session.commit()

        assert rep_first.ingested_count == 1
        assert rep_first.skipped_idempotent_count == 0
        assert rep_first.quarantined_count == 0

        ds = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == "us_multi_region_municipal_bias_panels_2016_2026"
            )
        )
        assert ds is not None
        assert ds.row_count == expected_rows
        assert ds.source_modality == SourceModality.ADMINISTRATIVE_POLICE.value
        assert ds.missingness_regime == MissingnessRegime.MNAR.value

        rep_second = execute_batch_manifest(session, cas, MULTI_REGION_MANIFEST, resume=True)
        session.commit()

        assert rep_second.ingested_count == 0
        assert rep_second.skipped_idempotent_count == 1
        assert rep_second.quarantined_count == 0
        assert (
            session.scalar(select(func.count()).select_from(StatisticalDataset)) == 1
        )


# ===========================================================================
# PART B: CROSS-COMMUNITY FALSIFIABLE HYPOTHESIS DISCOVERY ENGINE
# ===========================================================================


def test_materialize_hypotheses_gracefully_skips_on_empty_and_partial_catalog(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    with session_factory() as session:
        # 1. Empty database: skips all 7 blueprints cleanly without raising
        empty_report = materialize_cross_community_hypotheses(session)
        assert isinstance(empty_report, CatalogHypothesisMaterializationReport)
        assert empty_report.total_blueprints == 7
        assert empty_report.created_count == 0
        assert empty_report.reused_count == 0
        assert empty_report.skipped_missing_grounding_count == 7
        assert len(empty_report.skipped_titles) == 7
        assert len(empty_report.hypotheses) == 0

        # 2. Partial database (foundational corpus only, before bundled manifests):
        #    never crashes even when manifest-only endpoints are absent
        load_foundational_public_domain_corpus(session, cas)
        session.commit()
        partial_report = materialize_cross_community_hypotheses(session)
        assert partial_report.total_blueprints == 7
        assert (
            partial_report.created_count
            + partial_report.reused_count
            + partial_report.skipped_missing_grounding_count
            == 7
        )
        assert partial_report.skipped_missing_grounding_count > 0


def test_materialize_cross_community_hypotheses_full_catalog_and_idempotency(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas
    bundled_paths = list_bundled_manifests()
    assert MULTI_REGION_MANIFEST in bundled_paths
    assert CONTEMPORARY_R3_MANIFEST in bundled_paths

    with session_factory() as session:
        load_foundational_public_domain_corpus(session, cas)
        for path in bundled_paths:
            execute_batch_manifest(session, cas, path, resume=True)
        session.commit()

        baseline_hyp_count = session.scalar(
            select(func.count()).select_from(ConnectionHypothesisRecord)
        )
        assert baseline_hyp_count is not None and baseline_hyp_count >= 3

        # Pass 1: materialize all 7 cross-community structural hypotheses
        report_first = materialize_cross_community_hypotheses(session)
        session.commit()

        assert report_first.total_blueprints == 7
        assert report_first.created_count == 7
        assert report_first.reused_count == 0
        assert report_first.skipped_missing_grounding_count == 0
        assert len(report_first.created_arks) == 7
        assert len(report_first.reused_arks) == 0
        assert len(report_first.hypotheses) == 7

        total_after_first = session.scalar(
            select(func.count()).select_from(ConnectionHypothesisRecord)
        )
        assert total_after_first is not None and total_after_first >= 10

        expected_titles = {bp.title for bp in CROSS_COMMUNITY_HYPOTHESIS_BLUEPRINTS}
        materialized_titles = {h.title for h in report_first.hypotheses}
        assert materialized_titles == expected_titles

        # Verify hard epistemic invariants, live-DB negative-control execution, and Lineage DAG
        for hyp in report_first.hypotheses:
            assert hyp.status == "PUBLISHED_HYPOTHESIS"
            assert hyp.from_entity_id != hyp.to_entity_id
            assert len(hyp.supporting_assertion_ids_json) >= 3
            assert len(hyp.structural_divergences_json) >= 4
            assert hyp.falsification_criteria.strip() != ""
            assert len(hyp.required_assumptions_json) >= 2

            # Every supporting assertion ID resolves to a PUBLISHED, non-tombstoned Assertion
            for raw_aid in hyp.supporting_assertion_ids_json:
                asrt = session.get(Assertion, uuid.UUID(raw_aid))
                assert asrt is not None
                assert asrt.tombstoned_at is None
                assert asrt.publication_state == PublicationState.PUBLISHED.value

            # Live-DB negative-control query executed with non-empty cohort & negative controls
            neg_ctrl = hyp.negative_control_summary_json
            assert neg_ctrl["executed_against_live_db"] is True
            assert neg_ctrl["comparable_cohort_size"] > 0
            assert neg_ctrl["negative_unobserved_count"] > 0

            # Universal Lineage DAG node and SUPPORTS_HYPOTHESIS edges exist
            hyp_node = session.scalar(
                select(LineageNode).where(
                    LineageNode.node_kind == "HYPOTHESIS",
                    LineageNode.object_id == hyp.id,
                )
            )
            assert hyp_node is not None
            edge_count = session.scalar(
                select(func.count())
                .select_from(LineageEdge)
                .where(
                    LineageEdge.downstream_node_id == hyp_node.id,
                    LineageEdge.derivation_role == "SUPPORTS_HYPOTHESIS",
                )
            )
            assert edge_count == len(hyp.supporting_assertion_ids_json)

        # Verify Jacky Liang is anchored into BOTH Hypothesis #6 and Hypothesis #7
        jacky_entity = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Jacky' Liang%"))
        )
        assert jacky_entity is not None
        jacky_assertion_ids = {
            str(a.id)
            for a in session.scalars(
                select(Assertion).where(
                    Assertion.subject_entity_id == jacky_entity.id,
                    Assertion.publication_state == PublicationState.PUBLISHED.value,
                    Assertion.tombstoned_at.is_(None),
                )
            ).all()
        }
        assert len(jacky_assertion_ids) >= 4

        hyp_by_title = {h.title: h for h in report_first.hypotheses}
        hyp_6 = hyp_by_title[
            "Federal Demographic Taxonomy Breaks & Dual-Modality Bias Measurement Divergence Arc (1997-2026)"
        ]
        hyp_7 = hyp_by_title[
            "Statutory Hate-Crime Charging Divergence, Multi-Track Juvenile/Competency "
            "Routing & Historical Sentencing Gaps (1982-2026)"
        ]

        assert hyp_6.to_entity_id == jacky_entity.id
        assert jacky_assertion_ids & set(hyp_6.supporting_assertion_ids_json)

        assert hyp_7.connection_class == ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE.value
        assert hyp_7.to_entity_id == jacky_entity.id
        from_ent_7 = session.get(Entity, hyp_7.from_entity_id)
        assert from_ent_7 is not None
        assert "United States v. Ebens" in from_ent_7.canonical_label
        assert jacky_assertion_ids & set(hyp_7.supporting_assertion_ids_json)
        assert len(hyp_7.supporting_assertion_ids_json) >= 11
        assert len(hyp_7.structural_divergences_json) >= 5

        # Pass 2: strictly idempotent — 0 created, 7 reused, identical ARKs & row count
        report_second = materialize_cross_community_hypotheses(session)
        session.commit()

        assert report_second.total_blueprints == 7
        assert report_second.created_count == 0
        assert report_second.reused_count == 7
        assert report_second.skipped_missing_grounding_count == 0
        assert report_second.created_arks == ()
        assert report_second.reused_arks == report_first.created_arks

        total_after_second = session.scalar(
            select(func.count()).select_from(ConnectionHypothesisRecord)
        )
        assert total_after_second == total_after_first


# ===========================================================================
# PART C: CONTEMPORARY MULTI-TRACK R3 CORPUS — JACKY LIANG CORROBORATION,
#         MINOR PRIVACY, AND 2-HOP NYC SUBGRAPH
# ===========================================================================


def test_contemporary_r3_manifest_jacky_liang_corroboration_privacy_and_subgraph(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas
    assert CONTEMPORARY_R3_MANIFEST.is_file()

    manifest = load_manifest_file(CONTEMPORARY_R3_MANIFEST)
    assert manifest.manifest_slug == "contemporary-multi-track-and-r3-cases-2001-2026"
    assert len(manifest.sources) >= 20
    assert len(manifest.entities) >= 17
    assert len(manifest.assertions) >= 20
    assert len(manifest.relationships) >= 12

    # Enforce Tier-3 restricted domain exclusion and zero CaMeL/living-PII flags across all sources
    for src_spec in manifest.sources:
        hostname = (urlsplit(src_spec.uri).hostname or "").lower().rstrip(".")
        for restricted in TIER_3_RESTRICTED_DOMAINS:
            assert hostname != restricted and not hostname.endswith(f".{restricted}")
        scan = inspect_and_sanitize_archival_text(
            src_spec.raw_text,
            risk_tier=src_spec.risk_tier,
        )
        assert scan.injection_detected is False
        assert scan.living_pii_detected is False

    with session_factory() as session:
        # Pass 1: clean ingestion with zero quarantined items
        rep_first = execute_batch_manifest(session, cas, CONTEMPORARY_R3_MANIFEST)
        session.commit()
        assert rep_first.quarantined_count == 0
        assert rep_first.ingested_count == rep_first.total_items
        assert rep_first.skipped_idempotent_count == 0

        # Pass 2: strictly idempotent with zero duplicates and zero quarantined items
        rep_second = execute_batch_manifest(
            session, cas, CONTEMPORARY_R3_MANIFEST, resume=True
        )
        session.commit()
        assert rep_second.quarantined_count == 0
        assert rep_second.ingested_count == 0
        assert rep_second.skipped_idempotent_count == rep_second.total_items

        # Verify Jacky Liang has >= 4 PUBLISHED assertions and >= 3 independent provenance chains
        jacky_entity = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Jacky' Liang%"))
        )
        assert jacky_entity is not None

        jacky_assertions = list(
            session.scalars(
                select(Assertion).where(
                    Assertion.subject_entity_id == jacky_entity.id,
                    Assertion.publication_state == PublicationState.PUBLISHED.value,
                    Assertion.tombstoned_at.is_(None),
                )
            ).all()
        )
        assert len(jacky_assertions) >= 4

        all_jacky_span_ids: list[uuid.UUID] = []
        split_track_assertion: Assertion | None = None
        for asrt in jacky_assertions:
            assert asrt.current_revision_id is not None
            rev = session.get(AssertionRevision, asrt.current_revision_id)
            assert rev is not None
            assert rev.evidentiary_status == EvidentiaryStatus.CORROBORATED_MULTI_SOURCE.value
            links = session.scalars(
                select(AssertionEvidenceLink).where(
                    AssertionEvidenceLink.assertion_revision_id == rev.id
                )
            ).all()
            assert len(links) >= 2
            all_jacky_span_ids.extend(link.evidence_span_id for link in links)
            if (
                asrt.predicate
                == "PROSECUTED_ACROSS_SPLIT_YOUTH_PART_AND_FAMILY_COURT_WITHOUT_CURRENT_BIAS_ENHANCEMENT"
            ):
                split_track_assertion = asrt
                assert (
                    count_independent_provenance_chains(
                        session, [link.evidence_span_id for link in links]
                    )
                    >= 4
                )

        assert split_track_assertion is not None
        assert count_independent_provenance_chains(session, all_jacky_span_ids) >= 4

        # Verify zero minor PII across R3 envelope, case profile, and corroborating sources
        r3_env = session.scalar(
            select(R3ContemporaryCaseEnvelope).where(
                R3ContemporaryCaseEnvelope.event_entity_id == jacky_entity.id
            )
        )
        assert r3_env is not None
        assert r3_env.private_living_persons_redacted is True
        assert r3_env.bias_motive_established_in_law is False
        assert len(r3_env.official_charges_json) == 3
        for charge in r3_env.official_charges_json:
            assert charge.get("is_minor_respondent") is True
            assert charge.get("presumed_innocent") is True
            lower_keys = {str(k).strip().lower() for k in charge}
            assert not (lower_keys & {"full_legal_name", "suspect_name", "minor_initials"})

        case_profile = session.scalar(
            select(CaseClassificationProfile).where(
                CaseClassificationProfile.event_entity_id == jacky_entity.id
            )
        )
        assert case_profile is not None
        assert case_profile.redacted_dimension_count == 1
        assert case_profile.observed_dimension_ratio >= 0.90

        # Confirm the 3 new independent corroborating sources are persisted with official URIs
        expected_uris = {
            "https://www.nyc.gov/site/ocme/news/2026/december-5-2026-homicide-determination-jie-cai-liang",
            "https://www.nysenate.gov/legislation/laws/PEN/485.05",
            "https://council.nyc.gov/press/2026/12/05/brooklyn-bridge-memorial-march-jie-cai-jacky-liang-transit-safety/",
        }
        persisted_uris = set(
            session.scalars(
                select(SourceArtifact.uri).where(SourceArtifact.uri.in_(expected_uris))
            ).all()
        )
        assert persisted_uris == expected_uris

        # Verify 2-hop subgraph rooted at Jacky Liang has >= 6 nodes including NYC counterparts & statute
        visited_ids: set[uuid.UUID] = {jacky_entity.id}
        frontier_ids: set[uuid.UUID] = {jacky_entity.id}
        for _ in range(2):
            rels = session.scalars(
                select(HistoricalRelationship).where(
                    HistoricalRelationship.from_entity_id.in_(frontier_ids)
                    | HistoricalRelationship.to_entity_id.in_(frontier_ids)
                )
            ).all()
            next_ids: set[uuid.UUID] = set()
            for rel in rels:
                next_ids.add(rel.from_entity_id)
                next_ids.add(rel.to_entity_id)
            frontier_ids = next_ids - visited_ids
            visited_ids |= next_ids

        assert len(visited_ids) >= 6
        subgraph_labels = {
            ent.canonical_label
            for ent in session.scalars(select(Entity).where(Entity.id.in_(visited_ids))).all()
        }
        for required_substring in (
            "Jacky' Liang",
            "Michelle Alyssa Go",
            "Yao Pan Ma",
            "GuiYing Ma",
            "Christina Yuna Lee",
            "New York Penal Law § 485.05",
        ):
            assert any(
                required_substring in label for label in subgraph_labels
            ), f"Expected 2-hop subgraph node matching {required_substring!r}, got {subgraph_labels}"
