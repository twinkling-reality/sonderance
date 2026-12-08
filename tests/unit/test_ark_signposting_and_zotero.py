"""Unit tests for universal ARK citations, FAIR Signposting (RFC 8574/9264), Zotero/COinS, and ARK resolution."""

from __future__ import annotations

import ast
import hashlib
import json
import sys
import urllib.parse
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from sonderance.kernel import citations as citations_mod
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    ResolvedArkPayload,
    TombstoneReasonCode,
    build_fair_signposting_links,
    create_publication_snapshot,
    execute_assertion_tombstone,
    execute_source_tombstone,
    generate_citation_bundle,
    negotiate_ark_media_type,
    resolve_ark_representation,
)
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    EpistemicStateVector,
    EvidentiaryStatus,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    SyntheticLeakageError,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
    synthetic_uuid,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityStewardshipPolicy,
    ConnectionHypothesisRecord,
    ContributionRecord,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    Place,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
    StewardIdentity,
    SynthesisArtifact,
)

FORBIDDEN_OUTER_RINGS = frozenset(
    {
        "ingestion",
        "discovery",
        "dynamics",
        "community",
        "understanding",
        "api",
        "worker",
        "config",
        "cli",
        "evaluation",
    }
)


class _FolioHtmlInspector(HTMLParser):
    """Strict stdlib HTML5 parser extracting meta tags, links, JSON-LD scripts, and COinS spans."""

    def __init__(self) -> None:
        super().__init__()
        self.metas: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.scripts: list[tuple[dict[str, str], str]] = []
        self.coins_titles: list[str] = []
        self.external_script_srcs: list[str] = []
        self.external_stylesheets: list[str] = []
        self._active_script_attrs: dict[str, str] | None = None
        self._script_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        if tag == "meta":
            self.metas.append(attr_map)
        elif tag == "link":
            self.links.append(attr_map)
            if attr_map.get("rel") == "stylesheet" and attr_map.get("href"):
                self.external_stylesheets.append(attr_map["href"])
        elif tag == "script":
            if attr_map.get("src"):
                self.external_script_srcs.append(attr_map["src"])
            self._active_script_attrs = attr_map
            self._script_chunks = []
        elif tag == "span":
            classes = set(attr_map.get("class", "").split())
            if "Z3988" in classes and "title" in attr_map:
                self.coins_titles.append(attr_map["title"])

    def handle_data(self, data: str) -> None:
        if self._active_script_attrs is not None:
            self._script_chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._active_script_attrs is not None:
            self.scripts.append((self._active_script_attrs, "".join(self._script_chunks).strip()))
            self._active_script_attrs = None
            self._script_chunks = []


def test_ring0_citations_ast_import_isolation() -> None:
    citations_path = Path(citations_mod.__file__).resolve()
    tree = ast.parse(citations_path.read_text(encoding="utf-8"), filename=str(citations_path))

    allowed_kernel_submodules = {
        "cas",
        "epistemic",
        "ids",
        "lineage",
        "models",
        "stewardship",
    }

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_pkg = alias.name.split(".")[0]
                if top_pkg == "sonderance":
                    parts = alias.name.split(".")
                    assert len(parts) >= 2 and parts[1] == "kernel", (
                        f"Forbidden non-kernel import in Ring 0 citations.py: {alias.name}"
                    )
                    if len(parts) >= 3:
                        assert parts[2] in allowed_kernel_submodules
                else:
                    assert top_pkg in sys.stdlib_module_names or top_pkg == "sqlalchemy", (
                        f"Unexpected external dependency in Ring 0 citations.py: {alias.name}"
                    )
        elif isinstance(node, ast.ImportFrom):
            mod_name = node.module or ""
            top_pkg = mod_name.split(".")[0]
            if top_pkg == "sonderance":
                parts = mod_name.split(".")
                assert len(parts) >= 2 and parts[1] not in FORBIDDEN_OUTER_RINGS, (
                    f"Ring 0 citations.py imported outer ring: {mod_name}"
                )
                assert parts[1] == "kernel", f"Ring 0 citations.py imported {mod_name}"
                if len(parts) >= 3:
                    assert parts[2] in allowed_kernel_submodules, (
                        f"Unexpected kernel submodule import: {mod_name}"
                    )
            else:
                assert top_pkg in sys.stdlib_module_names or top_pkg == "sqlalchemy", (
                    f"Unexpected external dependency in Ring 0 citations.py: {mod_name}"
                )


