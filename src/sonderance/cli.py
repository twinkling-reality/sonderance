"""Command-line entrypoints for Sonderance API, DurableJob worker, contract exporter, eval, and archival export."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import uvicorn

from sonderance.api.contract_export import run_contract_cli
from sonderance.config import get_settings
from sonderance.discovery.search import sync_fts5_knowledge_index
from sonderance.evaluation import run_sonderance_eval_suite
from sonderance.ingestion import (
    BatchCollectionManifest,
    execute_batch_manifest,
    harvest_loc_archival_search,
    harvest_nara_catalog_search,
    harvest_us_census_decennial_state_denominators,
    harvest_wikidata_entities,
    list_bundled_manifests,
    load_bundled_manifest,
    load_foundational_public_domain_corpus,
    load_manifest_file,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import (
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
    init_postgres_search_if_postgresql,
)
from sonderance.understanding import export_archival_edition, verify_archival_edition
from sonderance.worker import run_worker_cli


def run_api() -> None:
    """Start the Sonderance FastAPI v1 server."""
    parser = argparse.ArgumentParser(description="Run Sonderance FastAPI v1 server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument(
        "--seed-curated",
        action="store_true",
        help="Idempotently seed the verified Public Domain historical corpus at startup",
    )
    parser.add_argument(
        "--seed-bundled-manifests",
        action="store_true",
        help="Idempotently execute all bundled YAML collection manifests and sync FTS5 at startup",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.seed_curated or args.seed_bundled_manifests:
        engine = build_engine(settings.database_url)
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
        init_postgres_search_if_postgresql(engine)
        session_factory = build_session_factory(engine)
        cas = ContentAddressedStore(settings.cas_dir)
        with session_factory() as session:
            if args.seed_curated:
                load_foundational_public_domain_corpus(session, cas)
            if args.seed_bundled_manifests:
                for m_path in list_bundled_manifests():
                    execute_batch_manifest(
                        session,
                        cas,
                        load_manifest_file(m_path),
                        resume=True,
                        allow_synthetic=settings.allow_synthetic_records,
                    )
                sync_fts5_knowledge_index(session)
            session.commit()

    uvicorn.run("sonderance.api.app:create_app", factory=True, host=args.host, port=args.port)


def run_worker() -> None:
    """Start the Sonderance DurableJob background worker."""
    raise SystemExit(run_worker_cli())


def run_contracts() -> None:
    """Export or verify OpenAPI 3.1, UnderstandingPlan v1 JSON Schema, and TypeScript types."""
    run_contract_cli()


def run_ingest() -> None:
    """List or execute declarative YAML/JSON batch archival & spatial crosswalk manifests."""
    parser = argparse.ArgumentParser(
        description="Execute or inspect declarative Sonderance batch collection manifests"
    )
    parser.add_argument(
        "--list-bundled",
        action="store_true",
        help="List all bundled verifiable Public Domain YAML manifests and exit",
    )
    parser.add_argument(
        "--bundled",
        default=None,
        help="Slug/filename of a bundled manifest to ingest, or 'all' to ingest all bundled manifests",
    )
    parser.add_argument(
        "--manifest-file",
        type=Path,
        default=None,
        help="Filesystem path to a custom YAML/JSON batch collection manifest",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate manifest, security gates, and offsets without committing mutations",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Re-evaluate manifest items without skipping prior checkpoints",
    )
    args = parser.parse_args()

    if args.list_bundled:
        catalog = []
        for m_path in list_bundled_manifests():
            spec = load_manifest_file(m_path)
            catalog.append(
                {
                    "filename": m_path.name,
                    "manifest_slug": spec.manifest_slug,
                    "manifest_version": spec.manifest_version,
                    "title": spec.title,
                    "sources_count": len(spec.sources),
                    "assertions_count": len(spec.assertions),
                    "spatial_crosswalks_count": len(spec.spatial_crosswalks),
                    "case_profiles_count": len(spec.case_profiles),
                    "r3_case_envelopes_count": len(spec.r3_case_envelopes),
                    "statistical_datasets_count": len(spec.statistical_datasets),
                }
            )
        print(json.dumps({"bundled_manifests": catalog, "count": len(catalog)}, indent=2))
        return

    if not args.bundled and args.manifest_file is None:
        parser.error("Provide --list-bundled, --bundled <slug|all>, or --manifest-file <path>.")

    manifests_to_run: list[BatchCollectionManifest] = []
    if args.bundled:
        if args.bundled.strip().lower() == "all":
            manifests_to_run.extend(load_manifest_file(p) for p in list_bundled_manifests())
        else:
            manifests_to_run.append(load_bundled_manifest(args.bundled))
    if args.manifest_file is not None:
        manifests_to_run.append(load_manifest_file(args.manifest_file))

    settings = get_settings()
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    init_postgres_search_if_postgresql(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(settings.cas_dir)

    reports_out = []
    with session_factory() as session:
        for mf in manifests_to_run:
            rep = execute_batch_manifest(
                session,
                cas,
                mf,
                resume=not args.no_resume,
                dry_run=args.dry_run,
                allow_synthetic=settings.allow_synthetic_records,
            )
            reports_out.append(
                {
                    "manifest_slug": rep.manifest_slug,
                    "manifest_version": rep.manifest_version,
                    "manifest_sha256": rep.manifest_sha256,
                    "dry_run": rep.dry_run,
                    "total_items": rep.total_items,
                    "ingested_count": rep.ingested_count,
                    "skipped_idempotent_count": rep.skipped_idempotent_count,
                    "quarantined_count": rep.quarantined_count,
                    "counts_by_kind": rep.counts_by_kind,
                }
            )
        if not args.dry_run:
            sync_fts5_knowledge_index(session)
            session.commit()
        else:
            session.rollback()

    print(json.dumps({"executed_manifests": reports_out, "count": len(reports_out)}, indent=2))


def run_harvest() -> None:
    """Execute governed open-data harvests against U.S. Census, LoC, NARA, or Wikidata."""
    parser = argparse.ArgumentParser(
        description="Harvest verified open-data records with SHA-256 provenance receipts"
    )
    parser.add_argument(
        "--source",
        choices=["census-state-denominators", "loc", "nara", "wikidata"],
        required=True,
        help="Open-data upstream source system to harvest",
    )
    parser.add_argument(
        "--years",
        default="2010,2020",
        help="Comma-separated decennial Census years for census-state-denominators (default: 2010,2020)",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Search query string for Library of Congress (loc) or NARA Catalog (nara)",
    )
    parser.add_argument(
        "--qids",
        default=None,
        help="Comma-separated Wikidata QIDs (e.g. Q1073812,Q8031850) for wikidata",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=5,
        help="Maximum items to harvest for loc or nara (default: 5)",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write harvested rows and SHA-256 receipts JSON",
    )
    args = parser.parse_args()

    rows: list[dict[str, object]]
    receipts_out: list[dict[str, object]]
    if args.source == "census-state-denominators":
        try:
            parsed_years = [int(y.strip()) for y in str(args.years).split(",") if y.strip()]
        except ValueError as exc:
            parser.error(f"Invalid --years integer list {args.years!r}: {exc}")
        if not parsed_years:
            parser.error("--years must specify at least one decennial Census year (2010,2020).")
        c_rows, c_receipts = harvest_us_census_decennial_state_denominators(years=parsed_years)
        rows = list(c_rows)
        receipts_out = [r.to_dict() for r in c_receipts]
    elif args.source == "loc":
        if not args.query or not str(args.query).strip():
            parser.error("--query is required when --source=loc.")
        l_rows, l_receipt = harvest_loc_archival_search(
            query=str(args.query),
            max_items=args.max_items,
        )
        rows = list(l_rows)
        receipts_out = [l_receipt.to_dict()]
    elif args.source == "nara":
        if not args.query or not str(args.query).strip():
            parser.error("--query is required when --source=nara.")
        n_rows, n_receipt = harvest_nara_catalog_search(
            query=str(args.query),
            max_items=args.max_items,
        )
        rows = list(n_rows)
        receipts_out = [n_receipt.to_dict()]
    else:
        if not args.qids or not str(args.qids).strip():
            parser.error("--qids is required when --source=wikidata.")
        parsed_qids = [q.strip() for q in str(args.qids).split(",") if q.strip()]
        if not parsed_qids:
            parser.error("--qids must specify at least one Wikidata QID.")
        w_rows, w_receipt = harvest_wikidata_entities(qids=parsed_qids)
        rows = list(w_rows)
        receipts_out = [w_receipt.to_dict()]

    payload = {
        "source": args.source,
        "count": len(rows),
        "rows": rows,
        "receipts": receipts_out,
    }
    rendered = json.dumps(payload, indent=2)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def run_eval() -> None:
    """Execute the Sonderance-Eval benchmark suite and print structured JSON results."""
    results = run_sonderance_eval_suite()
    print(json.dumps(results, indent=2))


def run_export() -> None:
    """Export and cryptographically verify a 30-Year 'Pet Rock' Archival Edition."""
    parser = argparse.ArgumentParser(description="Export Sonderance Archival Edition")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("./artifacts_out/edition"),
        help="Target directory for the self-contained archival edition",
    )
    parser.add_argument(
        "--edition-tag",
        default=None,
        help="Edition version tag (defaults to SONDERANCE_EDITION_TAG)",
    )
    args = parser.parse_args()

    settings = get_settings()
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    init_postgres_search_if_postgresql(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(settings.cas_dir)

    with session_factory() as session:
        manifest = export_archival_edition(
            session,
            cas,
            args.output_dir,
            edition_tag=args.edition_tag or settings.edition_tag,
        )
    report = verify_archival_edition(args.output_dir)
    print(
        json.dumps(
            {
                "edition_tag": manifest.edition_tag,
                "output_dir": str(args.output_dir),
                "verified": report.is_valid,
                "verified_file_count": report.verified_file_count,
                "assertion_count": report.exported_assertion_count,
                "dataset_count": report.exported_dataset_count,
            },
            indent=2,
        )
    )
