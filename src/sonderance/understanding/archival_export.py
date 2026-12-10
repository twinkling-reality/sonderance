"""30-Year "Pet Rock" Archival Edition Builder & Cryptographic Verifier.

Implements UVic Endings Principles + US Library of Congress Recommended Formats Statement
(`fdd000461` SQLite 3 + Zstd Apache Parquet + W3C PROV-O / Web Annotation / SKOS LOUD JSON-LD 1.1)
+ RO-Crate 1.2 packaging + POSI v2.0 Insurance:
1. `archive.sqlite`: Single-file preservation SQLite (`VACUUM INTO`) containing strictly
   non-synthetic, non-tombstoned, publicly releasable `PUBLISHED` records.
2. `datasets/*.parquet`: Verified immutable Zstd Apache Parquet frames.
3. `knowledge_graph.jsonld`: Deterministic LOUD JSON-LD 1.1 knowledge graph.
4. `ro-crate-metadata.json`: Valid RO-Crate 1.2 (`https://w3id.org/ro/crate/1.2/context`) manifest.
5. `MANIFEST.sha256` & `verify_archival_edition`: 100% bit-level integrity + zero-leakage verifier.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import compute_merkle_root_and_proofs
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.ids import (
    SYNTHETIC_CANARY_TOKEN,
    SYNTHETIC_URI_SCHEME,
    SYNTHETIC_UUID_PREFIX_HEX,
    ArkObjectKind,
    is_synthetic_uri,
    is_synthetic_uuid,
    mint_ark,
    sha256_bytes,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    CommunityNarrativeLayer,
    CommunityStewardshipPolicy,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    IdentityAssertion,
    LineageEdge,
    LineageNode,
    Place,
    PlaceLocation,
    PlaceRelation,
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    SkosConcept,
    SourceArtifact,
    StatisticalDataset,
    SynthesisArtifact,
)
from sonderance.kernel.stewardship import (
    PUBLIC_ACCOUNTABILITY_SOURCE_TYPES,
    RESTRICTED_TK_LABELS,
    AccessRestrictionRank,
    evaluate_two_lattice_stewardship,
)
from sonderance.understanding.contracts import StrictContractModel
from sonderance.understanding.static_viewer import (
    STATIC_VIEWER_REQUIRED_FILES,
    StaticViewerAssetMeta,
    build_static_edition_viewer,
)

RO_CRATE_1_2_CONTEXT = "https://w3id.org/ro/crate/1.2/context"
LOC_SQLITE_FDD_URI = "https://www.loc.gov/preservation/digital/formats/fdd/fdd000461.shtml"
DEFAULT_EDITION_LICENSE_URI = "https://creativecommons.org/licenses/by/4.0/"


class ArchivalIntegrityError(RuntimeError):
    """Raised when an archival edition fails bit-level SHA-256 or epistemic isolation checks."""

    def __init__(self, message: str, *, report: ArchivalVerificationReport) -> None:
        super().__init__(message)
        self.report = report


class ArchivalExportManifest(StrictContractModel):
    """Summary returned upon building a 30-year self-contained Pet Rock archival edition."""

    edition_dir: str
    edition_tag: str
    exported_at: datetime
    exported_source_count: int
    exported_entity_count: int
    exported_place_count: int
    exported_assertion_count: int
    exported_dataset_count: int
    exported_run_count: int
    exported_forecast_count: int
    exported_snapshot_count: int
    manifest_sha256: str
    file_digests: dict[str, str]


class ArchivalVerificationReport(StrictContractModel):
    """Bit-level and epistemic leakage audit report produced by `verify_archival_edition`."""

    is_valid: bool
    edition_dir: str
    verified_file_count: int
    exported_assertion_count: int
    exported_dataset_count: int
    file_digests: dict[str, str]
    errors: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# PUBLIC ARCHIVAL ELIGIBILITY FILTERS
# ---------------------------------------------------------------------------


def _is_public_open_or_attribution(
    session: Session,
    *,
    stewardship_communities: list[str],
    tk_bc_labels: list[str] | None = None,
    risk_tier: str,
    source_type: str | None = None,
    is_living_private_person: bool = False,
    metadata_json: dict[str, Any] | None = None,
) -> bool:
    if metadata_json and metadata_json.get("embargoed") is True:
        return False
    decision = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=stewardship_communities,
        tk_bc_labels=tk_bc_labels,
        risk_tier=risk_tier,
        source_type=source_type,
        is_living_private_person=is_living_private_person,
        caller_communities=set(),
        caller_roles=set(),
        caller_acknowledged_trauma_gate=True,
    )
    if not decision.allowed_for_caller:
        return False
    return decision.effective_access_level in {
        AccessRestrictionRank.PUBLIC_OPEN.name,
        AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED.name,
    }


def _collect_plan_uuids(payload: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(payload, dict):
        for k, v in payload.items():
            if k in {
                "target_artifact_id",
                "analytical_run_id",
                "forecast_registration_id",
                "dataset_id",
                "assertion_id",
            } and isinstance(v, str):
                found.add(v)
            elif k in {"assertion_ids", "evidence_span_ids", "competing_assertion_ids"} and isinstance(
                v, list
            ):
                for item in v:
                    if isinstance(item, str):
                        found.add(item)
            else:
                found.update(_collect_plan_uuids(v))
    elif isinstance(payload, list):
        for item in payload:
            found.update(_collect_plan_uuids(item))
    return found


def _clone_row(model_cls: type[Any], src_obj: Any, **overrides: Any) -> Any:
    data: dict[str, Any] = {}
    for col in model_cls.__table__.columns:
        data[col.name] = getattr(src_obj, col.name)
    data.update(overrides)
    return model_cls(**data)


def _parquet_filename(ds: StatisticalDataset) -> str:
    safe_slug = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in ds.slug)
    safe_ver = "".join(ch if (ch.isalnum() or ch in ".-_") else "_" for ch in ds.version)
    return f"{safe_slug}-{safe_ver}-{ds.parquet_sha256[:12]}.parquet"


def _iso_utc(dt: datetime) -> str:
    dt_utc = dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    return dt_utc.isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# LOUD JSON-LD 1.1 & RO-CRATE 1.2 SERIALIZERS
# ---------------------------------------------------------------------------


def _build_loud_knowledge_graph_jsonld(
    *,
    edition_tag: str,
    exported_at: datetime,
    concepts: list[SkosConcept],
    sources: list[SourceArtifact],
    spans: list[EvidenceSpan],
    places: list[Place],
    place_locations: dict[uuid.UUID, list[PlaceLocation]],
    entities: list[Entity],
    entity_aliases: dict[uuid.UUID, list[EntityAlias]],
    assertions: list[Assertion],
    revisions_by_id: dict[uuid.UUID, AssertionRevision],
    evidence_links_by_rev: dict[uuid.UUID, list[AssertionEvidenceLink]],
    spans_by_id: dict[uuid.UUID, EvidenceSpan],
    sources_by_id: dict[uuid.UUID, SourceArtifact],
    entities_by_id: dict[uuid.UUID, Entity],
    places_by_id: dict[uuid.UUID, Place],
    datasets: list[StatisticalDataset],
    runs: list[AnalyticalRun],
    forecasts: list[ForecastRegistration],
) -> dict[str, Any]:
    """Build deterministic LOUD JSON-LD 1.1 document aligned with PROV-O, Web Annotation, and SKOS."""
    graph: list[dict[str, Any]] = []

    for concept in sorted(concepts, key=lambda c: c.ark_id):
        alt_labels: list[str] = []
        hidden_labels: list[str] = []
        for lbl in concept.labels_xl_json or []:
            lit = lbl.get("literal_form")
            role = lbl.get("lexical_role", "")
            if not isinstance(lit, str):
                continue
            if role in {"DEROGATORY_HISTORICAL_SLUR", "MISSPELLING_OR_OCR_VARIANT"}:
                hidden_labels.append(lit)
            else:
                alt_labels.append(lit)
        node: dict[str, Any] = {
            "@id": f"https://sonderance.org/{concept.ark_id}",
            "@type": ["skos:Concept", "prov:Entity"],
            "dcterms:identifier": concept.ark_id,
            "skos:inScheme": concept.scheme_code,
            "skos:prefLabel": {"@language": "en", "@value": concept.pref_label_en},
        }
        if concept.scope_note:
            node["skos:scopeNote"] = concept.scope_note
        if alt_labels:
            node["skos:altLabel"] = sorted(set(alt_labels))
        if hidden_labels:
            node["skos:hiddenLabel"] = sorted(set(hidden_labels))
        graph.append(node)

    for src in sorted(sources, key=lambda s: s.ark_id):
        src_node: dict[str, Any] = {
            "@id": f"https://sonderance.org/{src.ark_id}",
            "@type": ["prov:Entity", "crm:E73_Information_Object"],
            "dcterms:identifier": src.ark_id,
            "dcterms:title": src.title,
            "dcterms:type": src.source_type,
            "dcterms:rights": src.copyright_status_uri,
            "dcterms:language": src.language_code,
            "sonderance:sourceUri": src.uri,
            "sonderance:contentSha256": src.content_sha256,
            "prov:generatedAtTime": _iso_utc(src.ingested_at),
        }
        if src.reported_edtf:
            src_node["sonderance:reportedTimeEdtf"] = src.reported_edtf
        if src.holding_institution:
            src_node["prov:wasAttributedTo"] = src.holding_institution
        if src.provenance_chain_root_id and src.provenance_chain_root_id in sources_by_id:
            root_src = sources_by_id[src.provenance_chain_root_id]
            src_node["prov:wasDerivedFrom"] = f"https://sonderance.org/{root_src.ark_id}"
        graph.append(src_node)

    for sp in sorted(spans, key=lambda s: s.ark_id):
        parent_src = sources_by_id[sp.source_id]
        selectors: list[dict[str, Any]] = [
            {
                "type": "TextQuoteSelector",
                "exact": sp.exact_quote,
                **({"prefix": sp.prefix_context} if sp.prefix_context else {}),
                **({"suffix": sp.suffix_context} if sp.suffix_context else {}),
            }
        ]
        if sp.char_start is not None and sp.char_end is not None:
            selectors.append(
                {
                    "type": "TextPositionSelector",
                    "start": sp.char_start,
                    "end": sp.char_end,
                }
            )
        if sp.iiif_xywh:
            selectors.append(
                {
                    "type": "FragmentSelector",
                    "conformsTo": "http://www.w3.org/TR/media-frags/",
                    "value": f"xywh={sp.iiif_xywh.removeprefix('xywh=')}",
                }
            )
        graph.append(
            {
                "@id": f"https://sonderance.org/{sp.ark_id}",
                "@type": ["Annotation", "prov:Entity"],
                "dcterms:identifier": sp.ark_id,
                "motivation": "citing",
                "target": {
                    "type": "SpecificResource",
                    "source": sp.iiif_canvas_uri or f"https://sonderance.org/{parent_src.ark_id}",
                    "selector": selectors,
                },
                "prov:hadPrimarySource": f"https://sonderance.org/{parent_src.ark_id}",
                "sonderance:spanSha256": sp.span_sha256,
                "prov:generatedAtTime": _iso_utc(sp.created_at),
            }
        )

    for pl in sorted(places, key=lambda p: p.ark_id):
        locs = place_locations.get(pl.id, [])
        graph.append(
            {
                "@id": f"https://sonderance.org/{pl.ark_id}",
                "@type": ["crm:E53_Place", "prov:Entity"],
                "dcterms:identifier": pl.ark_id,
                "skos:prefLabel": pl.canonical_name,
                "sonderance:featureClass": pl.feature_class,
                "sonderance:locations": [
                    {
                        "spatialPrecision": loc.spatial_precision,
                        "uncertaintyRadiusMeters": loc.uncertainty_radius_meters,
                        "latitude": loc.latitude,
                        "longitude": loc.longitude,
                        "validEdtf": loc.valid_edtf,
                        "geometry": loc.geojson_geometry,
                    }
                    for loc in locs
                ],
            }
        )

    for ent in sorted(entities, key=lambda e: e.ark_id):
        aliases = [a.name_variant for a in entity_aliases.get(ent.id, [])]
        ent_node: dict[str, Any] = {
            "@id": f"https://sonderance.org/{ent.ark_id}",
            "@type": ["prov:Entity", "crm:E77_Persistent_Item"],
            "dcterms:identifier": ent.ark_id,
            "skos:prefLabel": ent.canonical_label,
            "sonderance:entityType": ent.entity_type,
        }
        if ent.description:
            ent_node["dcterms:description"] = ent.description
        if aliases:
            ent_node["skos:altLabel"] = sorted(set(aliases))
        if ent.wikidata_qid:
            ent_node["skos:exactMatch"] = f"http://www.wikidata.org/entity/{ent.wikidata_qid}"
        graph.append(ent_node)

    for asrt in sorted(assertions, key=lambda a: a.ark_id):
        if asrt.current_revision_id is None or asrt.current_revision_id not in revisions_by_id:
            continue
        rev = revisions_by_id[asrt.current_revision_id]
        subj_ent = entities_by_id[asrt.subject_entity_id]
        ev_links = evidence_links_by_rev.get(rev.id, [])
        derived_from = sorted(
            f"https://sonderance.org/{spans_by_id[lnk.evidence_span_id].ark_id}"
            for lnk in ev_links
            if lnk.evidence_span_id in spans_by_id
        )
        asrt_node: dict[str, Any] = {
            "@id": f"https://sonderance.org/{asrt.ark_id}",
            "@type": ["prov:Entity", "crminf:I2_Belief"],
            "dcterms:identifier": asrt.ark_id,
            "dcterms:hasVersion": str(rev.version_number),
            "sonderance:revisionArk": rev.ark_id,
            "sonderance:subject": f"https://sonderance.org/{subj_ent.ark_id}",
            "sonderance:predicate": asrt.predicate,
            "dcterms:description": rev.summary_statement,
            "sonderance:validTimeEdtf": rev.valid_edtf,
            "sonderance:comprehensionMode": rev.comprehension_mode,
            "sonderance:polarity": rev.polarity,
            "sonderance:evidentiaryStatus": rev.evidentiary_status,
            "sonderance:epistemicVector": rev.epistemic_vector_json,
            "sonderance:canonicalSha256": rev.canonical_sha256,
            "prov:wasAttributedTo": rev.created_by,
            "prov:generatedAtTime": _iso_utc(rev.ingested_at),
        }
        if asrt.object_entity_id and asrt.object_entity_id in entities_by_id:
            obj_ent = entities_by_id[asrt.object_entity_id]
            asrt_node["sonderance:objectEntity"] = f"https://sonderance.org/{obj_ent.ark_id}"
        if asrt.place_id and asrt.place_id in places_by_id:
            pl = places_by_id[asrt.place_id]
            asrt_node["sonderance:place"] = f"https://sonderance.org/{pl.ark_id}"
        if derived_from:
            asrt_node["prov:wasDerivedFrom"] = derived_from
        graph.append(asrt_node)

    datasets_by_id = {d.id: d for d in datasets}
    for ds in sorted(datasets, key=lambda d: d.ark_id):
        graph.append(
            {
                "@id": f"https://sonderance.org/{ds.ark_id}",
                "@type": ["prov:Entity", "dcterms:Dataset"],
                "dcterms:identifier": ds.ark_id,
                "dcterms:title": ds.title,
                "dcterms:hasVersion": ds.version,
                "dcterms:license": ds.license_uri,
                "sonderance:unitOfAnalysis": ds.unit_of_analysis,
                "sonderance:denominatorMethodology": ds.denominator_methodology,
                "sonderance:missingnessRegime": ds.missingness_regime,
                "sonderance:temporalCoverageEdtf": ds.temporal_coverage_edtf,
                "sonderance:parquetSha256": ds.parquet_sha256,
                "sonderance:archivePath": f"datasets/{_parquet_filename(ds)}",
            }
        )

    for run in sorted(runs, key=lambda r: r.ark_id):
        ds = datasets_by_id[run.dataset_id]
        graph.append(
            {
                "@id": f"https://sonderance.org/{run.ark_id}",
                "@type": ["prov:Activity", "prov:Entity"],
                "dcterms:identifier": run.ark_id,
                "dcterms:title": run.research_question,
                "prov:used": f"https://sonderance.org/{ds.ark_id}",
                "sonderance:methodFamily": run.method_family,
                "sonderance:epistemicRung": run.epistemic_rung,
                "sonderance:specSha256": run.spec_sha256,
                "sonderance:canonicalSha256": run.canonical_sha256,
                "prov:generatedAtTime": _iso_utc(run.created_at),
            }
        )

    for fc in sorted(forecasts, key=lambda f: f.ark_id):
        ds = datasets_by_id[fc.dataset_id]
        graph.append(
            {
                "@id": f"https://sonderance.org/{fc.ark_id}",
                "@type": ["prov:Entity"],
                "dcterms:identifier": fc.ark_id,
                "dcterms:title": f"{fc.target_quantity} ({fc.geographic_scope})",
                "prov:wasDerivedFrom": f"https://sonderance.org/{ds.ark_id}",
                "sonderance:eligibilityGatePassed": fc.eligibility_gate_passed,
                "sonderance:failedGateCode": fc.failed_gate_code,
                "sonderance:preregistrationSha256": fc.preregistration_sha256,
                "prov:generatedAtTime": _iso_utc(fc.preregistered_at),
            }
        )

    return {
        "@context": [
            "https://www.w3.org/ns/anno.jsonld",
            {
                "prov": "http://www.w3.org/ns/prov#",
                "skos": "http://www.w3.org/2004/02/skos/core#",
                "skosxl": "http://www.w3.org/2008/05/skos-xl#",
                "dcterms": "http://purl.org/dc/terms#",
                "crm": "http://www.cidoc-crm.org/cidoc-crm/",
                "crminf": "http://www.cidoc-crm.org/crminf/",
                "sonderance": "https://sonderance.org/ns/v1#",
            },
        ],
        "dcterms:isVersionOf": "https://sonderance.org/",
        "sonderance:editionTag": edition_tag,
        "prov:generatedAtTime": _iso_utc(exported_at),
        "@graph": graph,
    }


def _build_ro_crate_metadata(
    *,
    edition_tag: str,
    title: str,
    exported_at: datetime,
    license_uri: str,
    sqlite_path: Path,
    sqlite_sha256: str,
    jsonld_path: Path,
    jsonld_sha256: str,
    dataset_files: list[tuple[StatisticalDataset, str, int, str]],
    viewer_files: list[StaticViewerAssetMeta] | None = None,
) -> dict[str, Any]:
    """Build valid RO-Crate 1.2 (`https://w3id.org/ro/crate/1.2/context`) metadata document."""
    has_part: list[dict[str, str]] = [
        {"@id": "archive.sqlite"},
        {"@id": "knowledge_graph.jsonld"},
    ]
    for vf in viewer_files or []:
        has_part.append({"@id": vf.relpath})
    for _, rel_path, _, _ in dataset_files:
        has_part.append({"@id": rel_path})

    license_uris: set[str] = {license_uri}
    for ds, _, _, _ in dataset_files:
        license_uris.add(ds.license_uri)

    graph: list[dict[str, Any]] = [
        {
            "@id": "ro-crate-metadata.json",
            "@type": "CreativeWork",
            "conformsTo": [
                {"@id": "https://w3id.org/ro/crate/1.2"},
                {"@id": LOC_SQLITE_FDD_URI},
            ],
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": title,
            "description": (
                "Self-contained 30-year preservation edition of Project Sonderance implementing "
                "UVic Endings Principles, Library of Congress Recommended Formats Statement "
                "(SQLite 3 fdd000461 + Zstandard Apache Parquet + LOUD JSON-LD 1.1 + offline "
                "zero-dependency HTML5 archival reader), and POSI v2.0 open infrastructure insurance."
            ),
            "version": edition_tag,
            "datePublished": _iso_utc(exported_at),
            "isAccessibleForFree": True,
            "license": {"@id": license_uri},
            "publisher": {"@id": "https://sonderance.org/#organization"},
            "hasPart": has_part,
        },
        {
            "@id": "https://sonderance.org/#organization",
            "@type": "Organization",
            "name": "Project Sonderance Public Historical Intelligence Infrastructure",
            "url": "https://sonderance.org/",
        },
        {
            "@id": "archive.sqlite",
            "@type": "File",
            "name": "Sonderance Preservation Relational Ledger (SQLite 3)",
            "encodingFormat": "application/vnd.sqlite3",
            "contentSize": str(sqlite_path.stat().st_size),
            "sha256": sqlite_sha256,
            "conformsTo": {"@id": LOC_SQLITE_FDD_URI},
            "license": {"@id": license_uri},
        },
        {
            "@id": "knowledge_graph.jsonld",
            "@type": "File",
            "name": "LOUD JSON-LD 1.1 Knowledge Graph (W3C PROV-O, Web Annotation, SKOS)",
            "encodingFormat": "application/ld+json",
            "contentSize": str(jsonld_path.stat().st_size),
            "sha256": jsonld_sha256,
            "license": {"@id": license_uri},
        },
    ]

    for vf in viewer_files or []:
        graph.append(
            {
                "@id": vf.relpath,
                "@type": "File",
                "name": vf.name,
                "encodingFormat": vf.encoding_format,
                "contentSize": str(vf.byte_size),
                "sha256": vf.sha256,
                "license": {"@id": license_uri},
            }
        )

    for ds, rel_path, byte_size, pq_sha in dataset_files:
        graph.append(
            {
                "@id": rel_path,
                "@type": ["File", "Dataset"],
                "identifier": ds.ark_id,
                "name": ds.title,
                "version": ds.version,
                "description": (
                    f"Unit: {ds.unit_of_analysis}; Universe: {ds.universe_definition}; "
                    f"Denominator: {ds.denominator_methodology}; Missingness: {ds.missingness_regime}"
                ),
                "encodingFormat": "application/vnd.apache.parquet",
                "contentSize": str(byte_size),
                "sha256": pq_sha,
                "temporalCoverage": ds.temporal_coverage_edtf,
                "spatialCoverage": ds.geographic_scope,
                "license": {"@id": ds.license_uri},
            }
        )

    for lic_uri in sorted(license_uris):
        graph.append(
            {
                "@id": lic_uri,
                "@type": "CreativeWork",
                "name": f"License ({lic_uri})",
            }
        )

    return {
        "@context": RO_CRATE_1_2_CONTEXT,
        "@graph": graph,
    }


# ---------------------------------------------------------------------------
# EXPORT & VERIFY PUBLIC ENTRYPOINTS
# ---------------------------------------------------------------------------


def export_archival_edition(
    session: Session,
    cas: ContentAddressedStore,
    edition_dir: Path,
    *,
    edition_tag: str | None = None,
    title: str | None = None,
    license_uri: str = DEFAULT_EDITION_LICENSE_URI,
    exported_at: datetime | None = None,
) -> ArchivalExportManifest:
    """Export a self-contained, 30-year Pet Rock Archival Edition into `edition_dir`."""
    settings = get_settings()
    resolved_tag = edition_tag or settings.edition_tag
    resolved_title = title or f"Sonderance Public Archival Edition {resolved_tag}"
    ts = exported_at or datetime.now(UTC)

    out_dir = Path(edition_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Target edition_dir {out_dir} already exists and is non-empty.")
    out_dir.mkdir(parents=True, exist_ok=True)
    datasets_dir = out_dir / "datasets"
    datasets_dir.mkdir(parents=True, exist_ok=True)

    # 1. Select publicly releasable, non-synthetic, non-tombstoned records
    all_sources = session.scalars(
        select(SourceArtifact).order_by(SourceArtifact.ark_id.asc())
    ).all()
    exported_sources: list[SourceArtifact] = []
    for src in all_sources:
        if src.is_synthetic or is_synthetic_uuid(src.id) or is_synthetic_uri(src.uri):
            continue
        if src.tombstoned_at is not None:
            continue
        if not _is_public_open_or_attribution(
            session,
            stewardship_communities=list(src.stewardship_communities_json or []),
            tk_bc_labels=list(src.tk_bc_labels_json or []),
            risk_tier=src.risk_tier,
            source_type=src.source_type,
            metadata_json=src.metadata_json,
        ):
            continue
        exported_sources.append(src)
    exported_source_ids = {s.id for s in exported_sources}
    sources_by_id = {s.id: s for s in exported_sources}

    all_spans = session.scalars(select(EvidenceSpan).order_by(EvidenceSpan.ark_id.asc())).all()
    exported_spans = [
        sp
        for sp in all_spans
        if sp.source_id in exported_source_ids and not is_synthetic_uuid(sp.id)
    ]
    exported_span_ids = {sp.id for sp in exported_spans}
    spans_by_id = {sp.id: sp for sp in exported_spans}

    all_entities = session.scalars(select(Entity).order_by(Entity.ark_id.asc())).all()
    exported_entities: list[Entity] = []
    for ent in all_entities:
        if ent.is_synthetic or is_synthetic_uuid(ent.id) or ent.tombstoned_at is not None:
            continue
        if ent.is_living_person:
            continue
        if not _is_public_open_or_attribution(
            session,
            stewardship_communities=list(ent.stewardship_communities_json or []),
            risk_tier=ent.risk_tier,
            is_living_private_person=ent.is_living_person,
        ):
            continue
        exported_entities.append(ent)
    exported_entity_ids = {e.id for e in exported_entities}
    entities_by_id = {e.id: e for e in exported_entities}

    exported_aliases = [
        al
        for al in session.scalars(select(EntityAlias).order_by(EntityAlias.id.asc())).all()
        if al.entity_id in exported_entity_ids and not is_synthetic_uuid(al.id)
    ]
    aliases_by_ent: dict[uuid.UUID, list[EntityAlias]] = {}
    for al in exported_aliases:
        aliases_by_ent.setdefault(al.entity_id, []).append(al)

    exported_identities = [
        ia
        for ia in session.scalars(
            select(IdentityAssertion).order_by(IdentityAssertion.id.asc())
        ).all()
        if ia.left_entity_id in exported_entity_ids
        and ia.right_entity_id in exported_entity_ids
        and not is_synthetic_uuid(ia.id)
    ]

    exported_places = [
        pl
        for pl in session.scalars(select(Place).order_by(Place.ark_id.asc())).all()
        if not is_synthetic_uuid(pl.id)
    ]
    exported_place_ids = {pl.id for pl in exported_places}
    places_by_id = {pl.id: pl for pl in exported_places}

    exported_place_locs = [
        loc
        for loc in session.scalars(select(PlaceLocation).order_by(PlaceLocation.id.asc())).all()
        if loc.place_id in exported_place_ids and not is_synthetic_uuid(loc.id)
    ]
    locs_by_place: dict[uuid.UUID, list[PlaceLocation]] = {}
    for loc in exported_place_locs:
        locs_by_place.setdefault(loc.place_id, []).append(loc)

    exported_place_rels = [
        pr
        for pr in session.scalars(select(PlaceRelation).order_by(PlaceRelation.id.asc())).all()
        if pr.child_place_id in exported_place_ids
        and pr.parent_place_id in exported_place_ids
        and not is_synthetic_uuid(pr.id)
    ]

    exported_concepts = [
        sc
        for sc in session.scalars(select(SkosConcept).order_by(SkosConcept.ark_id.asc())).all()
        if not is_synthetic_uuid(sc.id)
    ]

    # Assertions (PUBLISHED, non-synthetic, non-tombstoned, public stewardship, valid FKs)
    candidate_assertions = session.scalars(
        select(Assertion)
        .where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
        )
        .order_by(Assertion.ark_id.asc())
    ).all()

    exported_assertions: list[Assertion] = []
    exported_revisions: list[AssertionRevision] = []
    exported_ev_links: list[AssertionEvidenceLink] = []

    for asrt in candidate_assertions:
        if asrt.is_synthetic or is_synthetic_uuid(asrt.id):
            continue
        if asrt.current_revision_id is None:
            continue
        if asrt.subject_entity_id not in exported_entity_ids:
            continue
        if asrt.object_entity_id is not None and asrt.object_entity_id not in exported_entity_ids:
            continue
        if asrt.place_id is not None and asrt.place_id not in exported_place_ids:
            continue
        if not _is_public_open_or_attribution(
            session,
            stewardship_communities=list(asrt.stewardship_communities_json or []),
            risk_tier=asrt.risk_tier,
        ):
            continue

        revs = session.scalars(
            select(AssertionRevision)
            .where(AssertionRevision.assertion_id == asrt.id)
            .order_by(AssertionRevision.version_number.asc())
        ).all()
        clean_revs = [
            r
            for r in revs
            if not is_synthetic_uuid(r.id) and not r.summary_statement.startswith("[TOMBSTONED")
        ]
        if not any(r.id == asrt.current_revision_id for r in clean_revs):
            continue

        # Check evidence links on current revision: if source DB attached evidence links,
        # require at least one link to survive public/non-tombstoned filtering.
        cur_orig_links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == asrt.current_revision_id
            )
        ).all()
        cur_surviving = [
            lnk for lnk in cur_orig_links if lnk.evidence_span_id in exported_span_ids
        ]
        if cur_orig_links and not cur_surviving:
            continue

        exported_assertions.append(asrt)
        exported_revisions.extend(clean_revs)
        for r in clean_revs:
            r_links = session.scalars(
                select(AssertionEvidenceLink)
                .where(AssertionEvidenceLink.assertion_revision_id == r.id)
                .order_by(AssertionEvidenceLink.id.asc())
            ).all()
            for lnk in r_links:
                if lnk.evidence_span_id in exported_span_ids and not is_synthetic_uuid(lnk.id):
                    exported_ev_links.append(lnk)

    exported_assertion_ids = {a.id for a in exported_assertions}
    revisions_by_id = {r.id: r for r in exported_revisions}
    links_by_rev: dict[uuid.UUID, list[AssertionEvidenceLink]] = {}
    for lnk in exported_ev_links:
        links_by_rev.setdefault(lnk.assertion_revision_id, []).append(lnk)

    exported_hist_rels: list[HistoricalRelationship] = []
    for rel in session.scalars(
        select(HistoricalRelationship).order_by(HistoricalRelationship.ark_id.asc())
    ).all():
        if is_synthetic_uuid(rel.id):
            continue
        if (
            rel.from_entity_id not in exported_entity_ids
            or rel.to_entity_id not in exported_entity_ids
        ):
            continue
        if (
            rel.backing_assertion_id is not None
            and rel.backing_assertion_id not in exported_assertion_ids
        ):
            continue
        exported_hist_rels.append(rel)

    # Datasets + verified CAS Parquet copy
    exported_datasets: list[StatisticalDataset] = []
    dataset_files_meta: list[tuple[StatisticalDataset, str, int, str]] = []
    for ds in session.scalars(
        select(StatisticalDataset).order_by(StatisticalDataset.ark_id.asc())
    ).all():
        if ds.is_synthetic or is_synthetic_uuid(ds.id):
            continue
        src_pq = cas.parquet_path(ds.parquet_sha256)
        pq_name = _parquet_filename(ds)
        dst_pq = datasets_dir / pq_name
        shutil.copy2(src_pq, dst_pq)
        copied_sha = sha256_bytes(dst_pq.read_bytes())
        if copied_sha != ds.parquet_sha256:
            raise RuntimeError(f"Parquet copy SHA-256 mismatch for {ds.ark_id}")
        rel_pq_str = f"datasets/{pq_name}"
        exported_datasets.append(ds)
        dataset_files_meta.append((ds, rel_pq_str, dst_pq.stat().st_size, copied_sha))
    exported_dataset_ids = {d.id for d in exported_datasets}

    exported_runs = [
        r
        for r in session.scalars(select(AnalyticalRun).order_by(AnalyticalRun.ark_id.asc())).all()
        if r.dataset_id in exported_dataset_ids
        and not is_synthetic_uuid(r.id)
        and r.freshness_status != "INVALIDATED_RETRACTED"
    ]
    exported_run_ids = {r.id for r in exported_runs}

    exported_forecasts = [
        fc
        for fc in session.scalars(
            select(ForecastRegistration).order_by(ForecastRegistration.ark_id.asc())
        ).all()
        if fc.dataset_id in exported_dataset_ids
        and not is_synthetic_uuid(fc.id)
        and fc.freshness_status != "INVALIDATED_RETRACTED"
    ]
    exported_forecast_ids = {f.id for f in exported_forecasts}

    all_exported_uuid_strs = {
        *(str(i) for i in exported_source_ids),
        *(str(i) for i in exported_span_ids),
        *(str(i) for i in exported_entity_ids),
        *(str(i) for i in exported_place_ids),
        *(str(i) for i in exported_assertion_ids),
        *(str(i) for i in exported_dataset_ids),
        *(str(i) for i in exported_run_ids),
        *(str(i) for i in exported_forecast_ids),
    }

    exported_syntheses: list[SynthesisArtifact] = []
    for syn in session.scalars(
        select(SynthesisArtifact).order_by(SynthesisArtifact.ark_id.asc())
    ).all():
        if is_synthetic_uuid(syn.id) or syn.freshness_status == "INVALIDATED_RETRACTED":
            continue
        plan_refs = _collect_plan_uuids(syn.plan_payload_json)
        if plan_refs and not plan_refs.issubset(all_exported_uuid_strs):
            continue
        exported_syntheses.append(syn)

    exported_policies = [
        pol
        for pol in session.scalars(
            select(CommunityStewardshipPolicy).order_by(
                CommunityStewardshipPolicy.community_slug.asc()
            )
        ).all()
        if not is_synthetic_uuid(pol.id)
        and pol.access_level
        in {
            AccessRestrictionRank.PUBLIC_OPEN.name,
            AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED.name,
        }
    ]
    public_policy_slugs = {p.community_slug for p in exported_policies}

    restricted_policy_slugs = {
        pol.community_slug
        for pol in session.scalars(select(CommunityStewardshipPolicy)).all()
        if pol.access_level
        not in {
            AccessRestrictionRank.PUBLIC_OPEN.name,
            AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED.name,
        }
    }

    exported_narratives = [
        nl
        for nl in session.scalars(
            select(CommunityNarrativeLayer).order_by(CommunityNarrativeLayer.id.asc())
        ).all()
        if not is_synthetic_uuid(nl.id)
        and nl.target_entity_id in exported_entity_ids
        and (
            nl.community_slug in public_policy_slugs
            or nl.community_slug not in restricted_policy_slugs
        )
        and all(
            cid in {str(a_id) for a_id in exported_assertion_ids}
            for cid in (nl.citing_assertion_ids_json or [])
        )
    ]

    exported_r3_cases = [
        r3
        for r3 in session.scalars(
            select(R3ContemporaryCaseEnvelope).order_by(R3ContemporaryCaseEnvelope.id.asc())
        ).all()
        if not is_synthetic_uuid(r3.id)
        and r3.event_entity_id in exported_entity_ids
        and r3.private_living_persons_redacted is True
    ]

    exported_case_profiles = [
        cp
        for cp in session.scalars(
            select(CaseClassificationProfile).order_by(CaseClassificationProfile.ark_id.asc())
        ).all()
        if not cp.is_synthetic
        and not is_synthetic_uuid(cp.id)
        and cp.event_entity_id in exported_entity_ids
    ]

    exported_snapshots: list[PublicationSnapshot] = []
    exported_asrt_id_strs = {str(aid) for aid in exported_assertion_ids}
    for snap in session.scalars(
        select(PublicationSnapshot).order_by(PublicationSnapshot.ark_id.asc())
    ).all():
        if is_synthetic_uuid(snap.id):
            continue
        leaf_ids = {
            str(lf.get("assertion_id"))
            for lf in (snap.leaf_commitments_json or [])
            if isinstance(lf, dict)
        }
        if leaf_ids and not leaf_ids.issubset(exported_asrt_id_strs):
            continue
        exported_snapshots.append(snap)

    # 2. Populate clean staging SQLite DB and materialize single-file `archive.sqlite` via `VACUUM INTO`
    staging_engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(staging_engine)
    init_fts5_if_sqlite(staging_engine)
    StagingSession = build_session_factory(staging_engine)
    archive_sqlite_path = out_dir / "archive.sqlite"

    try:
        with StagingSession() as dst:
            for pol in exported_policies:
                dst.add(_clone_row(CommunityStewardshipPolicy, pol))
            for sc in exported_concepts:
                dst.add(_clone_row(SkosConcept, sc))
            for pl in exported_places:
                dst.add(_clone_row(Place, pl))
            dst.flush()

            for loc in exported_place_locs:
                dst.add(_clone_row(PlaceLocation, loc))
            for pr in exported_place_rels:
                dst.add(_clone_row(PlaceRelation, pr))

            # Insert root sources before derivative reprints so self-referential FK always holds
            roots_first = sorted(
                exported_sources,
                key=lambda s: (s.provenance_chain_root_id is not None, s.ark_id),
            )
            for src in roots_first:
                clean_root = (
                    src.provenance_chain_root_id
                    if src.provenance_chain_root_id in exported_source_ids
                    else None
                )
                dst.add(
                    _clone_row(
                        SourceArtifact,
                        src,
                        provenance_chain_root_id=clean_root,
                    )
                )
            dst.flush()

            for sp in exported_spans:
                dst.add(_clone_row(EvidenceSpan, sp))
                dst.execute(
                    text(
                        "INSERT INTO fts_knowledge_index "
                        "(doc_kind, object_id, ark_id, title_or_predicate, body_text) "
                        "VALUES (:kind, :oid, :ark, :title, :body)"
                    ),
                    {
                        "kind": "EVIDENCE_SPAN",
                        "oid": str(sp.id),
                        "ark": sp.ark_id,
                        "title": sources_by_id[sp.source_id].title,
                        "body": sp.exact_quote,
                    },
                )

            for ent in exported_entities:
                dst.add(_clone_row(Entity, ent))
            dst.flush()

            for al in exported_aliases:
                dst.add(_clone_row(EntityAlias, al))
            for ia in exported_identities:
                dst.add(_clone_row(IdentityAssertion, ia))

            for asrt in exported_assertions:
                dst.add(_clone_row(Assertion, asrt))
            dst.flush()

            for rev in exported_revisions:
                dst.add(_clone_row(AssertionRevision, rev))
                if any(a.current_revision_id == rev.id for a in exported_assertions):
                    dst.execute(
                        text(
                            "INSERT INTO fts_knowledge_index "
                            "(doc_kind, object_id, ark_id, title_or_predicate, body_text) "
                            "VALUES (:kind, :oid, :ark, :title, :body)"
                        ),
                        {
                            "kind": "ASSERTION_REVISION",
                            "oid": str(rev.id),
                            "ark": rev.ark_id,
                            "title": rev.valid_edtf,
                            "body": rev.summary_statement,
                        },
                    )
            dst.flush()

            for lnk in exported_ev_links:
                dst.add(_clone_row(AssertionEvidenceLink, lnk))

            for rel in exported_hist_rels:
                clean_competing = (
                    rel.competing_assertion_id
                    if rel.competing_assertion_id in exported_assertion_ids
                    else None
                )
                dst.add(
                    _clone_row(
                        HistoricalRelationship,
                        rel,
                        competing_assertion_id=clean_competing,
                    )
                )

            for nl in exported_narratives:
                dst.add(_clone_row(CommunityNarrativeLayer, nl))
            for r3 in exported_r3_cases:
                dst.add(_clone_row(R3ContemporaryCaseEnvelope, r3))
            for cp in exported_case_profiles:
                dst.add(_clone_row(CaseClassificationProfile, cp))

            for ds in exported_datasets:
                dst.add(
                    _clone_row(
                        StatisticalDataset,
                        ds,
                        parquet_cas_relpath=f"datasets/{_parquet_filename(ds)}",
                    )
                )
            dst.flush()

            for run in exported_runs:
                dst.add(_clone_row(AnalyticalRun, run))
            for fc in exported_forecasts:
                dst.add(_clone_row(ForecastRegistration, fc))
            for syn in exported_syntheses:
                dst.add(_clone_row(SynthesisArtifact, syn))
            for snap in exported_snapshots:
                dst.add(_clone_row(PublicationSnapshot, snap))

            # Mint deterministic edition snapshot if none exported yet and assertions exist
            if not exported_snapshots and exported_assertions:
                leaves_meta: list[dict[str, Any]] = []
                commitments: list[str] = []
                for asrt in sorted(exported_assertions, key=lambda a: str(a.id)):
                    if asrt.current_revision_id is None:
                        continue
                    rev = revisions_by_id[asrt.current_revision_id]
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
                        {"sibling_hash": s.sibling_hash, "position": s.position}
                        for s in proofs[idx]
                    ]
                det_id = uuid.uuid5(uuid.NAMESPACE_URL, f"sonderance:{resolved_tag}:{root_hex}")
                auto_snap = PublicationSnapshot(
                    id=det_id,
                    ark_id=mint_ark(
                        ArkObjectKind.SNAPSHOT,
                        f"{resolved_tag}-{root_hex[:8]}",
                        naan=settings.ark_naan,
                        shoulder=settings.ark_shoulder,
                    ),
                    edition_tag=resolved_tag,
                    title=resolved_title,
                    merkle_root_sha256=root_hex,
                    leaf_commitments_json=leaves_meta,
                    responsible_contributors_json=["Sonderance Archival Edition Builder"],
                    license_uri=license_uri,
                    published_at=ts,
                )
                dst.add(auto_snap)
                exported_snapshots.append(auto_snap)

            # Copy LineageNodes & LineageEdges strictly among exported objects
            valid_lineage_pairs: set[tuple[str, uuid.UUID]] = set()
            for s in exported_sources:
                valid_lineage_pairs.add(("SOURCE", s.id))
            for e in exported_entities:
                valid_lineage_pairs.add(("ENTITY", e.id))
            for a in exported_assertions:
                valid_lineage_pairs.add(("ASSERTION", a.id))
            for cp in exported_case_profiles:
                valid_lineage_pairs.add(("CASE_PROFILE", cp.id))
            for d in exported_datasets:
                valid_lineage_pairs.add(("DATASET", d.id))
            for run_item in exported_runs:
                valid_lineage_pairs.add(("ANALYTICAL_RUN", run_item.id))
            for f in exported_forecasts:
                valid_lineage_pairs.add(("FORECAST", f.id))
            for sy in exported_syntheses:
                valid_lineage_pairs.add(("SYNTHESIS", sy.id))

            exported_lnode_ids: set[uuid.UUID] = set()
            for lnode in session.scalars(select(LineageNode).order_by(LineageNode.id.asc())).all():
                if is_synthetic_uuid(lnode.id):
                    continue
                if lnode.freshness_status == "INVALIDATED_RETRACTED":
                    continue
                if (lnode.node_kind, lnode.object_id) in valid_lineage_pairs:
                    dst.add(_clone_row(LineageNode, lnode))
                    exported_lnode_ids.add(lnode.id)
            dst.flush()

            for ledge in session.scalars(select(LineageEdge).order_by(LineageEdge.id.asc())).all():
                if (
                    ledge.upstream_node_id in exported_lnode_ids
                    and ledge.downstream_node_id in exported_lnode_ids
                    and not is_synthetic_uuid(ledge.id)
                ):
                    dst.add(_clone_row(LineageEdge, ledge))

            dst.commit()

        # Materialize clean single-file SQLite 3 database using VACUUM INTO
        raw_conn = staging_engine.raw_connection()
        try:
            escaped_target = str(archive_sqlite_path.resolve()).replace("'", "''")
            raw_conn.execute(f"VACUUM INTO '{escaped_target}'")
        finally:
            raw_conn.close()
    finally:
        staging_engine.dispose()

    sqlite_sha = sha256_bytes(archive_sqlite_path.read_bytes())

    # 3. Write deterministic LOUD JSON-LD 1.1 `knowledge_graph.jsonld`
    jsonld_doc = _build_loud_knowledge_graph_jsonld(
        edition_tag=resolved_tag,
        exported_at=ts,
        concepts=exported_concepts,
        sources=exported_sources,
        spans=exported_spans,
        places=exported_places,
        place_locations=locs_by_place,
        entities=exported_entities,
        entity_aliases=aliases_by_ent,
        assertions=exported_assertions,
        revisions_by_id=revisions_by_id,
        evidence_links_by_rev=links_by_rev,
        spans_by_id=spans_by_id,
        sources_by_id=sources_by_id,
        entities_by_id=entities_by_id,
        places_by_id=places_by_id,
        datasets=exported_datasets,
        runs=exported_runs,
        forecasts=exported_forecasts,
    )
    jsonld_path = out_dir / "knowledge_graph.jsonld"
    jsonld_bytes = (
        json.dumps(jsonld_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    jsonld_path.write_bytes(jsonld_bytes)
    jsonld_sha = sha256_bytes(jsonld_bytes)

    # 3b. Bundle zero-server, 30-year offline static HTML5/CSS/ES2022 edition reader
    precomputed_core_digests: dict[str, str] = {
        "archive.sqlite": sqlite_sha,
        "knowledge_graph.jsonld": jsonld_sha,
    }
    for _ds, rel_pq_path, _pq_bytes, pq_sha in dataset_files_meta:
        precomputed_core_digests[rel_pq_path] = pq_sha

    viewer_assets = build_static_edition_viewer(
        edition_dir=out_dir,
        edition_tag=resolved_tag,
        title=resolved_title,
        exported_at_iso=_iso_utc(ts),
        license_uri=license_uri,
        loc_sqlite_fdd_uri=LOC_SQLITE_FDD_URI,
        ro_crate_context=RO_CRATE_1_2_CONTEXT,
        precomputed_digests=precomputed_core_digests,
    )

    # 4. Write RO-Crate 1.2 `ro-crate-metadata.json`
    rocrate_doc = _build_ro_crate_metadata(
        edition_tag=resolved_tag,
        title=resolved_title,
        exported_at=ts,
        license_uri=license_uri,
        sqlite_path=archive_sqlite_path,
        sqlite_sha256=sqlite_sha,
        jsonld_path=jsonld_path,
        jsonld_sha256=jsonld_sha,
        dataset_files=dataset_files_meta,
        viewer_files=viewer_assets,
    )
    rocrate_path = out_dir / "ro-crate-metadata.json"
    rocrate_bytes = (
        json.dumps(rocrate_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    rocrate_path.write_bytes(rocrate_bytes)

    # 5. Compute cryptographic `MANIFEST.sha256` across all files in `edition_dir`
    manifest_path = out_dir / "MANIFEST.sha256"
    file_digests: dict[str, str] = {}
    all_files = sorted(
        (p for p in out_dir.rglob("*") if p.is_file() and p != manifest_path),
        key=lambda p: p.relative_to(out_dir).as_posix(),
    )
    manifest_lines: list[str] = []
    for file_path in all_files:
        rel_posix = file_path.relative_to(out_dir).as_posix()
        digest = sha256_bytes(file_path.read_bytes())
        file_digests[rel_posix] = digest
        manifest_lines.append(f"{digest}  {rel_posix}")

    manifest_bytes = ("\n".join(manifest_lines) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = sha256_bytes(manifest_bytes)

    # Self-verify freshly exported edition before returning
    verify_archival_edition(out_dir, raise_on_error=True)

    return ArchivalExportManifest(
        edition_dir=str(out_dir.resolve()),
        edition_tag=resolved_tag,
        exported_at=ts,
        exported_source_count=len(exported_sources),
        exported_entity_count=len(exported_entities),
        exported_place_count=len(exported_places),
        exported_assertion_count=len(exported_assertions),
        exported_dataset_count=len(exported_datasets),
        exported_run_count=len(exported_runs),
        exported_forecast_count=len(exported_forecasts),
        exported_snapshot_count=len(exported_snapshots),
        manifest_sha256=manifest_sha,
        file_digests=file_digests,
    )


def verify_archival_edition(
    edition_dir: Path,
    *,
    raise_on_error: bool = True,
) -> ArchivalVerificationReport:
    """Verify 100% bit-level SHA-256 integrity, RO-Crate/JSON-LD/Static-Reader validity, and zero leakage."""
    root = Path(edition_dir)
    errors: list[str] = []
    computed_digests: dict[str, str] = {}
    assertion_count = 0
    dataset_count = 0

    if not root.exists() or not root.is_dir():
        report = ArchivalVerificationReport(
            is_valid=False,
            edition_dir=str(root),
            verified_file_count=0,
            exported_assertion_count=0,
            exported_dataset_count=0,
            file_digests={},
            errors=(f"Edition directory does not exist: {root}",),
        )
        if raise_on_error:
            raise ArchivalIntegrityError(report.errors[0], report=report)
        return report

    manifest_path = root / "MANIFEST.sha256"
    required_files = (
        "archive.sqlite",
        "knowledge_graph.jsonld",
        "ro-crate-metadata.json",
        *STATIC_VIEWER_REQUIRED_FILES,
    )
    for req in required_files:
        if not (root / req).is_file():
            errors.append(f"Missing mandatory archival file: {req}")

    manifest_entries: dict[str, str] = {}
    if not manifest_path.is_file():
        errors.append("Missing MANIFEST.sha256.")
    else:
        for line_no, raw_line in enumerate(
            manifest_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            stripped = raw_line.strip()
            if not stripped:
                continue
            parts = stripped.split("  ", 1)
            if len(parts) != 2 or len(parts[0]) != 64:
                errors.append(f"Malformed MANIFEST.sha256 entry on line {line_no}: {raw_line!r}")
                continue
            exp_sha, rel_p = parts[0], parts[1]
            if rel_p in manifest_entries:
                errors.append(f"Duplicate file path in MANIFEST.sha256: {rel_p}")
            manifest_entries[rel_p] = exp_sha

    actual_files = sorted(
        (p for p in root.rglob("*") if p.is_file() and p != manifest_path),
        key=lambda p: p.relative_to(root).as_posix(),
    )
    actual_rel_set = {p.relative_to(root).as_posix() for p in actual_files}
    manifest_rel_set = set(manifest_entries.keys())

    missing_on_disk = sorted(manifest_rel_set - actual_rel_set)
    for m in missing_on_disk:
        errors.append(f"File listed in MANIFEST.sha256 is missing on disk: {m}")

    unlisted_on_disk = sorted(actual_rel_set - manifest_rel_set)
    for u in unlisted_on_disk:
        errors.append(f"Unmanifested file present inside edition directory: {u}")

    for file_path in actual_files:
        rel_p = file_path.relative_to(root).as_posix()
        actual_sha = sha256_bytes(file_path.read_bytes())
        computed_digests[rel_p] = actual_sha
        expected_sha = manifest_entries.get(rel_p)
        if expected_sha is not None and actual_sha != expected_sha:
            errors.append(
                f"SHA-256 bit-level mismatch for {rel_p}: "
                f"expected {expected_sha}, computed {actual_sha}"
            )

    # Verify SQLite 3 database integrity, schema invariants, and zero synthetic/tombstone/embargo leakage
    sqlite_file = root / "archive.sqlite"
    if sqlite_file.is_file():
        try:
            uri = f"file:{sqlite_file.resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            try:
                cur = conn.cursor()
                integ = cur.execute("PRAGMA integrity_check").fetchone()
                if not integ or integ[0] != "ok":
                    errors.append(f"SQLite PRAGMA integrity_check failed: {integ}")

                fk_errs = cur.execute("PRAGMA foreign_key_check").fetchall()
                if fk_errs:
                    errors.append(f"SQLite PRAGMA foreign_key_check violations: {fk_errs}")

                assertion_count = int(
                    cur.execute("SELECT COUNT(*) FROM assertions").fetchone()[0]
                )
                dataset_count = int(
                    cur.execute("SELECT COUNT(*) FROM statistical_datasets").fetchone()[0]
                )

                # Synthetic leakage checks
                for tbl in (
                    "source_artifacts",
                    "entities",
                    "assertions",
                    "case_classification_profiles",
                    "statistical_datasets",
                ):
                    syn_cnt = int(
                        cur.execute(
                            f"SELECT COUNT(*) FROM {tbl} WHERE is_synthetic != 0"
                        ).fetchone()[0]
                    )
                    if syn_cnt > 0:
                        errors.append(
                            f"Synthetic leakage detected: {syn_cnt} row(s) with is_synthetic=1 in {tbl}."
                        )

                syn_uri_cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) FROM source_artifacts WHERE uri LIKE ?",
                        (f"{SYNTHETIC_URI_SCHEME}%",),
                    ).fetchone()[0]
                )
                if syn_uri_cnt > 0:
                    errors.append(
                        f"Synthetic URI leakage in source_artifacts: {syn_uri_cnt} row(s)."
                    )

                for tbl in (
                    "source_artifacts",
                    "evidence_spans",
                    "entities",
                    "assertions",
                    "assertion_revisions",
                    "case_classification_profiles",
                    "statistical_datasets",
                    "analytical_runs",
                    "forecast_registrations",
                    "synthesis_artifacts",
                    "publication_snapshots",
                ):
                    id_rows = cur.execute(f"SELECT id FROM {tbl}").fetchall()
                    for (raw_id,) in id_rows:
                        norm_hex = str(raw_id).replace("-", "").lower()
                        if norm_hex.startswith(SYNTHETIC_UUID_PREFIX_HEX.lower()):
                            errors.append(
                                f"Synthetic UUIDv8 prefix leaked in {tbl}: {raw_id}"
                            )

                # Tombstone & non-PUBLISHED leakage checks
                for tbl in ("source_artifacts", "entities", "assertions"):
                    tomb_cnt = int(
                        cur.execute(
                            f"SELECT COUNT(*) FROM {tbl} WHERE tombstoned_at IS NOT NULL"
                        ).fetchone()[0]
                    )
                    if tomb_cnt > 0:
                        errors.append(
                            f"Tombstoned record leakage in {tbl}: {tomb_cnt} row(s)."
                        )

                non_pub_cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) FROM assertions WHERE publication_state != ?",
                        (PublicationState.PUBLISHED.value,),
                    ).fetchone()[0]
                )
                if non_pub_cnt > 0:
                    errors.append(
                        f"Non-PUBLISHED assertion leakage in archive.sqlite: {non_pub_cnt} row(s)."
                    )

                redacted_rev_cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) FROM assertion_revisions "
                        "WHERE summary_statement LIKE '[TOMBSTONED%'"
                    ).fetchone()[0]
                )
                if redacted_rev_cnt > 0:
                    errors.append(
                        f"Tombstoned revision summary leaked in assertion_revisions: {redacted_rev_cnt}."
                    )

                living_cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) FROM entities WHERE is_living_person != 0"
                    ).fetchone()[0]
                )
                if living_cnt > 0:
                    errors.append(
                        f"Living private person PII leaked in entities: {living_cnt} row(s)."
                    )

                unredacted_r3_cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) FROM r3_contemporary_case_envelopes "
                        "WHERE private_living_persons_redacted = 0"
                    ).fetchone()[0]
                )
                if unredacted_r3_cnt > 0:
                    errors.append(
                        f"Unredacted R3 contemporary case envelope leaked: {unredacted_r3_cnt} row(s)."
                    )
                for (raw_r3_id,) in cur.execute(
                    "SELECT id FROM r3_contemporary_case_envelopes"
                ).fetchall():
                    if str(raw_r3_id).replace("-", "").lower().startswith(
                        SYNTHETIC_UUID_PREFIX_HEX.lower()
                    ):
                        errors.append(
                            f"Synthetic UUIDv8 prefix leaked in r3_contemporary_case_envelopes: {raw_r3_id}"
                        )

                # Sacred / Embargoed / Community-Gated leakage checks
                gated_pol_cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) FROM community_stewardship_policies "
                        "WHERE access_level IN ('COMMUNITY_STEWARD_GATED', 'EMBARGOED_OR_SACRED')"
                    ).fetchone()[0]
                )
                if gated_pol_cnt > 0:
                    errors.append(
                        f"Restricted community policy leaked in archive.sqlite: {gated_pol_cnt}."
                    )

                src_rows = cur.execute(
                    "SELECT ark_id, source_type, tk_bc_labels_json, metadata_json "
                    "FROM source_artifacts"
                ).fetchall()
                for ark_id, src_type, raw_tk, raw_meta in src_rows:
                    tk_list = json.loads(raw_tk) if isinstance(raw_tk, str) else (raw_tk or [])
                    meta_obj = json.loads(raw_meta) if isinstance(raw_meta, str) else (raw_meta or {})
                    if isinstance(meta_obj, dict) and meta_obj.get("embargoed") is True:
                        errors.append(f"Embargoed SourceArtifact leaked: {ark_id}")
                    if (
                        src_type not in PUBLIC_ACCOUNTABILITY_SOURCE_TYPES
                        and any(lbl in RESTRICTED_TK_LABELS for lbl in tk_list)
                    ):
                        errors.append(
                            f"Sacred/restricted TK label SourceArtifact leaked: {ark_id}"
                        )

                # Verify every exported StatisticalDataset matches its bundled Parquet frame
                ds_rows = cur.execute(
                    "SELECT ark_id, parquet_sha256, parquet_cas_relpath, row_count "
                    "FROM statistical_datasets"
                ).fetchall()
                for ds_ark, exp_pq_sha, rel_pq_path, exp_rows in ds_rows:
                    pq_file = root / str(rel_pq_path)
                    if not pq_file.is_file():
                        errors.append(
                            f"Dataset {ds_ark} Parquet file missing at {rel_pq_path}."
                        )
                        continue
                    disk_sha = sha256_bytes(pq_file.read_bytes())
                    if disk_sha != exp_pq_sha:
                        errors.append(
                            f"Dataset {ds_ark} Parquet SHA-256 mismatch: "
                            f"DB={exp_pq_sha}, file={disk_sha}"
                        )
                    pq_table = pq.read_table(pq_file)
                    if pq_table.num_rows != int(exp_rows):
                        errors.append(
                            f"Dataset {ds_ark} Parquet row_count mismatch: "
                            f"DB={exp_rows}, Parquet={pq_table.num_rows}"
                        )
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            errors.append(f"Corrupted SQLite database archive.sqlite: {exc}")

    # Verify LOUD JSON-LD 1.1 file
    jsonld_file = root / "knowledge_graph.jsonld"
    if jsonld_file.is_file():
        try:
            raw_jsonld_text = jsonld_file.read_text(encoding="utf-8")
            if SYNTHETIC_URI_SCHEME in raw_jsonld_text or SYNTHETIC_CANARY_TOKEN in raw_jsonld_text:
                errors.append("Synthetic token or URI leaked inside knowledge_graph.jsonld.")
            if "00000000-5359-" in raw_jsonld_text.lower() or "[tombstoned" in raw_jsonld_text.lower():
                errors.append("Synthetic UUID or tombstoned text leaked inside knowledge_graph.jsonld.")
            parsed_jsonld = json.loads(raw_jsonld_text)
            ctx = parsed_jsonld.get("@context")
            if not isinstance(ctx, list) or "https://www.w3.org/ns/anno.jsonld" not in ctx:
                errors.append("knowledge_graph.jsonld missing W3C Web Annotation @context.")
            if not isinstance(parsed_jsonld.get("@graph"), list):
                errors.append("knowledge_graph.jsonld missing @graph array.")
        except Exception as exc:
            errors.append(f"Invalid knowledge_graph.jsonld: {exc}")

    # Verify offline static HTML5/CSS/JS viewer assets (zero canary leakage & zero external CDN calls)
    for viewer_rel in STATIC_VIEWER_REQUIRED_FILES:
        v_path = root / viewer_rel
        if not v_path.is_file():
            continue
        try:
            v_text = v_path.read_text(encoding="utf-8")
            if SYNTHETIC_CANARY_TOKEN in v_text or SYNTHETIC_URI_SCHEME in v_text:
                errors.append(f"Synthetic canary token or URI leaked inside {viewer_rel}.")
            if "00000000-5359-" in v_text.lower():
                errors.append(f"Synthetic UUIDv8 prefix leaked inside {viewer_rel}.")
            if viewer_rel in ("index.html", "viewer/styles.css"):
                lower_v = v_text.lower()
                for forbidden_ext in (
                    "fonts.googleapis.com",
                    "cdn.jsdelivr.net",
                    "unpkg.com",
                    "cdnjs.cloudflare.com",
                    "@import url(\"http",
                    "@import url('http",
                    "<script src=\"http",
                    "<link rel=\"stylesheet\" href=\"http",
                ):
                    if forbidden_ext in lower_v:
                        errors.append(
                            f"External network/CDN dependency forbidden in offline {viewer_rel}: {forbidden_ext}"
                        )
            if viewer_rel == "viewer/edition_data.js":
                if "[tombstoned" in v_text.lower():
                    errors.append("Tombstoned text leaked inside viewer/edition_data.js.")
                prefix = "window.__SONDERANCE_ARCHIVAL_EDITION__ = "
                if not v_text.startswith(prefix) or not v_text.rstrip().endswith(";"):
                    errors.append(
                        "viewer/edition_data.js must assign window.__SONDERANCE_ARCHIVAL_EDITION__ = ...;"
                    )
                else:
                    raw_payload_str = v_text[len(prefix) :].rstrip()[:-1]
                    parsed_ed = json.loads(raw_payload_str)
                    for fc_obj in parsed_ed.get("forecasts", []):
                        if isinstance(fc_obj, dict) and fc_obj.get("forbid_central_point_line") is not True:
                            errors.append(
                                "viewer/edition_data.js forecast record missing forbid_central_point_line=true."
                            )
                    for run_obj in parsed_ed.get("analytical_runs", []):
                        if isinstance(run_obj, dict):
                            cs = run_obj.get("chart_spec")
                            if (
                                isinstance(cs, dict)
                                and cs.get("kind") in ("manski_bounds", "honest_did")
                                and cs.get("forbid_central_point_line") is not True
                            ):
                                errors.append(
                                    "viewer/edition_data.js partial-ID analytical run missing forbid_central_point_line=true."
                                )
        except Exception as exc:
            errors.append(f"Invalid static viewer asset {viewer_rel}: {exc}")

    # Verify RO-Crate 1.2 metadata manifest
    rocrate_file = root / "ro-crate-metadata.json"
    if rocrate_file.is_file():
        try:
            parsed_crate = json.loads(rocrate_file.read_text(encoding="utf-8"))
            if parsed_crate.get("@context") != RO_CRATE_1_2_CONTEXT:
                errors.append(
                    f"ro-crate-metadata.json @context must be {RO_CRATE_1_2_CONTEXT!r}, "
                    f"got {parsed_crate.get('@context')!r}."
                )
            crate_graph = parsed_crate.get("@graph")
            if not isinstance(crate_graph, list):
                errors.append("ro-crate-metadata.json @graph must be a list.")
            else:
                by_id = {
                    item.get("@id"): item
                    for item in crate_graph
                    if isinstance(item, dict) and isinstance(item.get("@id"), str)
                }
                if "ro-crate-metadata.json" not in by_id:
                    errors.append("ro-crate-metadata.json missing self descriptor entity.")
                if "./" not in by_id:
                    errors.append("ro-crate-metadata.json missing './' root Dataset entity.")
                else:
                    root_has_part = {
                        p.get("@id")
                        for p in (by_id["./"].get("hasPart") or [])
                        if isinstance(p, dict) and isinstance(p.get("@id"), str)
                    }
                    for req_viewer_file in STATIC_VIEWER_REQUIRED_FILES:
                        if req_viewer_file not in root_has_part:
                            errors.append(
                                f"ro-crate-metadata.json './' hasPart missing {req_viewer_file}."
                            )
                        if req_viewer_file not in by_id:
                            errors.append(
                                f"ro-crate-metadata.json @graph missing File entry for {req_viewer_file}."
                            )
                for entity_id, entity_obj in by_id.items():
                    recorded_sha = entity_obj.get("sha256")
                    if (
                        isinstance(recorded_sha, str)
                        and entity_id in computed_digests
                        and recorded_sha != computed_digests[entity_id]
                    ):
                        errors.append(
                            f"RO-Crate sha256 mismatch for {entity_id}: "
                            f"crate={recorded_sha}, disk={computed_digests[entity_id]}"
                        )
        except Exception as exc:
            errors.append(f"Invalid ro-crate-metadata.json: {exc}")

    report = ArchivalVerificationReport(
        is_valid=len(errors) == 0,
        edition_dir=str(root.resolve()),
        verified_file_count=len(computed_digests),
        exported_assertion_count=assertion_count,
        exported_dataset_count=dataset_count,
        file_digests=computed_digests,
        errors=tuple(errors),
    )
    if errors and raise_on_error:
        raise ArchivalIntegrityError(
            f"Archival edition verification failed ({len(errors)} error(s)): {'; '.join(errors)}",
            report=report,
        )
    return report