def test_accept_header_and_format_override_negotiation() -> None:
    # Default & wildcard default to application/json
    assert negotiate_ark_media_type(None, None) == "application/json"
    assert negotiate_ark_media_type("", None) == "application/json"
    assert negotiate_ark_media_type("*/*", None) == "application/json"

    # Standard browser Accept header resolves to text/html
    browser_accept = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    assert negotiate_ark_media_type(browser_accept, None) == "text/html"

    # Quality weight ordering across scholarly formats
    assert (
        negotiate_ark_media_type(
            "text/html;q=0.5, application/vnd.citationstyles.csl+json;q=0.95, */*;q=0.1"
        )
        == "application/vnd.citationstyles.csl+json"
    )
    assert (
        negotiate_ark_media_type(
            "application/x-bibtex;q=0.7, application/x-research-info-systems;q=0.9"
        )
        == "application/x-research-info-systems"
    )
    assert (
        negotiate_ark_media_type("application/json;q=0.4, application/ld+json;q=0.85")
        == "application/ld+json"
    )
    assert (
        negotiate_ark_media_type("application/linkset+json;q=1.0, application/json;q=0.5")
        == "application/linkset+json"
    )
    assert negotiate_ark_media_type("application/json;q=0, */*;q=0.8") == "text/html"
    assert (
        negotiate_ark_media_type("application/json;q=0, text/html;q=0.6, */*;q=0.8")
        == "application/ld+json"
    )

    # ?format= overrides always take precedence over Accept header
    override_expectations = {
        "json": "application/json",
        "jsonld": "application/ld+json",
        "loud": "application/ld+json",
        "csl": "application/vnd.citationstyles.csl+json",
        "csl-json": "application/vnd.citationstyles.csl+json",
        "bibtex": "application/x-bibtex",
        "bib": "application/x-bibtex",
        "ris": "application/x-research-info-systems",
        "linkset": "application/linkset+json",
        "html": "text/html",
    }
    for alias, expected_media in override_expectations.items():
        assert negotiate_ark_media_type(browser_accept, alias) == expected_media

    with pytest.raises(ValueError, match="Unsupported ARK format override"):
        negotiate_ark_media_type(browser_accept, "marcxml-unsupported")


