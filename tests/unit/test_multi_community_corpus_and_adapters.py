"""Unit and integration tests for Tier-1/Tier-2 Archival & Statistical Adapters and
Multi-Community Verifiable Public Domain Seed Editions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.dynamics import (
    AnalyticalSpec,
    execute_analytical_run,
    register_forecast_request,
)
from sonderance.dynamics.specs import (
    MissingnessRegime,
    PeltBreaksConfig,
    SourceModality,
    TargetInferentialLevel,
)
from sonderance.ingestion.adapters import (
    DUAL_MODALITY_FBI_NCVS_1995_2024_ROWS,
    HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS,
    KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS,
    NARA_RECORD_GROUP_CATALOG,
    TIER_3_OUTBOUND_BIBLIOGRAPHIC_REFERENCES,
    ArchivalUpstreamError,
    CensusDenominatorAdapter,
    CensusDenominatorValidationError,
    CourtListenerLandmarkAdapter,
    CourtListenerPrivacyFilterError,
    FbiCdeHateCrimeAdapter,
    FbiCdeValidationError,
    FederalStatutoryAdapter,
    IngestedSourceBundle,
    LibraryOfCongressAdapter,
    NaraArchivalAdapter,
    SourceAdapter,
    build_dual_modality_fbi_ncvs_comparison_dataset,
    classify_census_racial_taxonomy_regime,
    estimate_loc_ocr_legibility,
    extract_loc_iiif_page_coordinates,
    extract_nara_record_group,
    is_permitted_appellate_precedential_record,
    is_public_domain_nara_record,
    link_chronicling_america_wire_reprints,
    load_foundational_public_domain_corpus,
    normalize_nara_edtf,
    parse_census_api_matrix,
    parse_census_csv_text,
    parse_fbi_hate_crime_csv,
    persist_source_artifact,
    validate_and_normalize_fbi_cde_row,
)
from sonderance.ingestion.adapters.bjs_ncvs import (
    build_dual_modality_fbi_ncvs_comparison_dataset as bjs_reexported_dual_builder,
)
from sonderance.ingestion.security import (
    TIER_3_RESTRICTED_DOMAINS,
    RestrictedSourcePolicyError,
    assert_domain_permitted,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import compute_merkle_root_and_proofs
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import (
    AnalyticalEpistemicRung,
    EpistemicRelationType,
    LegalOutcome,
    LegalProceedingType,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_sha256,
    is_synthetic_uri,
    is_synthetic_uuid,
    mint_ark,
    synthetic_uuid,
)
from sonderance.kernel.lineage import count_independent_provenance_chains
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionRevision,
    ConnectionHypothesisRecord,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.kernel.stewardship import (
    evaluate_two_lattice_stewardship,
    get_joined_community_narratives,
)
from sonderance.understanding.archival_export import (
    export_archival_edition,
    verify_archival_edition,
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
# 1. LIBRARY OF CONGRESS: IIIF 3.0 COORDINATES, OCR LEGIBILITY & WIRE DEDUP
# ===========================================================================


def test_extract_loc_iiif_page_coordinates_chronicling_alto_and_newspaper_navigator() -> None:
    # 1. Chronicling America LCCN/date/ed/seq URL + scaled ALTO HPOS/VPOS/WIDTH/HEIGHT
    ca_alto_page: dict[str, Any] = {
        "url": "https://chroniclingamerica.loc.gov/lccn/sn83030214/1885-09-05/ed-1/seq-2/",
        "page_width": 2400,
        "page_height": 3600,
        "alto_page_width": 4800,
        "alto_page_height": 7200,
        "HPOS": 400,
        "VPOS": 1000,
        "WIDTH": 1600,
        "HEIGHT": 600,
    }
    coords_alto = extract_loc_iiif_page_coordinates(ca_alto_page)
    assert coords_alto.lccn == "sn83030214"
    assert coords_alto.issue_date == "1885-09-05"
    assert coords_alto.edition == 1
    assert coords_alto.page_sequence == 2
    assert coords_alto.iiif_canvas_uri == (
        "https://tile.loc.gov/image-services/iiif/"
        "service:ndnp:sn83030214:batch_sn83030214_18850905:ed-1:seq-2"
    )
    assert coords_alto.iiif_xywh == "xywh=200,500,800,300"

    # 2. Embedded ALTO XML snippet + IIIF Image API URL stripping trailing region/format
    xml_item: dict[str, Any] = {
        "image_url": [
            "http://tile.loc.gov/image-services/iiif/service:ndnp:wyu:batch_1885:seq-1/full/pct:50/0/default.jpg"
        ],
        "alto_xml": (
            '<alto><Layout><Page WIDTH="2400" HEIGHT="3600">'
            '<TextBlock ID="TB1" HPOS="145" VPOS="410" WIDTH="980" HEIGHT="240">'
            '<TextLine HPOS="145" VPOS="410" WIDTH="980" HEIGHT="40"/>'
            "</TextBlock></Page></Layout></alto>"
        ),
    }
    coords_xml = extract_loc_iiif_page_coordinates(xml_item)
    assert coords_xml.iiif_canvas_uri == (
        "https://tile.loc.gov/image-services/iiif/service:ndnp:wyu:batch_1885:seq-1"
    )
    assert coords_xml.iiif_xywh == "xywh=145,410,980,240"

    # 3. Newspaper Navigator normalized [x_min, y_min, x_max, y_max] in [0, 1]
    nn_item: dict[str, Any] = {
        "filepath": "sn84026749/1919-10-03/ed-1/seq-1/",
        "iiif_service_uri": "https://tile.loc.gov/image-services/iiif/service:ndnp:ar_1919:seq-1/info.json",
        "box": [0.10, 0.20, 0.60, 0.45],
    }
    coords_nn = extract_loc_iiif_page_coordinates(nn_item, page_width=2000, page_height=3000)
    assert coords_nn.iiif_canvas_uri == (
        "https://tile.loc.gov/image-services/iiif/service:ndnp:ar_1919:seq-1"
    )
    assert coords_nn.iiif_xywh == "xywh=200,600,1000,750"


def test_estimate_loc_ocr_legibility_alto_wc_and_degradation_heuristics() -> None:
    high_wc_xml = (
        '<alto><String CONTENT="Chinese" WC="0.96"/>'
        '<String CONTENT="miners" WC="0.94"/>'
        '<String CONTENT="memorial" WC="0.95"/></alto>'
    )
    low_wc_xml = (
        '<alto><String CONTENT="c0mm1tt33" WC="0.24"/>'
        '<String CONTENT="xqzptlk" WC="0.18"/>'
        '<String CONTENT="???" WC="0.31"/></alto>'
    )
    high_score = estimate_loc_ocr_legibility(high_wc_xml)
    low_score = estimate_loc_ocr_legibility(low_wc_xml)
    assert high_score is not None and 0.90 <= high_score <= 1.0
    assert low_score is not None and 0.0 <= low_score <= 0.35
    assert high_score > low_score

    # [0, 100] word-confidence percentage array scaling
    pct_score = estimate_loc_ocr_legibility({"word_confidences": [92.0, 88.0, 95.0]})
    assert pct_score is not None and 0.88 <= pct_score <= 0.95

    # Pure OCR text degradation heuristic: clean prose vs severely garbled scan
    clean_text = (
        "Special dispatch from Rock Springs reporting that fifteen bodies were recovered "
        "by the county coroner following the attack on Chinatown."
    )
    garbled_text = (
        "Sp3c1al d1sp@tch \ufffd\ufffd [illegible] c0r0n3r ~^|@# xqzptlk ??? b0d13s r3c0v3r3d"
    )
    clean_est = estimate_loc_ocr_legibility(clean_text)
    garbled_est = estimate_loc_ocr_legibility(garbled_text)
    assert clean_est is not None and clean_est >= 0.90
    assert garbled_est is not None and garbled_est < 0.55
    assert estimate_loc_ocr_legibility("   ") is None


def test_link_chronicling_america_wire_reprints_and_loc_adapter_integration(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    shared_wire_body = (
        "Fifteen bodies of Chinese coal miners have thus far been recovered from the burned "
        "ruins of Chinatown by the Sweetwater County coroner following yesterday's attack at "
        "Mine Number Six, while hundreds fled eastward toward Evanston along the railway."
    )

    # Deliberately place the later Sept. 8 reprint BEFORE the earlier Sept. 3 root dispatch!
    b_reprint_late = IngestedSourceBundle(
        uri="SYNTHETIC://sonderance-fixture/wire-dedup/sacramento-reprint-1885-09-08",
        title="[SYNTHETIC FIXTURE] Sacramento Daily Record-Union Reprint (By Telegraph)",
        source_type="SYNTHETIC_FIXTURE",
        raw_bytes=shared_wire_body.encode("utf-8"),
        raw_text=f"[By Telegraph to the Record-Union.] ROCK SPRINGS, Sept. 3. — {shared_wire_body}",
        reported_edtf="1885-09-08",
        is_synthetic=True,
        record_id=synthetic_uuid("wire-dedup:reprint-1885-09-08"),
    )
    b_root_early = IngestedSourceBundle(
        uri="SYNTHETIC://sonderance-fixture/wire-dedup/cheyenne-ap-root-1885-09-03",
        title="[SYNTHETIC FIXTURE] Associated Press Wire Dispatch (Cheyenne Leader)",
        source_type="SYNTHETIC_FIXTURE",
        raw_bytes=shared_wire_body.encode("utf-8"),
        raw_text=f"(Associated Press) ROCK SPRINGS, Wyo., Sept. 3, 1885. — {shared_wire_body}",
        reported_edtf="1885-09-03",
        is_synthetic=True,
        record_id=synthetic_uuid("wire-dedup:root-1885-09-03"),
    )
    b_independent = IngestedSourceBundle(
        uri="SYNTHETIC://sonderance-fixture/wire-dedup/consular-inspection-1885-11-18",
        title="[SYNTHETIC FIXTURE] Independent Consular Inspection Memorial",
        source_type="SYNTHETIC_FIXTURE",
        raw_bytes=b"Independent diplomatic investigation interviewing survivors in Evanston.",
        raw_text=(
            "Consul Huang Zunxian and Interpreter Tseng Hoy interviewed surviving miners directly "
            "at Evanston and enumerated twenty-eight named victims and destroyed dwellings."
        ),
        reported_edtf="1885-11-18",
        is_synthetic=True,
        record_id=synthetic_uuid("wire-dedup:independent-1885-11-18"),
    )

    linked_bundles = link_chronicling_america_wire_reprints(
        [b_reprint_late, b_root_early, b_independent]
    )
    by_uri = {b.uri: b for b in linked_bundles}
    root_bundle = by_uri[b_root_early.uri]
    rep_bundle = by_uri[b_reprint_late.uri]
    ind_bundle = by_uri[b_independent.uri]

    assert root_bundle.provenance_chain_root_id is None
    assert rep_bundle.provenance_chain_root_id == b_root_early.record_id
    assert rep_bundle.metadata["wire_reprint_deduplicated"] is True
    assert rep_bundle.metadata["wire_root_uri"] == b_root_early.uri
    assert ind_bundle.provenance_chain_root_id is None
    # Root bundle must precede derivative reprint so sequential persistence satisfies FK!
    assert linked_bundles.index(root_bundle) < linked_bundles.index(rep_bundle)

    with session_factory() as session:
        persisted = [
            persist_source_artifact(session, cas, b, allow_synthetic=True) for b in linked_bundles
        ]
        spans: list[EvidenceSpan] = []
        for art in persisted:
            sid = synthetic_uuid(f"span:{art.uri}")
            quote = (art.raw_text or "")[:40]
            sp = EvidenceSpan(
                id=sid,
                ark_id=mint_ark(ArkObjectKind.SPAN, sid),
                source_id=art.id,
                exact_quote=quote,
                char_start=0,
                char_end=len(quote),
                span_sha256=canonical_sha256({"s": art.id, "q": quote}),
            )
            session.add(sp)
            spans.append(sp)
        session.flush()

        wire_span_ids = [
            sp.id for sp, art in zip(spans, persisted, strict=True) if "1885-09" in art.uri
        ]
        # Two regional reprints of the same AP wire count as 1 independent provenance chain!
        assert count_independent_provenance_chains(session, wire_span_ids) == 1
        # Adding the independent consular memorial raises independent chains to 2!
        assert count_independent_provenance_chains(session, [sp.id for sp in spans]) == 2

        # Verify the Sequence[SourceArtifact] overload also links unlinked persisted artifacts
        for art in persisted:
            art.provenance_chain_root_id = None
        session.flush()
        relinked_arts = link_chronicling_america_wire_reprints(persisted, session=session)
        art_map = {a.uri: a for a in relinked_arts}
        assert art_map[b_reprint_late.uri].provenance_chain_root_id == art_map[b_root_early.uri].id
        assert art_map[b_independent.uri].provenance_chain_root_id is None

    # Verify LibraryOfCongressAdapter populates IIIF coordinates, OCR legibility, and wire dedup
    def loc_mock_handler(request: httpx.Request) -> httpx.Response:
        payload = {
            "results": [
                {
                    "id": "https://www.loc.gov/item/ca-sn83030214-1885-09-07/",
                    "url": "https://chroniclingamerica.loc.gov/lccn/sn83030214/1885-09-07/ed-1/seq-1/",
                    "title": "New-York Tribune Wire Reprint",
                    "date": "1885-09-07",
                    "access_restricted": False,
                    "partof": ["chronicling america"],
                    "box": [0.1, 0.2, 0.5, 0.4],
                    "word_confidences": [0.91, 0.94, 0.89],
                    "fulltext": f"By Telegraph. ROCK SPRINGS, Sept. 3 — {shared_wire_body}",
                },
                {
                    "id": "https://www.loc.gov/item/ca-sn84020114-1885-09-03/",
                    "url": "https://chroniclingamerica.loc.gov/lccn/sn84020114/1885-09-03/ed-1/seq-1/",
                    "title": "Associated Press Wire Dispatch — Omaha Daily Bee",
                    "date": "1885-09-03",
                    "access_restricted": False,
                    "partof": ["chronicling america"],
                    "HPOS": 120,
                    "VPOS": 340,
                    "WIDTH": 900,
                    "HEIGHT": 260,
                    "word_confidences": [0.95, 0.93, 0.96],
                    "fulltext": f"(Associated Press) ROCK SPRINGS, Sept. 3 — {shared_wire_body}",
                },
            ]
        }
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=json.dumps(payload).encode("utf-8"),
        )

    client = httpx.Client(transport=httpx.MockTransport(loc_mock_handler))
    loc_adapter = LibraryOfCongressAdapter(client=client)
    assert isinstance(loc_adapter, SourceAdapter)
    bundles = loc_adapter.search(
        "Rock Springs",
        newspapers_only=True,
        deduplicate_wire_reprints=True,
    )
    assert len(bundles) == 2
    assert bundles[0].reported_edtf == "1885-09-03"
    assert bundles[0].provenance_chain_root_id is None
    assert bundles[0].metadata["iiif_xywh"] == "xywh=120,340,900,260"
    assert bundles[0].ocr_legibility_score is not None and bundles[0].ocr_legibility_score > 0.90
    assert bundles[1].reported_edtf == "1885-09-07"
    assert bundles[1].provenance_chain_root_id == bundles[0].record_id
    assert bundles[1].metadata["iiif_canvas_uri"].startswith(
        "https://tile.loc.gov/image-services/iiif/service:ndnp:sn83030214"
    )
    client.close()


# ===========================================================================
# 2. NARA, FEDERAL STATUTORY & COURTLISTENER APPELLATE PRIVACY FILTER
# ===========================================================================


def test_nara_archival_adapter_record_groups_edtf_public_domain_and_endpoints(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    for expected_rg in ("11", "60", "75", "85", "210"):
        assert expected_rg in NARA_RECORD_GROUP_CATALOG

    wra_s3_rec: dict[str, Any] = {
        "record": {
            "naId": 5399021,
            "title": "War Relocation Authority Final Accountability Roster — Topaz (Central Utah)",
            "recordGroupNumber": "210",
            "inclusiveDates": {
                "inclusiveStartDate": {"year": 1942, "month": 9, "day": 11},
                "inclusiveEndDate": {"year": 1945, "month": 10, "day": 31},
            },
            "useRestriction": {"status": "Unrestricted"},
            "accessRestriction": {"status": "Unrestricted"},
            "scopeAndContentNote": "WRA RG 210 administrative camp register.",
        }
    }
    donor_restricted_rec: dict[str, Any] = {
        "record": {
            "naId": 9999123,
            "title": "Donated Contemporary Personal Correspondence",
            "collectionIdentifier": "DONOR-COLL-42",
            "useRestriction": {"status": "Donor Restricted — Permission Required"},
        }
    }
    ancestors_bia_rec: dict[str, Any] = {
        "record": {
            "naId": 300321,
            "title": "Dawes Commission Freedmen Enrollment Card Index",
            "ancestors": [
                {
                    "levelOfDescription": "Record Group",
                    "recordGroupNumber": 75,
                    "title": "Records of the Bureau of Indian Affairs",
                    "creators": ["Bureau of Indian Affairs"],
                }
            ],
            "coverageDates": [{"logicalDate": "1898"}, {"logicalDate": "1914"}],
            "useRestriction": {"status": "No known copyright — 17 U.S.C. 105"},
        }
    }

    assert normalize_nara_edtf(wra_s3_rec) == "1942-09-11/1945-10-31"
    assert normalize_nara_edtf(ancestors_bia_rec) == "1898/1914"
    rg_210 = extract_nara_record_group(wra_s3_rec)
    assert rg_210 is not None and rg_210.record_group_code == "RG 210"
    rg_75 = extract_nara_record_group(ancestors_bia_rec)
    assert rg_75 is not None and rg_75.record_group_code == "RG 75"

    assert is_public_domain_nara_record(wra_s3_rec) is True
    assert is_public_domain_nara_record(ancestors_bia_rec) is True
    assert is_public_domain_nara_record(donor_restricted_rec) is False

    def nara_mock_handler(request: httpx.Request) -> httpx.Response:
        if "s3.amazonaws.com" in str(request.url):
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=json.dumps([wra_s3_rec, donor_restricted_rec, ancestors_bia_rec]).encode(
                    "utf-8"
                ),
            )
        if request.url.params.get("q") == "spa-html-fallback":
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                content=b"<html><body>NARA SPA Shell</body></html>",
            )
        assert request.headers.get("x-api-key") == "test-nara-key"
        assert request.url.params.get("recordGroupNumber") == "85"
        payload = {
            "body": {
                "hits": {
                    "hits": [
                        {
                            "_source": {
                                "record": {
                                    "naId": 298114,
                                    "title": "Chinese Exclusion Case File Index (San Francisco)",
                                    "recordGroupNumber": "85",
                                    "inclusiveDates": {
                                        "inclusiveStartDate": "1882-08-01",
                                        "inclusiveEndDate": "1943-12-17",
                                    },
                                    "useRestriction": {"status": "Unrestricted"},
                                }
                            }
                        }
                    ]
                }
            }
        }
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=json.dumps(payload).encode("utf-8"),
        )

    client = httpx.Client(transport=httpx.MockTransport(nara_mock_handler))
    # Keyless adapter succeeds on S3 bulk manifests while refusing unkeyed Catalog v2 REST calls
    keyless_nara = NaraArchivalAdapter(client=client)
    assert isinstance(keyless_nara, SourceAdapter)
    s3_bundles = keyless_nara.fetch_s3_bulk_manifest(
        "https://s3.amazonaws.com/NARAprodstorage/lz/microfilm-publications/rg210_sample.json"
    )
    assert len(s3_bundles) == 2
    assert {b.metadata["record_group"] for b in s3_bundles} == {"RG 210", "RG 75"}
    with pytest.raises(ArchivalUpstreamError, match="x-api-key"):
        keyless_nara.search_catalog("Chinese Exclusion")

    keyed_nara = NaraArchivalAdapter(api_key="test-nara-key", client=client)
    cat_bundles = keyed_nara.search_catalog("Chinese Exclusion", record_group="RG 85")
    assert len(cat_bundles) == 1
    assert cat_bundles[0].metadata["record_group"] == "RG 85"
    assert cat_bundles[0].reported_edtf == "1882-08-01/1943-12-17"

    with pytest.raises(ArchivalUpstreamError, match="SPA HTML fallback"):
        keyed_nara.search_catalog("spa-html-fallback")

    with session_factory() as session:
        artifacts = keyed_nara.ingest_records(session, cas, [wra_s3_rec, ancestors_bia_rec])
        assert len(artifacts) == 2
        with pytest.raises(RestrictedSourcePolicyError):
            keyed_nara.ingest_records(session, cas, [donor_restricted_rec])
    client.close()


def test_federal_statutory_and_courtlistener_appellate_privacy_filter(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    def fed_and_cl_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "federalregister.gov" in url_str:
            payload = {
                "results": [
                    {
                        "document_number": "1942-EO-9066",
                        "html_url": "https://www.federalregister.gov/documents/1942/02/25/1942-EO-9066/authorizing-the-secretary-of-war",
                        "title": "Executive Order 9066 — Authorizing the Secretary of War to Prescribe Military Areas",
                        "publication_date": "1942-02-25",
                        "abstract": "7 Fed. Reg. 1407 authorizing military exclusion zones.",
                        "citation": "7 FR 1407",
                        "type": "Presidential Document",
                    }
                ]
            }
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=json.dumps(payload).encode("utf-8"),
            )

        # CourtListener REST v4 endpoint
        assert request.url.params.get("type") == "o"
        assert request.url.params.get("stat_Published") == "on"
        if request.headers.get("Authorization") != "Token test-cl-token":
            return httpx.Response(401, content=b'{"detail":"Authentication credentials missing."}')
        cl_payload = {
            "results": [
                {
                    "cluster_id": 476311,
                    "caseName": "United States v. Ronald Ebens",
                    "citation": ["800 F.2d 1422"],
                    "court_id": "ca6",
                    "dateFiled": "1986-09-11",
                    "precedential_status": "Published",
                    "source": "C",
                    "absolute_url": "/opinion/476311/united-states-v-ronald-ebens/",
                    "snippet": "Sixth Circuit appellate opinion reviewing 18 U.S.C. § 245 prosecution.",
                },
                {
                    "id": 999888,
                    "caseName": "Unredacted Modern Trial Motion",
                    "source": "R",
                    "record_type": "recap_document",
                    "absolute_url": "/docket/12345/67/unredacted-filing/",
                },
            ]
        }
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=json.dumps(cl_payload).encode("utf-8"),
        )

    client = httpx.Client(transport=httpx.MockTransport(fed_and_cl_handler))

    # 1. FederalStatutoryAdapter: Statutes at Large + Treaties + Federal Register v1
    stat_adapter = FederalStatutoryAdapter(client=client)
    stat_bundle = stat_adapter.build_statutes_at_large_bundle(
        volume=22,
        page=58,
        title="Chinese Exclusion Act of 1882",
        enacted_edtf="1882-05-06",
        verbatim_text="Forty-Seventh Congress, Session I, Chapter 126 (22 Stat. 58).",
    )
    assert stat_bundle.source_type == "STATUTE"
    assert stat_bundle.uri == "https://www.govinfo.gov/content/pkg/STATUTE-22/pdf/STATUTE-22-Pg58.pdf"

    treaty_bundle = stat_adapter.build_statutes_at_large_bundle(
        volume=14,
        page=799,
        title="Treaty with the Cherokee Nation of July 19, 1866",
        enacted_edtf="1866-07-19",
        verbatim_text="Article IX guarantees Freedmen all the rights of native Cherokees.",
        is_treaty=True,
    )
    assert treaty_bundle.source_type == "TREATY"

    fr_bundles = stat_adapter.search_federal_register("Executive Order 9066")
    assert len(fr_bundles) == 1
    assert fr_bundles[0].source_type == "FEDERAL_REGISTER"
    assert fr_bundles[0].reported_edtf == "1942-02-25"

    # 2. CourtListenerLandmarkAdapter: strict Appellate vs. Trial-Docket Privacy Filter
    cl_anon = CourtListenerLandmarkAdapter(client=client)
    assert cl_anon.rate_limiter.max_requests == 4
    with pytest.raises(ArchivalUpstreamError, match="HTTP 401"):
        cl_anon.search_rest_v4("United States v. Ebens")

    cl_adapter = CourtListenerLandmarkAdapter(api_token="test-cl-token", client=client)
    assert isinstance(cl_adapter, SourceAdapter)

    # Every variant of raw RECAP / PACER trial-docket filing MUST be blocked!
    rejected_trial_payloads: list[dict[str, Any]] = [
        {"id": 1, "caseName": "Doe v. Roe", "is_recap_trial_filing": True},
        {"id": 2, "caseName": "Doe v. Roe", "record_type": "recap_document"},
        {"id": 3, "caseName": "Doe v. Roe", "docket_entries": [{"entry_number": 1}]},
        {"id": 4, "caseName": "Doe v. Roe", "source": "R", "precedential_status": "Published"},
        {
            "id": 5,
            "caseName": "Doe v. Roe",
            "absolute_url": "/recap/gov.uscourts.cand.12345/",
            "precedential_status": "Published",
        },
        {"id": 6, "caseName": "Doe v. Roe", "precedential_status": "Unpublished_Trial_Filing"},
    ]
    for bad_rec in rejected_trial_payloads:
        ok, _ = is_permitted_appellate_precedential_record(bad_rec)
        assert ok is False
        with pytest.raises(CourtListenerPrivacyFilterError):
            cl_adapter.opinion_to_bundle(bad_rec)

    # REST v4 search filters out any stray RECAP records and retains only published opinions
    rest_bundles = cl_adapter.search_rest_v4("United States v. Ebens")
    assert len(rest_bundles) == 1
    assert "800 F.2d 1422" in rest_bundles[0].title
    assert rest_bundles[0].source_type == "COURT_OPINION"
    assert rest_bundles[0].metadata["government_edicts_doctrine"] is True

    # Keyless S3 JSONL bulk parsing + DB ingestion rejection on mixed trial-docket rows
    valid_opinion = {
        "id": 108713,
        "case_name": "Yick Wo v. Hopkins",
        "citations": ["118 U.S. 356"],
        "court_id": "scotus",
        "date_filed": "1886-05-10",
        "precedential_status": "Published",
        "plain_text": "Equal protection of the laws is a pledge of the protection of equal laws.",
    }
    jsonl_blob = "\n".join(
        [json.dumps(valid_opinion), json.dumps(rejected_trial_payloads[1])]
    )
    assert len(cl_adapter.parse_bulk_opinions(jsonl_blob, reject_on_trial_docket=False)) == 1
    with pytest.raises(CourtListenerPrivacyFilterError):
        cl_adapter.parse_bulk_opinions(jsonl_blob, reject_on_trial_docket=True)

    with session_factory() as session:
        persisted_ops = cl_adapter.ingest_opinions(session, cas, [valid_opinion])
        assert len(persisted_ops) == 1
        assert persisted_ops[0].reported_edtf == "1886-05-10"

    client.close()


# ===========================================================================
# 3. CENSUS DENOMINATORS & HISTORICAL RACIAL-CATEGORY TAXONOMY BREAKS
# ===========================================================================


def test_census_denominator_adapter_taxonomy_breaks_cloud_redirect_and_nhgis_guard(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    break_codes = {b["code"] for b in HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS}
    assert {
        "1870_EXPANSION_OF_CHINESE_ENUMERATION",
        "1930_SEPARATE_MEXICAN_RACIAL_CATEGORY",
        "1940_REMOVAL_OF_MEXICAN_RACIAL_CATEGORY",
        "1960_MAIL_SELF_ENUMERATION_TRANSITION",
        "1977_OMB_STATISTICAL_POLICY_DIRECTIVE_15",
        "2000_OMB_1997_MARK_ONE_OR_MORE_MULTIRACE_BREAK",
        "2020_DIFFERENTIAL_PRIVACY_DAS_AND_TWO_QUESTION_CODING",
        "2022_CONNECTICUT_COUNTY_TO_PLANNING_REGION_FIPS",
    }.issubset(break_codes)

    assert classify_census_racial_taxonomy_regime(1885) == "1870_1920_ENUMERATOR_EXPANDED_ASIAN_SCHEDULE"
    assert classify_census_racial_taxonomy_regime(1930) == "1930_SEPARATE_MEXICAN_RACE_SCHEDULE"
    assert classify_census_racial_taxonomy_regime(1940) == "1940_1950_ENUMERATOR_MEXICAN_RECLASSIFIED_WHITE"
    assert classify_census_racial_taxonomy_regime(1990) == "1980_1990_OMB_DIRECTIVE_15_SINGLE_RACE"
    assert classify_census_racial_taxonomy_regime(2000) == "2000_2019_OMB_1997_MULTIRACE_MARK_ONE_OR_MORE"
    assert classify_census_racial_taxonomy_regime(2020) == "2020_PLUS_OMB_1997_DAS_DIFFERENTIAL_PRIVACY"

    api_matrix = [
        ["NAME", "P1_001N", "state", "county"],
        ["Sweetwater County, Wyoming", "42272", "56", "037"],
        ["Capitol Planning Region, Connecticut", "976248", "09", "110"],
    ]
    parsed_api = parse_census_api_matrix(api_matrix, year=2022)
    assert parsed_api[0]["fips"] == "56037"
    assert parsed_api[0]["population"] == 42_272.0
    assert parsed_api[1]["fips"] == "09110"
    assert parsed_api[1]["fips_boundary_regime"] == "CT_9_PLANNING_REGION_2022_PLUS"

    csv_text = (
        "fips,geography_name,year,population,count\n"
        "09003,Hartford County Connecticut,1930,421097,2\n"
        "06037,Los Angeles County California,2000,9519338,145\n"
        "06037,Los Angeles County California,2020,10014009,188\n"
    )
    parsed_csv = parse_census_csv_text(csv_text)
    assert parsed_csv[0]["fips_boundary_regime"] == "CT_LEGACY_8_COUNTY_PRE_2022"
    assert parsed_csv[0]["racial_taxonomy_regime"] == "1930_SEPARATE_MEXICAN_RACE_SCHEDULE"

    with pytest.raises(CensusDenominatorValidationError):
        parse_census_csv_text("fips,geography_name,year,population\n56037,Sweetwater,2020,0\n")

    # Verify cloud-IP HTTP 302 redirect to `missing_key.html` (`x-datawebapi-keyerror: 1`) is caught
    def census_redirect_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("key") == "valid-census-key":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=json.dumps(api_matrix).encode("utf-8"),
            )
        return httpx.Response(
            302,
            headers={
                "location": "https://api.census.gov/data/missing_key.html",
                "x-datawebapi-keyerror": "1",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(census_redirect_handler))
    unkeyed_census = CensusDenominatorAdapter(client=client)
    with pytest.raises(ArchivalUpstreamError, match="missing_key.html"):
        unkeyed_census.fetch_api_table(year=2020, for_geography="county:*")

    keyed_census = CensusDenominatorAdapter(api_key="valid-census-key", client=client)
    assert isinstance(keyed_census, SourceAdapter)
    fetched_rows = keyed_census.fetch_api_table(year=2020, for_geography="county:*")
    assert len(fetched_rows) == 2

    with session_factory() as session:
        # Raw IPUMS NHGIS public export is blocked without internal-only derived flag
        with pytest.raises(RestrictedSourcePolicyError, match="DERIVED_ONLY_NO_RAW_EXPORT"):
            keyed_census.materialize_denominator_panel(
                session,
                cas,
                rows=parsed_csv,
                slug="nhgis-blocked-test",
                source_origin="ipums_nhgis",
            )

        ds = keyed_census.materialize_denominator_panel(
            session,
            cas,
            rows=parsed_csv + parsed_api,
            slug="census-denominator-unit-panel",
            version="2026.12",
        )
        assert ds.source_modality == SourceModality.CENSUS_HARMONIZED_PANEL.value
        assert ds.row_count == 5
        recorded_codes = {b["code"] for b in ds.known_measurement_breaks_json}
        assert "1930_SEPARATE_MEXICAN_RACIAL_CATEGORY" in recorded_codes
        assert "2000_OMB_1997_MARK_ONE_OR_MORE_MULTIRACE_BREAK" in recorded_codes
        assert "2020_DIFFERENTIAL_PRIVACY_DAS_AND_TWO_QUESTION_CODING" in recorded_codes
        assert "2022_CONNECTICUT_COUNTY_TO_PLANNING_REGION_FIPS" in recorded_codes
    client.close()


# ===========================================================================
# 4. FBI CDE HATE CRIME ADAPTER & DUAL-MODALITY FBI / BJS NCVS PANEL
# ===========================================================================


def test_fbi_cde_adapter_and_dual_modality_fbi_ncvs_comparison_dataset(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    # Confirm backward-compatible re-export from bjs_ncvs.py
    assert bjs_reexported_dual_builder is build_dual_modality_fbi_ncvs_comparison_dataset

    fbi_break_codes = {b["code"] for b in KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS}
    assert fbi_break_codes == {
        "1991_HATE_CRIME_STATISTICS_ACT_ONSET",
        "2021_FBI_SRS_TO_NIBRS_TRANSITION",
        "2023_FBI_SUPPLEMENTAL_2021_BACKFILL",
    }

    # Pre-1991 rows must fail validation (before Hate Crime Statistics Act onset)
    with pytest.raises(FbiCdeValidationError):
        validate_and_normalize_fbi_cde_row(
            {"year": 1989, "incident_count": 100, "population": 246_000_000}
        )

    fbi_csv = (
        "year,incident_count,population,population_coverage_share,participating_agencies\n"
        "1991,4558,252153000,0.491,2771\n"
        "2020,8263,331512000,0.908,15138\n"
        "2021,7262,332032000,0.648,11834\n"
    )
    parsed_fbi = parse_fbi_hate_crime_csv(fbi_csv)
    assert len(parsed_fbi) == 3
    assert parsed_fbi[2]["year"] == 2021
    assert parsed_fbi[2]["population_coverage_share"] == pytest.approx(0.648)
    assert parsed_fbi[2]["omits_major_non_nibrs_cities"] is True
    assert parsed_fbi[2]["reporting_regime"] == "NIBRS_INITIAL_2021_DROP_64_8_PCT"

    def fbi_mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("API_KEY") == "test-data-gov-key"
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=json.dumps({"results": parsed_fbi}).encode("utf-8"),
        )

    client = httpx.Client(transport=httpx.MockTransport(fbi_mock_handler))
    fbi_adapter = FbiCdeHateCrimeAdapter(api_key="test-data-gov-key", client=client)
    assert isinstance(fbi_adapter, SourceAdapter)
    summary_rows = fbi_adapter.fetch_national_summary(start_year=1991, end_year=2021)
    assert len(summary_rows) == 3

    with session_factory() as session:
        fbi_ds = fbi_adapter.materialize_hate_crime_panel(
            session,
            cas,
            rows=summary_rows,
            slug="fbi-cde-unit-panel",
            version="2026.12",
        )
        assert fbi_ds.source_modality == SourceModality.ADMINISTRATIVE_POLICE.value
        assert fbi_ds.missingness_regime == MissingnessRegime.MNAR.value

        # Build the 30-year (1995-2024) Dual-Modality FBI CDE + BJS NCVS comparison dataset
        assert len(DUAL_MODALITY_FBI_NCVS_1995_2024_ROWS) == 30
        dual_ds = build_dual_modality_fbi_ncvs_comparison_dataset(session, cas)
        assert dual_ds.source_modality == SourceModality.MULTI_LIST_LINKED.value
        assert dual_ds.missingness_regime == MissingnessRegime.MNAR.value
        assert dual_ds.row_count == 30
        assert dual_ds.temporal_coverage_edtf == "1995/2024"

        # Verify PELT + 4-Gate attribution classifies the 2021 NIBRS drop as MEASUREMENT_COVERAGE_BREAK
        pelt_run = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=dual_ds.id,
                research_question="Evaluate 2021 SRS-to-NIBRS agency coverage drop vs BJS NCVS.",
                epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
                unit_of_analysis="national-year",
                target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
                estimand_label="Dual-Modality PELT Break Attribution",
                method_config=PeltBreaksConfig(
                    time_col="year",
                    value_col="fbi_initial_release_incidents",
                    exposure_col="population",
                    coverage_col="fbi_initial_coverage_share",
                    negative_control_col="fbi_participating_agencies",
                    corroborating_modality_col="ncvs_hate_victimization_rate_per_100k",
                    penalty_scale=1.0,
                    min_segment_size=1,
                ),
            ),
        )
        breaks = pelt_run.estimates_json["attributed_breaks"]
        assert any(
            b["classification"] == "MEASUREMENT_COVERAGE_BREAK"
            and b["gate1_admin_catalog_match"] == "2021_FBI_SRS_TO_NIBRS_TRANSITION"
            for b in breaks
        )

        # Verify ForecastEligibilityGate abstains on unanchored police counts and passes on audited NCVS
        fc_abstain = register_forecast_request(
            session,
            cas,
            dataset_id=dual_ds.id,
            target_quantity="Unanchored FBI Police Incident Count",
            geographic_scope="United States",
            training_period="1995/2024",
            horizon_periods=2,
            value_col="fbi_initial_release_incidents",
            time_col="year",
            coverage_col="fbi_initial_coverage_share",
            ascertainment_audited=False,
        )
        assert fc_abstain.eligibility_gate_passed is False
        assert fc_abstain.failed_gate_code == "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
        assert len(fc_abstain.manski_bounds_fallback_json) == 5

        fc_survey = register_forecast_request(
            session,
            cas,
            dataset_id=dual_ds.id,
            target_quantity="Audited BJS NCVS Victimization Rate per 100k",
            geographic_scope="United States",
            training_period="1995/2024",
            horizon_periods=3,
            value_col="ncvs_hate_victimization_rate_per_100k",
            time_col="year",
            ascertainment_audited=True,
            model_family="linear_trend_glm",
        )
        assert fc_survey.eligibility_gate_passed is True
        assert fc_survey.failed_gate_code is None
        assert len(fc_survey.forecast_intervals_json) == 3
    client.close()


# ===========================================================================
# 5. MULTI-COMMUNITY SEED CORPUS COMPLETENESS, STEWARDSHIP & ARCHIVAL EXPORT
# ===========================================================================


def test_multi_community_seed_corpus_completeness_idempotency_and_governance(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
    tmp_path: Path,
) -> None:
    session_factory, cas = db_and_cas

    with session_factory() as session:
        manifest_first = load_foundational_public_domain_corpus(session, cas)
        session.commit()

        counts_first = (
            len(session.scalars(select(SourceArtifact)).all()),
            len(session.scalars(select(Entity)).all()),
            len(session.scalars(select(Assertion)).all()),
            len(session.scalars(select(SkosConcept)).all()),
            len(session.scalars(select(ConnectionHypothesisRecord)).all()),
            len(session.scalars(select(StatisticalDataset)).all()),
            len(session.scalars(select(AnalyticalRun)).all()),
            len(session.scalars(select(ForecastRegistration)).all()),
            len(session.scalars(select(R3ContemporaryCaseEnvelope)).all()),
            len(session.scalars(select(PublicationSnapshot)).all()),
        )

        # Second invocation must be 100% idempotent with zero duplicate records
        manifest = load_foundational_public_domain_corpus(session, cas)
        session.commit()

        counts_second = (
            len(session.scalars(select(SourceArtifact)).all()),
            len(session.scalars(select(Entity)).all()),
            len(session.scalars(select(Assertion)).all()),
            len(session.scalars(select(SkosConcept)).all()),
            len(session.scalars(select(ConnectionHypothesisRecord)).all()),
            len(session.scalars(select(StatisticalDataset)).all()),
            len(session.scalars(select(AnalyticalRun)).all()),
            len(session.scalars(select(ForecastRegistration)).all()),
            len(session.scalars(select(R3ContemporaryCaseEnvelope)).all()),
            len(session.scalars(select(PublicationSnapshot)).all()),
        )
        assert counts_second == counts_first
        assert set(manifest.assertions_by_key) == set(manifest_first.assertions_by_key)

        # 1. Backward compatibility: original foundational keys & leading ordering preserved
        assertion_keys = list(manifest.assertions_by_key.keys())
        assert assertion_keys[:3] == [
            "rock_springs_casualties_28",
            "rock_springs_casualties_15_wire",
            "rock_springs_grand_jury_no_bill",
        ]
        for orig_key in (
            "rock_springs_casualties_28",
            "rock_springs_casualties_15_wire",
            "rock_springs_grand_jury_no_bill",
            "rock_springs_indemnity_1887",
            "rock_springs_shoshone_treaty_context",
            "eo_9066_exclusion",
            "topaz_incarceration",
            "korematsu_conviction_and_vacatur",
            "gong_lum_shared_delta_history",
        ):
            assert orig_key in manifest.assertions_by_key

        # 2. Multi-community historical coverage across all 5 communities & cross-community solidarity
        expected_multi_community_assertions = {
            # Asian American
            "la_chinese_massacre_1871_casualties",
            "chinese_exclusion_act_1882_bar",
            "tacoma_seattle_expulsions_1885_1886",
            "yick_wo_equal_protection_1886",
            "wong_kim_ark_birthright_citizenship_1898",
            "wra_bureaucratic_euphemisms_1942",
            "ex_parte_endo_habeas_1944",
            "civil_liberties_act_redress_1988",
            "vincent_chin_state_probation_1983",
            "vincent_chin_federal_ebens_reversal_1986",
            # Black / African American
            "ku_klux_klan_act_1871_section_1983",
            "elaine_moore_v_dempsey_1923",
            "tulsa_race_massacre_commission_2001",
            "brown_v_board_desegregation_1954",
            "loving_v_virginia_1967",
            # Indigenous / Native American
            "cherokee_freedmen_treaty_and_dawes",
            "federal_indian_boarding_schools_doi_2022",
            # Latino / Hispanic & Chicano
            "treaty_guadalupe_hidalgo_1848_rights",
            "bracero_program_pub_l_82_78",
            "mendez_v_westminster_coalition_1947",
            "hernandez_v_texas_jury_equal_protection_1954",
            # Jewish & Cross-Community Solidarity
            "rosenwald_hbcu_rural_schools_5357",
            "refugee_holocaust_scholars_hbcus",
            "shelley_v_kraemer_covenants_1948",
        }
        assert expected_multi_community_assertions.issubset(manifest.assertions_by_key.keys())

        # Verify Vincent Chin state vs. federal scoped LegalDeterminations & SCOPE_DIVERGENCE link
        chin_state = manifest.assertions_by_key["vincent_chin_state_probation_1983"]
        chin_fed = manifest.assertions_by_key["vincent_chin_federal_ebens_reversal_1986"]
        rev_state = session.get(AssertionRevision, chin_state.current_revision_id)
        rev_fed = session.get(AssertionRevision, chin_fed.current_revision_id)
        assert rev_state is not None and rev_fed is not None
        ld_state = rev_state.epistemic_vector_json["legal_determination"]
        ld_fed = rev_fed.epistemic_vector_json["legal_determination"]
        assert ld_state["proceeding_type"] == LegalProceedingType.CRIMINAL_PROSECUTION.value
        assert ld_state["outcome"] == LegalOutcome.CONVICTED.value
        assert (
            ld_fed["proceeding_type"]
            == LegalProceedingType.CIVIL_RIGHTS_FEDERAL_PROSECUTION.value
        )
        assert "800 F.2d 1422" in rev_fed.summary_statement
        assert any(
            rel.backing_assertion_id == chin_state.id
            and rel.competing_assertion_id == chin_fed.id
            and rel.epistemic_relation_type == EpistemicRelationType.SCOPE_DIVERGENCE.value
            for rel in manifest.relationships
        )

        # Verify Mendez v. Westminster cross-community amicus coalition & parallel Lattice-B narratives
        mendez_ent = manifest.entities_by_key["mendez_v_westminster_1946_1947"]
        mendez_layers = get_joined_community_narratives(session, target_entity_id=mendez_ent.id)
        assert len(mendez_layers) == 3
        assert {layer["community_slug"] for layer in mendez_layers} == {
            "chicano-and-latino-civil-rights-heritage",
            "japanese-american-incarceration-survivors-and-descendants",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
        }

        # 3. Authentic IIIF `iiif_canvas_uri` and `iiif_xywh` populated on ALL EvidenceSpans
        all_spans = session.scalars(select(EvidenceSpan)).all()
        assert len(all_spans) >= 30
        for sp in all_spans:
            assert sp.iiif_canvas_uri is not None and sp.iiif_canvas_uri.startswith("https://")
            assert sp.iiif_xywh is not None and sp.iiif_xywh.startswith("xywh=")

        # 4. Community-specific reparative SKOS-XL concepts
        skos_slugs = {c.concept_slug for c in manifest.skos_concepts}
        assert {
            "japanese-american-wwii-incarceration",
            "anti-chinese-expulsion-and-massacre",
            "racial-terror-lynching-and-massacre",
            "federal-indian-boarding-school-forced-assimilation",
            "five-tribes-freedmen-treaty-citizenship",
            "mexican-american-school-desegregation",
            "racially-restrictive-property-covenant",
        }.issubset(skos_slugs)

        # 5. Two-Lattice Stewardship: R2 trauma gate, TK_CS, Public Accountability Floor & R3 firewall
        doi_src = manifest.sources_by_key["doi_boarding_school_report_2022"]
        assert doi_src.risk_tier == RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value
        assert "TK_CS" in doi_src.tk_bc_labels_json

        unack_decision = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=list(doi_src.stewardship_communities_json),
            tk_bc_labels=list(doi_src.tk_bc_labels_json),
            risk_tier=doi_src.risk_tier,
            source_type=doi_src.source_type,
            caller_acknowledged_trauma_gate=False,
        )
        assert unack_decision.allowed_for_caller is False
        assert unack_decision.requires_trauma_content_gate is True
        assert unack_decision.forbid_generative_training is True

        ack_decision = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=list(doi_src.stewardship_communities_json),
            tk_bc_labels=list(doi_src.tk_bc_labels_json),
            risk_tier=doi_src.risk_tier,
            source_type=doi_src.source_type,
            caller_acknowledged_trauma_gate=True,
        )
        assert ack_decision.allowed_for_caller is True

        # Ratified 1866 Cherokee Treaty carries COMMUNITY_STEWARD_GATED policy but remains
        # publicly inspectable under PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR!
        cherokee_src = manifest.sources_by_key["cherokee_treaty_1866_14_stat_799"]
        treaty_decision = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=list(cherokee_src.stewardship_communities_json),
            risk_tier=cherokee_src.risk_tier,
            source_type=cherokee_src.source_type,
            caller_acknowledged_trauma_gate=True,
        )
        assert treaty_decision.allowed_for_caller is True
        assert treaty_decision.public_accountability_floor_applied is True
        assert len(treaty_decision.combined_attribution_notices) == 2

        # R3ContemporaryCaseEnvelope 4-part epistemic separation & living-person redaction
        assert "shepard_byrd_public_exemplar" in manifest.r3_envelopes_by_key
        assert "jacky_jie_cai_liang_2026" in manifest.r3_envelopes_by_key
        r3_env = manifest.r3_envelopes_by_key["shepard_byrd_public_exemplar"]
        assert r3_env.private_living_persons_redacted is True
        assert r3_env.bias_motive_established_in_law is True
        assert len(r3_env.official_charges_json) >= 1
        assert len(r3_env.alleged_motives_json) >= 1
        assert len(r3_env.adjudicated_findings_json) >= 1

        r3_liang = manifest.r3_envelopes_by_key["jacky_jie_cai_liang_2026"]
        assert r3_liang.private_living_persons_redacted is True
        assert r3_liang.bias_motive_established_in_law is False
        assert len(r3_liang.official_charges_json) == 3
        assert len(r3_liang.alleged_motives_json) >= 2
        assert len(r3_liang.adjudicated_findings_json) >= 1
        assert "Maimonides Medical Center" in r3_liang.documented_event_summary
        assert "CAPAC" in r3_liang.documented_event_summary

        # 6. Falsifiable ConnectionHypothesisRecord dossiers (>=4 dossiers, each >=3 divergences)
        assert len(manifest.connection_hypotheses) >= 4
        for hyp in manifest.connection_hypotheses:
            assert hyp.status
            assert len(hyp.structural_divergences_json) >= 3
            assert hyp.negative_control_summary_json["executed_against_live_db"] is True
            assert len(hyp.supporting_assertion_ids_json) >= 2
            assert len(hyp.falsification_criteria) >= 30

        # 7. Quantitative Datasets (5), AnalyticalRuns (6), Forecasts (2), Tasks & Snapshot
        assert set(manifest.datasets_by_key.keys()) == {
            "dual_modality_fbi_ncvs",
            "county_census_denominators",
            "state_reporting_policy_did",
            "us_50state_spatial_coverage",
            "historical_massacre_multilist_mse",
        }
        assert set(manifest.analytical_runs_by_key.keys()) == {
            "pelt_measurement_breaks",
            "manski_partial_id_bounds",
            "clayton_kaldor_eb_shrinkage",
            "callaway_santanna_staggered_did",
            "spatial_moran_lisa_diagnostics",
            "hrdag_mse_massacre_casualties",
        }
        cs_run = manifest.analytical_runs_by_key["callaway_santanna_staggered_did"]
        assert isinstance(cs_run.estimates_json["overall_att"], float)
        assert cs_run.estimates_json["overall_att"] > 0.0
        assert cs_run.uncertainty_json["overall_se"] > 0.0
        assert "honest_did" in cs_run.sensitivity_json
        assert cs_run.sensitivity_json["honest_did"]["forbid_central_point_line"] is True

        moran_run = manifest.analytical_runs_by_key["spatial_moran_lisa_diagnostics"]
        assert len(moran_run.estimates_json["lisa_units"]) == 51
        assert "morans_i" in moran_run.estimates_json

        mse_run = manifest.analytical_runs_by_key["hrdag_mse_massacre_casualties"]
        assert mse_run.estimates_json["n_observed"] > 0
        assert mse_run.uncertainty_json["ci_upper"] >= mse_run.uncertainty_json["ci_lower"]

        fc_abs = manifest.forecasts_by_key["fbi_unanchored_abstention"]
        fc_aud = manifest.forecasts_by_key["ncvs_audited_survey_forecast"]
        assert fc_abs.eligibility_gate_passed is False
        assert fc_abs.failed_gate_code == "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
        assert len(fc_abs.manski_bounds_fallback_json) == 5
        assert fc_aud.eligibility_gate_passed is True
        assert fc_aud.failed_gate_code is None
        assert len(fc_aud.forecast_intervals_json) == 3

        assert len(manifest.research_tasks) >= 1
        assert all(
            isinstance(t, ResearchTask) and t.priority_score > 0.0 for t in manifest.research_tasks
        )

        snap = manifest.publication_snapshot
        assert snap is not None
        assert len(snap.leaf_commitments_json) >= 30
        recomputed_root, _ = compute_merkle_root_and_proofs(
            [leaf["salted_commitment_hex"] for leaf in snap.leaf_commitments_json]
        )
        assert recomputed_root == snap.merkle_root_sha256

        # 8. Zero SYNTHETIC:// leakage and zero TIER_3_RESTRICTED_DOMAINS scraping in corpus
        assert len(TIER_3_OUTBOUND_BIBLIOGRAPHIC_REFERENCES) >= 5
        all_sources = session.scalars(select(SourceArtifact)).all()
        for src in all_sources:
            assert src.is_synthetic is False
            assert not is_synthetic_uri(src.uri)
            assert not is_synthetic_uuid(src.id)
            assert_domain_permitted(src.uri)
            for restricted_host in TIER_3_RESTRICTED_DOMAINS:
                assert restricted_host not in src.uri.lower()

        for ent in session.scalars(select(Entity)).all():
            assert ent.is_synthetic is False
            assert not is_synthetic_uuid(ent.id)

        for ds in session.scalars(select(StatisticalDataset)).all():
            assert ds.is_synthetic is False
            assert not is_synthetic_uuid(ds.id)

        # 9. Verify 30-year archival edition export & cryptographic zero-leakage verification
        edition_dir = tmp_path / "multi-community-edition"
        export_manifest = export_archival_edition(
            session,
            cas,
            edition_dir,
            edition_tag="2026.12-multi-community-test",
            title="Sonderance Multi-Community Public Domain Verification Edition",
        )
        assert export_manifest.exported_assertion_count >= 30
        assert export_manifest.exported_dataset_count == 5
        assert export_manifest.exported_run_count == 6
        assert export_manifest.exported_forecast_count == 2

    verification = verify_archival_edition(edition_dir, raise_on_error=True)
    assert verification.is_valid is True
    assert verification.errors == ()
