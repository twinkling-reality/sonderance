"""Command-line entrypoints for Sonderance API, DurableJob worker, contract exporter, eval, and archival export."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import uvicorn

from sonderance.api.contract_export import run_contract_cli
from sonderance.config import get_settings
from sonderance.discovery import (
    materialize_cross_community_hypotheses,
    sync_fts5_knowledge_index,
)
from sonderance.dynamics import materialize_catalog_analytical_runs
from sonderance.evaluation import run_sonderance_eval_suite
from sonderance.ingestion import (
    BatchCollectionManifest,
    execute_batch_manifest,
    harvest_caselaw_access_project_opinions,
    harvest_federal_register_documents,
    harvest_loc_archival_search,
    harvest_nara_catalog_search,
    harvest_ny_state_and_nyc_hate_crimes,
    harvest_us_census_decennial_county_denominators,
    harvest_us_census_decennial_state_denominators,
    harvest_wikidata_entities,
    list_bundled_manifests,
    load_bundled_manifest,
    load_foundational_public_domain_corpus,
    load_manifest_file,
    write_parquet_sidecar,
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
        help="Idempotently execute all bundled YAML manifests, catalog analytical runs, cross-community hypotheses, and FTS5 sync at startup",
    )
    parser.add_argument(
        "--seed-full-catalog",
        action="store_true",
        help="Idempotently seed the curated corpus + all 11 bundled manifests + catalog analyses/forecasts + cross-community hypotheses + FTS5 + verified Merkle snapshot in offline mode",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.seed_curated or args.seed_bundled_manifests or args.seed_full_catalog:
        engine = build_engine(settings.database_url)
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
        init_postgres_search_if_postgresql(engine)
        session_factory = build_session_factory(engine)
        cas = ContentAddressedStore(settings.cas_dir)
        with session_factory() as session:
            if args.seed_full_catalog:
                from sonderance.ingestion.full_catalog import seed_full_catalog

                seed_full_catalog(session, cas, settings=settings)
            else:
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
                    materialize_catalog_analytical_runs(session, cas)
                    materialize_cross_community_hypotheses(session)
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
        "--seed-full-catalog",
        action="store_true",
        help="Idempotently execute curated corpus + all 11 bundled manifests + catalog analyses/hypotheses + verified Merkle snapshot in offline mode",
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

    if args.seed_full_catalog:
        from sonderance.ingestion.full_catalog import seed_full_catalog

        settings = get_settings()
        engine = build_engine(settings.database_url)
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
        init_postgres_search_if_postgresql(engine)
        session_factory = build_session_factory(engine)
        cas = ContentAddressedStore(settings.cas_dir)
        with session_factory() as session:
            full_rep = seed_full_catalog(session, cas, settings=settings)
            session.commit()
        print(json.dumps(full_rep.to_dict(), indent=2))
        return

    if not args.bundled and args.manifest_file is None:
        parser.error(
            "Provide --list-bundled, --seed-full-catalog, --bundled <slug|all>, or --manifest-file <path>."
        )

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
    """Execute governed open-data harvests against federal, state, municipal, judicial, or Wikidata APIs."""
    parser = argparse.ArgumentParser(
        description="Harvest verified open-data records with SHA-256 provenance receipts"
    )
    parser.add_argument(
        "--source",
        choices=[
            "census-state-denominators",
            "census-county-denominators",
            "ny-hate-crimes",
            "caselaw-cap",
            "federal-register",
            "loc",
            "nara",
            "wikidata",
        ],
        required=True,
        help="Open-data upstream source system to harvest",
    )
    parser.add_argument(
        "--years",
        default="2010,2020",
        help="Comma-separated decennial Census years for Census harvests (default: 2010,2020)",
    )
    parser.add_argument(
        "--state-fips",
        default=None,
        help="Optional comma-separated 2-digit state FIPS filter for census-county-denominators (e.g. 06,36)",
    )
    parser.add_argument(
        "--case-paths",
        default=None,
        help="Comma-separated Caselaw Access Project relative JSON paths for caselaw-cap (e.g. us/334/cases/0410-01.json)",
    )
    parser.add_argument(
        "--document-numbers",
        default=None,
        help="Comma-separated Federal Register document numbers for federal-register (e.g. 2024-06469,2022-12063)",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Search query string for Library of Congress (loc), NARA Catalog (nara), or Federal Register (federal-register)",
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
        help="Maximum items to harvest for loc, nara, or federal-register query mode (default: 5)",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write harvested rows and SHA-256 receipts JSON",
    )
    parser.add_argument(
        "--output-parquet",
        type=Path,
        default=None,
        help="Optional path to write a content-hashed Zstd Parquet sidecar for tabular harvests",
    )
    args = parser.parse_args()

    rows: list[dict[str, object]]
    receipts_out: list[dict[str, object]]
    extra_payload: dict[str, object] = {}

    if args.source in ("census-state-denominators", "census-county-denominators"):
        try:
            parsed_years = [int(y.strip()) for y in str(args.years).split(",") if y.strip()]
        except ValueError as exc:
            parser.error(f"Invalid --years integer list {args.years!r}: {exc}")
        if not parsed_years:
            parser.error("--years must specify at least one decennial Census year (2010,2020).")
        if args.source == "census-state-denominators":
            c_rows, c_receipts = harvest_us_census_decennial_state_denominators(years=parsed_years)
        else:
            parsed_states = (
                [s.strip() for s in str(args.state_fips).split(",") if s.strip()]
                if args.state_fips
                else None
            )
            c_rows, c_receipts = harvest_us_census_decennial_county_denominators(
                years=parsed_years,
                state_fips=parsed_states,
            )
        rows = list(c_rows)
        receipts_out = [r.to_dict() for r in c_receipts]
    elif args.source == "ny-hate-crimes":
        dcjs_rows, nyc_rows, ny_receipts = harvest_ny_state_and_nyc_hate_crimes()
        rows = list(dcjs_rows)
        extra_payload["nyc_nypd_count"] = len(nyc_rows)
        extra_payload["nyc_nypd_rows"] = list(nyc_rows)
        receipts_out = [r.to_dict() for r in ny_receipts]
    elif args.source == "caselaw-cap":
        if not args.case_paths or not str(args.case_paths).strip():
            parser.error("--case-paths is required when --source=caselaw-cap.")
        parsed_paths = [p.strip() for p in str(args.case_paths).split(",") if p.strip()]
        if not parsed_paths:
            parser.error("--case-paths must specify at least one relative CAP JSON path.")
        cap_rows, cap_receipts = harvest_caselaw_access_project_opinions(case_paths=parsed_paths)
        rows = list(cap_rows)
        receipts_out = [r.to_dict() for r in cap_receipts]
    elif args.source == "federal-register":
        parsed_docs = (
            [d.strip() for d in str(args.document_numbers).split(",") if d.strip()]
            if args.document_numbers
            else None
        )
        if not parsed_docs and (not args.query or not str(args.query).strip()):
            parser.error("--document-numbers or --query is required when --source=federal-register.")
        fr_rows, fr_receipts = harvest_federal_register_documents(
            document_numbers=parsed_docs,
            query=str(args.query) if args.query else None,
            per_page=args.max_items,
        )
        rows = list(fr_rows)
        receipts_out = [r.to_dict() for r in fr_receipts]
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

    parquet_meta: dict[str, str] | None = None
    if args.output_parquet is not None and rows:
        pq_path, pq_sha = write_parquet_sidecar(rows, args.output_parquet)
        parquet_meta = {"path": str(pq_path), "sha256": pq_sha}

    payload: dict[str, object] = {
        "source": args.source,
        "count": len(rows),
        "rows": rows,
        **extra_payload,
        "receipts": receipts_out,
    }
    if parquet_meta is not None:
        payload["parquet_sidecar"] = parquet_meta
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


def run_backup() -> None:
    """Create, cryptographically verify, or atomically restore a database + CAS backup bundle."""
    from sonderance.ops import (
        BackupIntegrityError,
        create_verified_backup,
        restore_verified_backup,
        restore_verified_postgresql_backup,
        verify_backup_bundle,
    )

    parser = argparse.ArgumentParser(
        description="Create, verify, or restore cryptographically verified Sonderance backups"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser(
        "create",
        help="Create and immediately verify a crash-consistent database + CAS backup bundle",
    )
    p_create.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Empty or new destination directory for the verified backup bundle",
    )
    p_create.add_argument(
        "--edition-tag",
        default=None,
        help="Edition tag to record in backup_manifest.json (defaults to SONDERANCE_EDITION_TAG)",
    )

    p_verify = sub.add_parser(
        "verify",
        help="Verify cryptographic manifest, database dump, and CAS archive integrity",
    )
    p_verify.add_argument(
        "--backup-dir",
        type=Path,
        required=True,
        help="Path to the backup bundle directory containing backup_manifest.json",
    )

    p_restore = sub.add_parser(
        "restore",
        help="Verify and atomically restore a SQLite or PostgreSQL + CAS backup bundle",
    )
    p_restore.add_argument(
        "--backup-dir",
        type=Path,
        required=True,
        help="Path to the verified backup bundle directory",
    )
    target_group = p_restore.add_mutually_exclusive_group(required=True)
    target_group.add_argument(
        "--target-sqlite",
        type=Path,
        default=None,
        help="Target SQLite database path to restore into",
    )
    target_group.add_argument(
        "--target-database-url",
        type=str,
        default=None,
        help="Target PostgreSQL SQLAlchemy/libpq database URL to restore into via pg_restore",
    )
    p_restore.add_argument(
        "--target-cas",
        type=Path,
        required=True,
        help="Target CAS root directory to restore blobs into",
    )
    p_restore.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting an existing target SQLite database file",
    )

    args = parser.parse_args()

    if args.command == "create":
        settings = get_settings()
        manifest = create_verified_backup(
            database_url=settings.database_url,
            cas_dir=settings.cas_dir,
            output_dir=args.output_dir,
            edition_tag=args.edition_tag or settings.edition_tag,
        )
        verification = verify_backup_bundle(args.output_dir)
        print(
            json.dumps(
                {
                    "manifest": manifest.model_dump(mode="json"),
                    "verification": verification.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        if not verification.is_valid:
            raise SystemExit(1)
        return

    if args.command == "verify":
        verification = verify_backup_bundle(args.backup_dir)
        print(json.dumps(verification.model_dump(mode="json"), indent=2))
        if not verification.is_valid:
            raise SystemExit(1)
        return

    try:
        if args.target_database_url:
            restore_report = restore_verified_postgresql_backup(
                args.backup_dir,
                target_database_url=args.target_database_url,
                target_cas_dir=args.target_cas,
            )
        else:
            restore_report = restore_verified_backup(
                args.backup_dir,
                target_sqlite_path=args.target_sqlite,
                target_cas_dir=args.target_cas,
                overwrite=bool(args.overwrite),
            )
    except BackupIntegrityError as exc:
        print(
            json.dumps(
                {
                    "restored": False,
                    "error": str(exc),
                    "verification": (
                        exc.report.model_dump(mode="json") if exc.report is not None else None
                    ),
                },
                indent=2,
            )
        )
        raise SystemExit(1) from exc

    print(
        json.dumps(
            {
                "restored": True,
                "report": restore_report.model_dump(mode="json"),
            },
            indent=2,
        )
    )