def test_universal_17_table_citations_orcid_signposting_and_version_pinning(
    tmp_path: Path,
) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    with session_factory() as session:
        # Register two active ORCID-verified stewards and one revoked steward
        session.add_all(
            [
                StewardIdentity(
                    actor_id="dr_mei_lin",
                    display_label="Dr. Mei Lin",
                    attestation_mode="ORCID_VERIFIED",
                    orcid_id="0000-0002-1825-0097",
                    orcid_verified_at=datetime.now(UTC),
                    ed25519_public_key_hex="11" * 32,
                    communities_json=["rock-springs-descendants"],
                    roles_json=["HISTORIAN_REVIEWER"],
                    key_fingerprint_sha256="a1" * 32,
                ),
                StewardIdentity(
                    actor_id="dr_chidi_okafor",
                    display_label="Dr. Chidi Okafor",
                    attestation_mode="ORCID_VERIFIED",
                    orcid_id="0000-0001-5109-3700",
                    orcid_verified_at=datetime.now(UTC),
                    ed25519_public_key_hex="22" * 32,
                    communities_json=["delta-archival-guild"],
                    roles_json=["HISTORIAN_REVIEWER"],
                    key_fingerprint_sha256="b2" * 32,
                ),
                StewardIdentity(
                    actor_id="revoked_contributor",
                    display_label="Former Contributor",
                    attestation_mode="ORCID_VERIFIED",
                    orcid_id="0000-0003-9999-8888",
                    ed25519_public_key_hex="33" * 32,
                    key_fingerprint_sha256="c3" * 32,
                    revoked_at=datetime.now(UTC),
                    revocation_reason="Key rotation supersession",
                ),
            ]
        )
        session.flush()

        # 1. SourceArtifact (src)
        raw_bytes = b"Consular diplomatic memorial regarding Sweetwater County claims, Nov 1885."
        sha_src, rel_src = cas.put_bytes(raw_bytes)
        src = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "consular-memorial-1885"),
            uri="https://www.loc.gov/item/consular-memorial-1885",
            title="Chinese Legation Diplomatic Note on Rock Springs Indemnities",
            source_type="DIPLOMATIC_CORRESPONDENCE",
            holding_institution="National Archives and Records Administration",
            copyright_status_uri="http://rightsstatements.org/vocab/NoC-US/1.0/",
            reported_edtf="1885-11-30",
            content_sha256=sha_src,
            cas_relpath=rel_src,
            raw_text=raw_bytes.decode("utf-8"),
        )
        session.add(src)
        session.flush()

        # 2. EvidenceSpan (span)
        span = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "consular-memorial-1885-p1"),
            source_id=src.id,
            exact_quote="Consular diplomatic memorial regarding Sweetwater County claims",
            char_start=0,
            char_end=63,
            span_sha256=hashlib.sha256(b"span-1").hexdigest(),
        )
        session.add(span)

        # 3. Entity (ent) & secondary Entity
        ent_a = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "rock-springs-1885"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="Rock Springs Anti-Chinese Riot & Indemnity (1885)",
            wikidata_qid="Q1054888",
        )
        ent_b = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "indemnity-act-1887"),
            entity_type="STATUTE",
            canonical_label=" Diplomatic Indemnity Appropriation Act of February 24, 1887",
        )
        session.add_all([ent_a, ent_b])

        # 4. Place (place)
        place = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "sweetwater-wy"),
            canonical_name="Rock Springs, Sweetwater County, Wyoming Territory",
            feature_class="P",
            attested_names_json=[{"name": "Rock Springs Coal Camp No. 6", "edtf": "1885"}],
        )
        session.add(place)

        # 5. SkosConcept (vocab)
        vocab = SkosConcept(
            ark_id=mint_ark(ArkObjectKind.VOCAB, "diplomatic-indemnity"),
            scheme_code="SOND_HIST_LEGAL",
            concept_slug="diplomatic-indemnity",
            pref_label_en="Diplomatic Ex Gratia Indemnity",
            scope_note="Statutory payment enacted without domestic criminal conviction.",
        )
        session.add(vocab)
        session.flush()

        # 6 & 7. Assertion (asrt) + AssertionRevision v1 and v2 (/v1, /v2)
        asrt_uuid = new_uuid7()
        salt = generate_record_salt()
        bounds = parse_edtf("1885-09-02/1887-02-24")
        vec = EpistemicStateVector(evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS)

        asrt = Assertion(
            id=asrt_uuid,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_uuid),
            subject_entity_id=ent_a.id,
            predicate="resulted_in_statutory_indemnity",
            object_entity_id=ent_b.id,
            place_id=place.id,
            latest_version_number=2,
            publication_state=PublicationState.PUBLISHED.value,
            record_salt_hex=salt,
        )
        session.add(asrt)
        session.flush()

        v1_payload = {"v": 1, "claim": "Initial archival estimate of $147,748.74 property loss."}
        v1_sha = canonical_sha256(v1_payload)
        rev_v1 = AssertionRevision(
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_uuid, version=1),
            assertion_id=asrt.id,
            version_number=1,
            summary_statement=v1_payload["claim"],
            valid_edtf="1885-09-02/1887-02-24",
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="dr_mei_lin",
            reviewed_by="revoked_contributor",
            change_rationale="Initial consular ledger transcription",
            canonical_sha256=v1_sha,
            salted_commitment_hex=salted_envelope_commitment(salt, v1_payload),
        )

        v2_payload = {
            "v": 2,
            "claim": "Congressional Act of Feb 24, 1887 appropriated $147,748.74 indemnity (24 Stat. 418).",
        }
        v2_sha = canonical_sha256(v2_payload)
        rev_v2 = AssertionRevision(
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_uuid, version=2),
            assertion_id=asrt.id,
            version_number=2,
            summary_statement=v2_payload["claim"],
            valid_edtf="1885-09-02/1887-02-24",
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="dr_mei_lin",
            reviewed_by="dr_chidi_okafor",
            change_rationale="Verified against 24 Stat. 418 roll verification",
            canonical_sha256=v2_sha,
            salted_commitment_hex=salted_envelope_commitment(salt, v2_payload),
        )
        session.add_all([rev_v1, rev_v2])
        session.flush()
        asrt.current_revision_id = rev_v2.id
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev_v2.id,
                evidence_span_id=span.id,
                stance="SUPPORTS",
            )
        )

        # 8. HistoricalRelationship (rel)
        rel = HistoricalRelationship(
            ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, "rock-springs-to-1887-act"),
            from_entity_id=ent_a.id,
            to_entity_id=ent_b.id,
            relationship_semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED.value,
            relation_type="STATUTORY_REPARATION_RESPONSE",
            backing_assertion_id=asrt.id,
            valid_edtf="1887-02-24",
            rationale="Direct legislative response to diplomatic note.",
        )
        session.add(rel)

        # 9. ConnectionHypothesisRecord (hyp)
        hyp = ConnectionHypothesisRecord(
            ark_id=mint_ark(ArkObjectKind.HYPOTHESIS, "indemnity-precedent-1887-1891"),
            connection_class="LEGAL_DOCTRINAL_PRECEDENT",
            from_entity_id=ent_a.id,
            to_entity_id=ent_b.id,
            title="1887 Rock Springs Indemnity as Precedent for 1891 New Orleans Diplomatic Settlement",
            proposed_mechanism="State Department ex gratia indemnity bypassing local jury nullification.",
            supporting_assertion_ids_json=[str(asrt.id)],
            contradicting_assertion_ids_json=[],
            structural_divergences_json=[
                "Treaty status difference",
                "Territorial vs State jurisdiction",
                "Executive vs Congressional appropriation mechanism",
            ],
            negative_control_summary_json={"placebo_matches": 0},
            falsification_criteria="Disproved if State Dept dispatches omit 1887 citation.",
            required_assumptions_json=["Archival completeness of Foreign Relations volumes"],
        )
        session.add(hyp)

        # 10. StatisticalDataset (ds)
        pq_sha, pq_rel, pq_schema = cas.put_parquet_rows([{"year": 1885, "claims_filed": 62}])
        ds = StatisticalDataset(
            ark_id=mint_ark(ArkObjectKind.DATASET, "wyoming-indemnity-claims-v1"),
            slug="wyoming-indemnity-claims",
            version="1.0.0",
            title="Sweetwater County Consular Property Loss Ledger",
            unit_of_analysis="claimant-household",
            universe_definition="Registered coal-camp households in Sept 1885",
            denominator_methodology="Union Pacific payroll + consular census",
            temporal_coverage_edtf="1885/1887",
            geographic_scope="Sweetwater County, Wyoming Territory",
            source_modality="CONSULAR_LEDGER",
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            parquet_sha256=pq_sha,
            parquet_cas_relpath=pq_rel,
            row_count=1,
            schema_json=pq_schema,
        )
        session.add(ds)
        session.flush()

        # 11. AnalyticalRun (run)
        run = AnalyticalRun(
            ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "run-claims-bounds-1"),
            dataset_id=ds.id,
            research_question="Partial-identification bounds on unrecorded household losses",
            method_family="MANSKI_MONOTONE_MISSINGNESS_BOUNDS",
            spec_ast_json={"estimator": "manski_mtr_mts"},
            spec_sha256="d" * 64,
            code_version="0.1.0",
            estimates_json={"lower": 147748.74, "upper": 198400.00},
            uncertainty_json={"ci_95": [147748.74, 205100.00]},
            canonical_sha256="e" * 64,
        )
        session.add(run)

        # 12. ForecastRegistration (fcst)
        fcst = ForecastRegistration(
            ark_id=mint_ark(ArkObjectKind.FORECAST, "fcst-abstention-1885"),
            dataset_id=ds.id,
            target_quantity="post_expulsion_return_rate",
            geographic_scope="Sweetwater County",
            training_period="1875/1885",
            horizon_periods=5,
            eligibility_gate_passed=False,
            failed_gate_code="STRUCTURAL_REGIME_BREAK",
            abstention_rationale="Armed expulsion invalidates pre-1885 stationarity.",
            model_spec_json={"family": "abstention_manski_fallback"},
            preregistration_sha256="f" * 64,
        )
        session.add(fcst)

        # 13. ResearchTask (task)
        task = ResearchTask(
            ark_id=mint_ark(ArkObjectKind.TASK, "locate-coroner-inquest-pages"),
            gap_category="MISSING_PRIMARY_CORROBORATION",
            title="Collate Sweetwater County Coroner Inquest Testimony (Sept 3, 1885)",
            description="Verify original inquest witness signatures.",
            target_entity_id=ent_a.id,
            target_assertion_id=asrt.id,
            priority_score=0.9125,
            priority_breakdown_json={"epig": 0.92, "bridge": 0.90},
        )
        session.add(task)
        session.flush()

        # 14. ContributionRecord (contrib)
        contrib = ContributionRecord(
            ark_id=mint_ark(ArkObjectKind.CONTRIBUTION, "contrib-ledger-errata-1"),
            contribution_type="PRIMARY_SOURCE_TRANSCRIPTION",
            research_task_id=task.id,
            contributor_id="dr_mei_lin",
            contributor_affiliation="Archival Research Collective",
            payload_json={"title": "Diplomatic Ledger Page 14 Bilingual Collation"},
        )
        session.add(contrib)
        session.flush()

        # 15. PublicationSnapshot (snap)
        snap = create_publication_snapshot(
            session,
            edition_tag="2026.12",
            title="Sonderance Sweetwater Archival Edition",
            assertion_ids=[asrt.id],
            responsible_contributors=["dr_mei_lin", "dr_chidi_okafor"],
        )

        # 16. SynthesisArtifact (plan)
        syn = SynthesisArtifact(
            ark_id=mint_ark(ArkObjectKind.PLAN, "plan-sweetwater-synthesis-1"),
            title="Evidentiary Synthesis of the 1885-1887 Rock Springs Diplomatic Indemnity",
            modality="EVIDENTIARY_DOSSIER",
            plan_payload_json={"focal_assertion_ark": asrt.ark_id},
            canonical_sha256="9" * 64,
        )
        session.add(syn)

        # 17. SpatialCrosswalk
        xwalk = SpatialCrosswalk(
            ark_id="ark:/99999/sond/vocab/xwalk-wyoming-terr-to-state-1890",
            slug="wyoming-terr-to-state-1890",
            version="1.1.0",
            title="Wyoming Territorial County (1885) to State County (1890) Areal Crosswalk",
            source_geography_regime="US_TERRITORY_COUNTY_1885",
            target_geography_regime="US_STATE_COUNTY_1890",
            valid_edtf="1885/1890",
            weighting_method="AREAL_POPULATION_HYBRID",
            methodology_note="NHGIS historical county boundary intersection weights.",
            source_uri="https://www.nhgis.org/documentation/gis-data",
            license_uri="https://creativecommons.org/licenses/by/4.0/",
            canonical_sha256="8" * 64,
        )
        session.add(xwalk)
        session.flush()

        all_17_arks_expected_ris: list[tuple[str, str]] = [
            (src.ark_id, "TY  - ELEC"),
            (span.ark_id, "TY  - CHAP"),
            (ent_a.ark_id, "TY  - CHAP"),
            (place.ark_id, "TY  - CHAP"),
            (vocab.ark_id, "TY  - CHAP"),
            (asrt.ark_id, "TY  - CHAP"),
            (rev_v1.ark_id, "TY  - CHAP"),
            (rel.ark_id, "TY  - CHAP"),
            (hyp.ark_id, "TY  - RPRT"),
            (ds.ark_id, "TY  - DATA"),
            (run.ark_id, "TY  - RPRT"),
            (fcst.ark_id, "TY  - RPRT"),
            (task.ark_id, "TY  - RPRT"),
            (contrib.ark_id, "TY  - RPRT"),
            (snap.ark_id, "TY  - DATA"),
            (syn.ark_id, "TY  - RPRT"),
            (xwalk.ark_id, "TY  - DATA"),
        ]

        required_active_keys = {
            "ark_id",
            "status",
            "persistent_url",
            "version",
            "content_sha256",
            "csl_json",
            "bibtex",
            "apa",
            "loud_jsonld",
            "item_type",
            "title",
            "authors",
            "issued_iso",
            "license_uri",
            "orcid_author_uris",
            "ris",
            "coins_context_object",
        }

        for target_ark, expected_ris_header in all_17_arks_expected_ris:
            bundle = generate_citation_bundle(
                session,
                ark_id=target_ark,
                base_url="https://archive.sonderance.org///",
            )
            assert required_active_keys.issubset(bundle.keys())
            assert bundle["status"] == "ACTIVE"
            assert bundle["persistent_url"] == f"https://archive.sonderance.org/{target_ark}"
            assert len(bundle["content_sha256"]) == 64
            assert len(bundle["issued_iso"]) == 10
            assert bundle["ris"].startswith(expected_ris_header)
            assert f"UR  - https://archive.sonderance.org/{target_ark}" in bundle["ris"]
            assert f"N1  - ARK: {target_ark}; SHA256: {bundle['content_sha256']}" in bundle["ris"]
            assert bundle["ris"].endswith("ER  - ")

            # Validate NISO Z39.88-2004 OpenURL COinS query payload
            coins_str = bundle["coins_context_object"]
            assert "rft_val_fmt=info%3Aofi%2Ffmt%3Akev%3Amtx%3Adc" in coins_str
            assert "rfr_id=info%3Asid%2Fsonderance.org" in coins_str
            parsed_coins = urllib.parse.parse_qs(coins_str)
            assert parsed_coins["ctx_ver"] == ["Z39.88-2004"]
            assert parsed_coins["rft_val_fmt"] == ["info:ofi/fmt:kev:mtx:dc"]
            assert parsed_coins["rft.title"] == [bundle["title"]]
            assert parsed_coins["rft.creator"] == bundle["authors"]
            assert parsed_coins["rft.date"] == [bundle["issued_iso"]]
            assert bundle["persistent_url"] in parsed_coins["rft.identifier"]
            assert target_ark in parsed_coins["rft.identifier"]

        # Version pinning: /v1 vs /v2 vs unversioned Assertion ARK
        b_v1 = generate_citation_bundle(session, ark_id=f"{asrt.ark_id}/v1")
        b_v2 = generate_citation_bundle(session, ark_id=f"{asrt.ark_id}/v2")
        b_latest = generate_citation_bundle(session, ark_id=asrt.ark_id)

        assert b_v1["version"] == "1"
        assert b_v1["content_sha256"] == v1_sha
        assert "Initial archival estimate" in b_v1["title"]
        # Revoked reviewer ORCID must be excluded while active creator ORCID is included
        assert b_v1["orcid_author_uris"] == ["https://orcid.org/0000-0002-1825-0097"]

        assert b_v2["version"] == "2"
        assert b_v2["content_sha256"] == v2_sha
        assert "24 Stat. 418" in b_v2["title"]
        assert b_v2["orcid_author_uris"] == [
            "https://orcid.org/0000-0002-1825-0097",
            "https://orcid.org/0000-0001-5109-3700",
        ]

        assert b_latest["version"] == "2"
        assert b_latest["content_sha256"] == v2_sha
        assert b_latest["orcid_author_uris"] == [
            "https://orcid.org/0000-0002-1825-0097",
            "https://orcid.org/0000-0001-5109-3700",
        ]

        # FAIR Signposting Level 1 & Level 2 verification for CreativeWork (rev_v2) vs Dataset (xwalk)
        link_hdr_v2, linkset_v2 = build_fair_signposting_links(b_v2)
        assert f'<{b_v2["persistent_url"]}>; rel="cite-as"' in link_hdr_v2
        assert '<https://schema.org/CreativeWork>; rel="type"' in link_hdr_v2
        assert '<http://www.w3.org/ns/prov#Entity>; rel="type"' in link_hdr_v2
        assert (
            f'<{b_v2["persistent_url"]}?format=csl>; rel="describedby"; '
            'type="application/vnd.citationstyles.csl+json"'
        ) in link_hdr_v2
        assert (
            f'<{b_v2["persistent_url"]}?format=bibtex>; rel="describedby"; '
            'type="application/x-bibtex"'
        ) in link_hdr_v2
        assert (
            f'<{b_v2["persistent_url"]}?format=ris>; rel="describedby"; '
            'type="application/x-research-info-systems"'
        ) in link_hdr_v2
        assert (
            f'<{b_v2["persistent_url"]}?format=jsonld>; rel="describedby"; '
            'type="application/ld+json"'
        ) in link_hdr_v2
        assert (
            f'<{b_v2["persistent_url"]}?format=linkset>; rel="linkset"; '
            'type="application/linkset+json"'
        ) in link_hdr_v2
        assert '<https://orcid.org/0000-0002-1825-0097>; rel="author"' in link_hdr_v2
        assert '<https://orcid.org/0000-0001-5109-3700>; rel="author"' in link_hdr_v2
        assert '<https://www.apache.org/licenses/LICENSE-2.0>; rel="license"' in link_hdr_v2

        ctx_v2 = linkset_v2["linkset"][0]
        assert ctx_v2["anchor"] == b_v2["persistent_url"]
        assert ctx_v2["cite-as"] == [{"href": b_v2["persistent_url"]}]
        assert [a["href"] for a in ctx_v2["author"]] == [
            "https://orcid.org/0000-0002-1825-0097",
            "https://orcid.org/0000-0001-5109-3700",
        ]
        assert len(ctx_v2["describedby"]) == 4

        b_xwalk = generate_citation_bundle(session, ark_id=xwalk.ark_id)
        link_hdr_xw, linkset_xw = build_fair_signposting_links(b_xwalk)
        assert '<https://schema.org/Dataset>; rel="type"' in link_hdr_xw
        assert '<https://creativecommons.org/licenses/by/4.0/>; rel="license"' in link_hdr_xw
        assert linkset_xw["linkset"][0]["type"][0]["href"] == "https://schema.org/Dataset"

        # Unknown ARK raises KeyError
        with pytest.raises(KeyError):
            resolve_ark_representation(session, ark_id="ark:/99999/sond/asrt/nonexistent-999")


