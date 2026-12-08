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
    args = parser.parse_args()

    settings = get_settings()
    if args.seed_curated:
        engine = build_engine(settings.database_url)
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
        init_postgres_search_if_postgresql(engine)
        session_factory = build_session_factory(engine)
        cas = ContentAddressedStore(settings.cas_dir)
        with session_factory() as session:
            load_foundational_public_domain_corpus(session, cas)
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