def test_zotero_html_folio_content_negotiation_and_xss_escaping() -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)

    with session_factory() as session:
        session.add(
            StewardIdentity(
                actor_id="dr_ada_steward",
                display_label="Dr. Ada Steward",
                attestation_mode="ORCID_VERIFIED",
                orcid_id="0000-0002-9079-593X",
                ed25519_public_key_hex="44" * 32,
                key_fingerprint_sha256="d4" * 32,
            )
        )
        ent = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "folio-subject"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="1921 Greenwood Commercial District Reconstruction",
        )
        session.add(ent)
        session.flush()

        asrt_id = new_uuid7()
        bounds = parse_edtf("1921-06")
        vec = EpistemicStateVector(evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS)
        asrt = Assertion(
            id=asrt_id,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id),
            subject_entity_id=ent.id,
            predicate="documented_municipal_ordinance",
            publication_state=PublicationState.PUBLISHED.value,
            record_salt_hex=generate_record_salt(),
        )
        session.add(asrt)
        session.flush()

        # Include angle brackets & quotes in summary to verify strict HTML & JSON-LD escaping
        tricky_summary = (
            'Fire ordinance challenge <script>alert("xss")</script> & judicial injunction (1921).'
        )
        rev = AssertionRevision(
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id, version=1),
            assertion_id=asrt.id,
            version_number=1,
            summary_statement=tricky_summary,
            valid_edtf="1921-06",
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="dr_ada_steward",
            reviewed_by="Prof. Booker",
            change_rationale="Court docket verification",
            canonical_sha256="7" * 64,
            salted_commitment_hex="6" * 64,
        )
        session.add(rev)
        session.flush()
        asrt.current_revision_id = rev.id
        session.flush()

        # Negotiate all 7 active representations on the same ARK
        for fmt, expected_mt in (
            ("json", "application/json"),
            ("csl", "application/vnd.citationstyles.csl+json"),
            ("bibtex", "application/x-bibtex"),
            ("ris", "application/x-research-info-systems"),
            ("jsonld", "application/ld+json"),
            ("linkset", "application/linkset+json"),
            ("html", "text/html"),
        ):
            res: ResolvedArkPayload = resolve_ark_representation(
                session,
                ark_id=rev.ark_id,
                format_override=fmt,
            )
            assert res.status_code == 200
            assert res.media_type == expected_mt
            assert "Link" in res.headers
            assert (
                res.headers["Vary"]
                == "Accept, X-Steward-Communities, X-Steward-Roles, X-Acknowledge-Trauma-Gate"
            )

        html_res = resolve_ark_representation(
            session,
            ark_id=rev.ark_id,
            accept_header="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        )
        assert html_res.status_code == 200
        assert html_res.media_type == "text/html"
        assert isinstance(html_res.body, str)

        # Raw unescaped <script>alert("xss")</script> must NEVER appear in rendered HTML
        assert '<script>alert("xss")</script>' not in html_res.body
        assert "</script> & judicial" not in html_res.body

        inspector = _FolioHtmlInspector()
        inspector.feed(html_res.body)

        # Zero external CDN dependencies
        assert inspector.external_script_srcs == []
        assert inspector.external_stylesheets == []

        # Highwire Press / Zotero meta tags
        metas_by_name: dict[str, list[str]] = {}
        for m in inspector.metas:
            if "name" in m:
                metas_by_name.setdefault(m["name"], []).append(m.get("content", ""))

        bundle = generate_citation_bundle(session, ark_id=rev.ark_id)
        assert metas_by_name["citation_title"] == [bundle["title"]]
        assert metas_by_name["citation_author"] == ["dr_ada_steward", "Prof. Booker"]
        assert metas_by_name["citation_publication_date"] == [bundle["issued_iso"]]
        assert metas_by_name["citation_online_date"] == [bundle["issued_iso"]]
        assert len(metas_by_name["citation_technical_report_institution"]) == 1
        assert len(metas_by_name["citation_publisher"]) == 1
        assert metas_by_name["citation_public_url"] == [bundle["persistent_url"]]

        # Dublin Core meta tags
        assert metas_by_name["DC.identifier"] == [rev.ark_id]
        assert metas_by_name["DC.title"] == [bundle["title"]]
        assert metas_by_name["DC.creator"] == ["dr_ada_steward", "Prof. Booker"]
        assert metas_by_name["DC.date"] == [bundle["issued_iso"]]
        assert metas_by_name["DC.rights"] == ["https://www.apache.org/licenses/LICENSE-2.0"]

        # HTML <link> FAIR Signposting tags
        cite_as_links = [lnk for lnk in inspector.links if lnk.get("rel") == "cite-as"]
        assert len(cite_as_links) == 1
        assert cite_as_links[0]["href"] == bundle["persistent_url"]

        describedby_links = [lnk for lnk in inspector.links if lnk.get("rel") == "describedby"]
        assert {lnk["type"] for lnk in describedby_links} == {
            "application/vnd.citationstyles.csl+json",
            "application/x-bibtex",
            "application/x-research-info-systems",
            "application/ld+json",
        }
        author_links = [lnk for lnk in inspector.links if lnk.get("rel") == "author"]
        assert [lnk["href"] for lnk in author_links] == ["https://orcid.org/0000-0002-9079-593X"]

        # Embedded LOUD JSON-LD script parses cleanly
        ld_scripts = [
            content
            for attrs, content in inspector.scripts
            if attrs.get("type") == "application/ld+json"
        ]
        assert len(ld_scripts) == 1
        parsed_ld = json.loads(ld_scripts[0])
        assert parsed_ld == bundle["loud_jsonld"]

        # Embedded Z39.88 COinS span parses cleanly
        assert inspector.coins_titles == [bundle["coins_context_object"]]

        # Cryptographic verification receipt fields present in HTML
        assert rev.ark_id in html_res.body
        assert rev.canonical_sha256 in html_res.body
        assert "@misc{" in html_res.body


def test_tombstone_410_gone_stewardship_403_trauma_gate_403_and_synthetic_guard(
    tmp_path: Path,
) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    with session_factory() as session:
        # 1. Cultural Stewardship Policy + TK_SS gated source & span
        session.add(
            CommunityStewardshipPolicy(
                community_slug="indigenous-oral-archive",
                community_name="Indigenous Oral History Stewardship Council",
                access_level="COMMUNITY_STEWARD_GATED",
                required_attribution_notice="Cite oral elders in accordance with CARE protocols.",
            )
        )
        tk_bytes = b"Restricted ceremonial lineage account."
        tk_sha, tk_rel = cas.put_bytes(tk_bytes)
        tk_src = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "tk-restricted-oral-1"),
            uri="https://archive.example.org/oral/tk-1",
            title="Ceremonial Oral Lineage Recording",
            source_type="ORAL_HISTORY",
            tk_bc_labels_json=["TK_SS"],
            stewardship_communities_json=["indigenous-oral-archive"],
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
            content_sha256=tk_sha,
            cas_relpath=tk_rel,
            raw_text=tk_bytes.decode("utf-8"),
        )
        session.add(tk_src)
        session.flush()

        # Unauthorized caller -> 403 CULTURAL_STEWARDSHIP_RESTRICTED
        denied_tk = resolve_ark_representation(
            session,
            ark_id=tk_src.ark_id,
            accept_header="text/html",
            caller_communities=frozenset(),
            acknowledged_trauma_gate=True,
        )
        assert denied_tk.status_code == 403
        assert denied_tk.media_type == "application/json"
        assert isinstance(denied_tk.body, dict)
        assert denied_tk.body["error"]["code"] == "CULTURAL_STEWARDSHIP_RESTRICTED"
        assert denied_tk.body["error"]["ark_id"] == tk_src.ark_id

        # Authorized community steward WITHOUT trauma gate acknowledgment -> 403 TRAUMA_CONTENT_GATE_REQUIRED
        denied_trauma_on_tk = resolve_ark_representation(
            session,
            ark_id=tk_src.ark_id,
            caller_communities=frozenset({"indigenous-oral-archive"}),
            acknowledged_trauma_gate=False,
        )
        assert denied_trauma_on_tk.status_code == 403
        assert isinstance(denied_trauma_on_tk.body, dict)
        assert denied_trauma_on_tk.body["error"]["code"] == "TRAUMA_CONTENT_GATE_REQUIRED"

        # Authorized community steward WITH trauma gate acknowledgment -> 200 OK + attribution notice in HTML
        allowed_tk = resolve_ark_representation(
            session,
            ark_id=tk_src.ark_id,
            format_override="html",
            caller_communities=frozenset({"indigenous-oral-archive"}),
            acknowledged_trauma_gate=True,
        )
        assert allowed_tk.status_code == 200
        assert isinstance(allowed_tk.body, str)
        assert "CARE protocols" in allowed_tk.body

        # 2. R2 Graphic Witness Span trauma-gate block (zero graphic quote leakage!)
        graphic_canary = "GRAPHIC_WITNESS_QUOTE_DO_NOT_LEAK_WITHOUT_OPT_IN"
        r2_src = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "r2-inquest-testimony"),
            uri="https://www.loc.gov/item/r2-inquest-1885",
            title="Coroner Inquest Witness Deposition",
            source_type="COURT_RECORD",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
            content_sha256="5" * 64,
            raw_text=graphic_canary,
        )
        session.add(r2_src)
        session.flush()

        r2_span = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "r2-inquest-span-1"),
            source_id=r2_src.id,
            exact_quote=graphic_canary,
            contains_harmful_historical_language=True,
            span_sha256="4" * 64,
        )
        session.add(r2_span)
        session.flush()

        unack_span = resolve_ark_representation(
            session,
            ark_id=r2_span.ark_id,
            accept_header="text/html",
            acknowledged_trauma_gate=False,
        )
        assert unack_span.status_code == 403
        assert unack_span.media_type == "application/json"
        assert isinstance(unack_span.body, dict)
        assert unack_span.body["error"]["code"] == "TRAUMA_CONTENT_GATE_REQUIRED"
        assert graphic_canary not in json.dumps(unack_span.body)

        ack_span = resolve_ark_representation(
            session,
            ark_id=r2_span.ark_id,
            acknowledged_trauma_gate=True,
        )
        assert ack_span.status_code == 200

        # 3. Post-Tombstone 410 Gone resolution (Assertion & SourceArtifact + child EvidenceSpan)
        ent = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "tombstone-subj"),
            entity_type="PERSON",
            canonical_label="Withdrawn Oral History Narrator",
        )
        session.add(ent)
        session.flush()

        t_asrt_id = new_uuid7()
        bounds = parse_edtf("1943-05-10")
        vec = EpistemicStateVector(
            evidentiary_status=EvidentiaryStatus.RETROSPECTIVE_TESTIMONY_OR_MEMOIR
        )
        t_asrt = Assertion(
            id=t_asrt_id,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, t_asrt_id),
            subject_entity_id=ent.id,
            predicate="recounted_camp_transfer",
            publication_state=PublicationState.PUBLISHED.value,
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
            record_salt_hex=generate_record_salt(),
        )
        session.add(t_asrt)
        session.flush()

        private_secret = "SENSITIVE_PRIVATE_TESTIMONY_TO_BE_SHREDDED"
        t_rev = AssertionRevision(
            ark_id=mint_ark(ArkObjectKind.ASSERTION, t_asrt_id, version=1),
            assertion_id=t_asrt.id,
            version_number=1,
            summary_statement=private_secret,
            valid_edtf="1943-05-10",
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="oral_curator",
            change_rationale="Initial oral history deposit",
            canonical_sha256="3" * 64,
            salted_commitment_hex="2" * 64,
        )
        session.add(t_rev)
        session.flush()
        t_asrt.current_revision_id = t_rev.id
        session.flush()

        execute_assertion_tombstone(
            session,
            assertion_id=t_asrt.id,
            reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
            public_tombstone_note="Narrator family exercised withdrawal right under oral history deed.",
        )

        # JSON, JSON-LD, and HTML tombstone resolutions all return 410 Gone
        tomb_json = resolve_ark_representation(
            session,
            ark_id=t_asrt.ark_id,
            acknowledged_trauma_gate=False,
        )
        assert tomb_json.status_code == 410
        assert tomb_json.media_type == "application/json"
        assert isinstance(tomb_json.body, dict)
        assert tomb_json.body["type"] == "Tombstone"
        assert tomb_json.body["status"] == "TOMBSTONED_REDACTED"
        assert private_secret not in json.dumps(tomb_json.body)

        tomb_ld = resolve_ark_representation(
            session,
            ark_id=t_rev.ark_id,
            format_override="jsonld",
            acknowledged_trauma_gate=False,
        )
        assert tomb_ld.status_code == 410
        assert tomb_ld.media_type == "application/ld+json"

        tomb_html = resolve_ark_representation(
            session,
            ark_id=t_asrt.ark_id,
            format_override="html",
            acknowledged_trauma_gate=False,
        )
        assert tomb_html.status_code == 410
        assert tomb_html.media_type == "text/html"
        assert isinstance(tomb_html.body, str)
        assert private_secret not in tomb_html.body

        tomb_inspector = _FolioHtmlInspector()
        tomb_inspector.feed(tomb_html.body)
        robots_metas = [
            m.get("content") for m in tomb_inspector.metas if m.get("name") == "robots"
        ]
        assert robots_metas == ["noindex"]
        tomb_ld_scripts = [
            content
            for attrs, content in tomb_inspector.scripts
            if attrs.get("type") == "application/ld+json"
        ]
        assert len(tomb_ld_scripts) == 1
        parsed_tomb_ld: dict[str, Any] = json.loads(tomb_ld_scripts[0])
        assert parsed_tomb_ld["@context"] == "https://www.w3.org/ns/activitystreams"
        assert parsed_tomb_ld["type"] == "Tombstone"

        # Tombstoning a SourceArtifact also transitions its child EvidenceSpan to 410 Gone
        execute_source_tombstone(
            session,
            cas,
            source_id=r2_src.id,
            reason_code=TombstoneReasonCode.LEGAL_COMPLIANCE_REMOVAL,
            public_tombstone_note="Sealed deposition order.",
        )
        span_after_src_tomb = resolve_ark_representation(
            session,
            ark_id=r2_span.ark_id,
            acknowledged_trauma_gate=False,
        )
        assert span_after_src_tomb.status_code == 410
        assert graphic_canary not in json.dumps(span_after_src_tomb.body)

        # 4. Synthetic record isolation guard in production mode (allow_synthetic=False)
        syn_src = SourceArtifact(
            id=synthetic_uuid("syn-ark-source-1"),
            ark_id=mint_ark(ArkObjectKind.SOURCE, "syn-ark-source-1"),
            uri="SYNTHETIC://fixtures/syn-ark-source-1",
            title="Synthetic Calibration Fixture",
            source_type="NEWSPAPER",
            content_sha256="1" * 64,
            is_synthetic=True,
        )
        session.add(syn_src)
        session.flush()

        dev_syn = resolve_ark_representation(
            session,
            ark_id=syn_src.ark_id,
            allow_synthetic=True,
        )
        assert dev_syn.status_code == 200

        with pytest.raises(SyntheticLeakageError):
            resolve_ark_representation(
                session,
                ark_id=syn_src.ark_id,
                allow_synthetic=False,
            )
