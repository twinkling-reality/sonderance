"""Cryptographically verified database + Content-Addressed Store (CAS) backup and restore engine.

Provides zero-external-dependency disaster recovery primitives:
- Crash-consistent online SQLite backup (`sqlite3.Connection.backup`) capturing active WAL state.
- PostgreSQL backup via `pg_dump --format=custom` with automatic deterministic portable JSONL
  reflection fallback when `pg_dump` is unavailable or fails.
- Deterministic, metadata-normalized `cas_blobs.tar.gz` archiving with per-blob SHA-256 and
  content-addressed filename verification.
- Self-verifying `BackupManifest` (`sonderance.backup.v1`) guarded by RFC 8785 JCS SHA-256.
- Defense-in-depth tar-slip traversal, symlink/hardlink rejection, and atomic restore verification.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import uuid
import zlib
from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import MetaData, create_engine, func, select
from sqlalchemy.engine import make_url

from sonderance.kernel.ids import canonical_sha256

BACKUP_MANIFEST_FILENAME = "backup_manifest.json"
DEFAULT_CAS_ARCHIVE_FILENAME = "cas_blobs.tar.gz"
SQLITE_DUMP_FILENAME = "database.sqlite"
PG_DUMP_CUSTOM_FILENAME = "database.pgdump"
PORTABLE_JSON_SNAPSHOT_FILENAME = "database_snapshot.jsonl.gz"

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_STREAM_CHUNK_BYTES = 65_536


class BackupIntegrityError(RuntimeError):
    """Raised when a backup bundle fails cryptographic integrity, path-safety, or restore checks."""

    def __init__(
        self,
        message: str,
        *,
        report: BackupVerificationReport | None = None,
    ) -> None:
        super().__init__(message)
        self.report = report


class BackupManifest(BaseModel):
    """Cryptographically self-verifying manifest for a Sonderance database + CAS backup bundle."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["sonderance.backup.v1"] = "sonderance.backup.v1"
    created_at_iso: str
    edition_tag: str
    database_dialect: str
    dump_format: str
    database_dump_filename: str
    database_dump_sha256: str
    cas_archive_filename: str = DEFAULT_CAS_ARCHIVE_FILENAME
    cas_archive_sha256: str
    cas_blob_count: int
    cas_blob_sha256s: dict[str, str]
    table_row_counts: dict[str, int]
    manifest_payload_sha256: str


class BackupVerificationReport(BaseModel):
    """Structured integrity audit report returned by `verify_backup_bundle`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_valid: bool
    backup_dir: str
    verified_files: int
    verified_cas_blobs: int
    errors: tuple[str, ...] = ()


class BackupRestoreReport(BaseModel):
    """Structured summary returned after atomic verified restore of a backup bundle."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    restored_database_path: str
    restored_cas_dir: str
    restored_cas_blobs: int
    verified_table_row_counts: dict[str, int]


# ---------------------------------------------------------------------------
# Internal Cryptographic & Safety Helpers
# ---------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file via bounded streaming reads."""
    hasher = hashlib.sha256()
    with path.open("rb") as fp:
        while True:
            chunk = fp.read(_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _compute_manifest_payload_sha256(payload: Mapping[str, Any]) -> str:
    """Compute canonical RFC 8785 SHA-256 over all manifest fields excluding `manifest_payload_sha256`."""
    filtered = {k: v for k, v in payload.items() if k != "manifest_payload_sha256"}
    return canonical_sha256(filtered)


def _extract_expected_cas_digest(rel_posix_path: str) -> str | None:
    """Return the 64-char lowercase SHA-256 hex stem if `rel_posix_path` looks like a CAS blob."""
    stem = PurePosixPath(rel_posix_path).stem.lower()
    if _SHA256_HEX_RE.fullmatch(stem):
        return stem
    return None


def _is_safe_bundle_filename(filename: str) -> bool:
    """Return True if `filename` is a clean, single-segment relative filename."""
    return bool(
        filename
        and filename not in {".", ".."}
        and "/" not in filename
        and "\\" not in filename
        and "\x00" not in filename
    )


def _validate_tar_member_safety(member: tarfile.TarInfo) -> str | None:
    """Return an error description if a tar member poses a tar-slip or link risk, else None."""
    raw_name = member.name
    if member.issym() or member.islnk():
        return f"Unsafe tar link member rejected (symlink/hardlink forbidden): {raw_name!r}"
    if not (member.isreg() or member.isdir()):
        return f"Unsafe tar member type rejected (only regular files/dirs permitted): {raw_name!r}"
    if not raw_name or "\x00" in raw_name:
        return f"Unsafe tar member name rejected (empty or NUL byte): {raw_name!r}"
    if raw_name.startswith("/") or raw_name.startswith("\\") or "\\" in raw_name:
        return f"Tar-slip absolute or backslash path rejected: {raw_name!r}"

    posix = PurePosixPath(raw_name)
    if posix.is_absolute() or ".." in posix.parts:
        return f"Tar-slip path traversal rejected: {raw_name!r}"
    if posix.parts and ":" in posix.parts[0]:
        return f"Tar-slip drive/colon prefix rejected: {raw_name!r}"
    if member.isreg() and (not posix.parts or posix.as_posix() in {".", ""}):
        return f"Invalid regular file tar member path rejected: {raw_name!r}"
    return None


def _strip_sqlalchemy_driver_for_libpq(database_url: str) -> str:
    """Convert a SQLAlchemy PostgreSQL URL (e.g. `postgresql+psycopg://...`) to a libpq URL."""
    parsed = make_url(database_url)
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


def _collect_sqlite_table_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Collect deterministic exact row counts for all non-`sqlite_%` tables in a SQLite database."""
    rows = conn.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name ASC"
    ).fetchall()
    counts: dict[str, int] = {}
    for (table_name,) in rows:
        name_str = str(table_name)
        quoted = '"' + name_str.replace('"', '""') + '"'
        count_row = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()
        counts[name_str] = int(count_row[0]) if count_row is not None else 0
    return counts


def _serialize_portable_value(value: Any) -> Any:
    """Serialize reflected SQLAlchemy column values cleanly into JSON-safe primitives."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, datetime):
        dt_utc = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
        return dt_utc.isoformat()
    if isinstance(value, date | time):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes | bytearray | memoryview):
        encoded = base64.b64encode(bytes(value)).decode("ascii")
        return {"__bytes_b64__": encoded}
    if isinstance(value, list | tuple):
        return [_serialize_portable_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _serialize_portable_value(v) for k, v in value.items()}
    return str(value)


def _backup_sqlite_database(
    database_url: str,
    output_dir: Path,
) -> tuple[str, str, dict[str, int]]:
    """Execute crash-consistent SQLite online backup and collect frozen snapshot row counts."""
    parsed = make_url(database_url)
    db_file = parsed.database
    if not db_file or db_file == ":memory:":
        raise ValueError(
            "Cannot create a verified filesystem backup from an in-memory SQLite database."
        )
    src_path = Path(db_file)
    if not src_path.is_file():
        raise FileNotFoundError(f"SQLite source database file does not exist: {src_path}")

    dst_path = output_dir / SQLITE_DUMP_FILENAME
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(src_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(dst_path), timeout=30.0)
        src_conn.backup(dst_conn)
        dst_conn.commit()
        table_row_counts = _collect_sqlite_table_row_counts(dst_conn)
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()

    return "sqlite_online_backup", SQLITE_DUMP_FILENAME, table_row_counts


_PG_TRANSACTION_TIMEOUT_SET_RE = re.compile(
    r"^\s*SET\s+transaction_timeout\s*=\s*[^;]+;\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def _get_postgresql_server_major_version(sa_engine: Any) -> int | None:
    """Query the target PostgreSQL server major version (e.g. 16 or 17) when available."""
    try:
        from sqlalchemy import text

        with sa_engine.connect() as conn:
            raw = conn.execute(text("SHOW server_version_num")).scalar()
        if raw is None:
            return None
        return int(str(raw).strip()) // 10_000
    except Exception:
        return None


def _select_pg_binary(tool_name: str, *, server_major_version: int | None = None) -> str | None:
    """Resolve a PostgreSQL CLI binary (`pg_dump`, `pg_restore`, `psql`), preferring an
    installed binary matching `server_major_version` on Debian/Ubuntu systems before PATH.
    """
    if server_major_version is not None:
        candidate = Path(f"/usr/lib/postgresql/{server_major_version}/bin/{tool_name}")
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which(tool_name)


def _backup_postgresql_database(
    database_url: str,
    output_dir: Path,
) -> tuple[str, str, dict[str, int]]:
    """Backup PostgreSQL via `pg_dump --format=custom`, falling back to portable JSONL snapshot."""
    libpq_url = _strip_sqlalchemy_driver_for_libpq(database_url)

    sa_engine = create_engine(database_url, future=True)
    try:
        server_major = _get_postgresql_server_major_version(sa_engine)
        pg_dump_bin = _select_pg_binary("pg_dump", server_major_version=server_major)
        if pg_dump_bin is not None:
            dump_path = output_dir / PG_DUMP_CUSTOM_FILENAME
            proc = subprocess.run(
                [
                    pg_dump_bin,
                    "--format=custom",
                    "--no-owner",
                    f"--file={dump_path}",
                    libpq_url,
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0 and dump_path.is_file() and dump_path.stat().st_size > 0:
                metadata = MetaData()
                metadata.reflect(bind=sa_engine)
                table_row_counts: dict[str, int] = {}
                pg_conn_ctx = (
                    sa_engine.connect().execution_options(isolation_level="REPEATABLE READ")
                    if sa_engine.dialect.name == "postgresql"
                    else sa_engine.connect()
                )
                with pg_conn_ctx as conn:
                    for table_name in sorted(metadata.tables.keys()):
                        table = metadata.tables[table_name]
                        cnt = conn.execute(select(func.count()).select_from(table)).scalar_one()
                        table_row_counts[table_name] = int(cnt)
                return "pg_dump_custom", PG_DUMP_CUSTOM_FILENAME, table_row_counts
            dump_path.unlink(missing_ok=True)

        # Portable deterministic JSONL reflection fallback
        snapshot_path = output_dir / PORTABLE_JSON_SNAPSHOT_FILENAME
        metadata = MetaData()
        metadata.reflect(bind=sa_engine)
        table_row_counts = {}
        snap_conn_ctx = (
            sa_engine.connect().execution_options(isolation_level="REPEATABLE READ")
            if sa_engine.dialect.name == "postgresql"
            else sa_engine.connect()
        )
        with (
            snap_conn_ctx as conn,
            snapshot_path.open("wb") as raw_fp,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw_fp, mtime=0) as gz_fp,
        ):
            for table_name in sorted(metadata.tables.keys()):
                table = metadata.tables[table_name]
                row_count = 0
                result = conn.execute(select(table))
                for mapping in result.mappings():
                    serialized_row = {
                        str(col): _serialize_portable_value(val) for col, val in mapping.items()
                    }
                    line = (
                        json.dumps(
                            {"table": table_name, "row": serialized_row},
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                        + "\n"
                    )
                    gz_fp.write(line.encode("utf-8"))
                    row_count += 1
                table_row_counts[table_name] = row_count

        return "portable_json_snapshot", PORTABLE_JSON_SNAPSHOT_FILENAME, table_row_counts
    finally:
        sa_engine.dispose()


def _archive_cas_directory(cas_dir: Path, archive_path: Path) -> dict[str, str]:
    """Deterministically verify and archive all regular files in `cas_dir` into `cas_blobs.tar.gz`."""
    if not cas_dir.exists():
        raise FileNotFoundError(f"CAS directory does not exist: {cas_dir}")
    if not cas_dir.is_dir():
        raise NotADirectoryError(f"CAS path is not a directory: {cas_dir}")

    entries: list[tuple[str, Path]] = []
    for root, dirnames, filenames in os.walk(cas_dir, followlinks=False):
        dirnames.sort()
        filenames.sort()
        root_path = Path(root)
        for dname in dirnames:
            dpath = root_path / dname
            if dpath.is_symlink():
                rel_dir = dpath.relative_to(cas_dir).as_posix()
                raise BackupIntegrityError(
                    f"Refusing to traverse symlinked directory inside CAS: {rel_dir!r}"
                )
        for fname in filenames:
            # Skip ephemeral readiness probe / atomic-write temporary files
            if fname.startswith(".ready_probe_") or fname.endswith(".tmp"):
                continue
            fpath = root_path / fname
            rel_posix = fpath.relative_to(cas_dir).as_posix()
            if fpath.is_symlink():
                raise BackupIntegrityError(
                    f"Refusing to archive symlink inside CAS directory: {rel_posix!r}"
                )
            if fpath.is_file():
                entries.append((rel_posix, fpath))

    entries.sort(key=lambda item: item[0])

    cas_blob_sha256s: dict[str, str] = {}
    with (
        archive_path.open("wb") as raw_fp,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw_fp, mtime=0) as gz_fp,
        tarfile.open(fileobj=gz_fp, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for rel_posix, file_path in entries:
            actual_sha256 = _sha256_file(file_path)
            expected_digest = _extract_expected_cas_digest(rel_posix)
            if expected_digest is not None and actual_sha256 != expected_digest:
                raise BackupIntegrityError(
                    f"CAS blob integrity mismatch while archiving {rel_posix!r}: "
                    f"filename expects {expected_digest}, content SHA-256 is {actual_sha256}"
                )
            cas_blob_sha256s[rel_posix] = actual_sha256

            stat_res = file_path.stat()
            tar_info = tarfile.TarInfo(name=rel_posix)
            tar_info.size = stat_res.st_size
            tar_info.mtime = 0
            tar_info.mode = 0o644
            tar_info.type = tarfile.REGTYPE
            tar_info.uid = 0
            tar_info.gid = 0
            tar_info.uname = ""
            tar_info.gname = ""
            with file_path.open("rb") as blob_fp:
                tar.addfile(tar_info, blob_fp)

    return cas_blob_sha256s


# ---------------------------------------------------------------------------
# Public Backup, Verification, and Restore API
# ---------------------------------------------------------------------------


def create_verified_backup(
    *,
    database_url: str,
    cas_dir: Path,
    output_dir: Path,
    edition_tag: str = "2026.12",
) -> BackupManifest:
    """Create a crash-consistent, cryptographically verifiable database + CAS backup bundle."""
    cas_path = Path(cas_dir)
    out_path = Path(output_dir)

    if out_path.exists():
        if not out_path.is_dir():
            raise FileExistsError(f"Backup output path exists and is not a directory: {out_path}")
        if any(out_path.iterdir()):
            raise FileExistsError(
                f"Refusing to overwrite non-empty backup output directory: {out_path}"
            )
    else:
        out_path.mkdir(parents=True, exist_ok=True)

    parsed_url = make_url(database_url)
    backend = parsed_url.get_backend_name()
    if backend == "sqlite":
        database_dialect = "sqlite"
        dump_format, db_dump_filename, table_row_counts = _backup_sqlite_database(
            database_url, out_path
        )
    elif backend in {"postgresql", "postgres"}:
        database_dialect = "postgresql"
        dump_format, db_dump_filename, table_row_counts = _backup_postgresql_database(
            database_url, out_path
        )
    else:
        raise ValueError(f"Unsupported database dialect for verified backup: {backend!r}")

    cas_archive_path = out_path / DEFAULT_CAS_ARCHIVE_FILENAME
    cas_blob_sha256s = _archive_cas_directory(cas_path, cas_archive_path)

    database_dump_sha256 = _sha256_file(out_path / db_dump_filename)
    cas_archive_sha256 = _sha256_file(cas_archive_path)

    base_fields: dict[str, Any] = {
        "schema_version": "sonderance.backup.v1",
        "created_at_iso": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "edition_tag": edition_tag,
        "database_dialect": database_dialect,
        "dump_format": dump_format,
        "database_dump_filename": db_dump_filename,
        "database_dump_sha256": database_dump_sha256,
        "cas_archive_filename": DEFAULT_CAS_ARCHIVE_FILENAME,
        "cas_archive_sha256": cas_archive_sha256,
        "cas_blob_count": len(cas_blob_sha256s),
        "cas_blob_sha256s": cas_blob_sha256s,
        "table_row_counts": table_row_counts,
    }
    manifest_payload_sha256 = _compute_manifest_payload_sha256(base_fields)
    manifest = BackupManifest(
        **base_fields,
        manifest_payload_sha256=manifest_payload_sha256,
    )

    manifest_path = out_path / BACKUP_MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_backup_bundle(backup_dir: Path) -> BackupVerificationReport:
    """Cryptographically verify a backup bundle's manifest, database dump, and CAS archive."""
    bundle_dir = Path(backup_dir)
    errors: list[str] = []
    verified_files = 0
    verified_cas_blobs = 0

    if not bundle_dir.exists() or not bundle_dir.is_dir():
        return BackupVerificationReport(
            is_valid=False,
            backup_dir=str(bundle_dir),
            verified_files=0,
            verified_cas_blobs=0,
            errors=(f"Backup directory does not exist or is not a directory: {bundle_dir}",),
        )

    manifest_path = bundle_dir / BACKUP_MANIFEST_FILENAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return BackupVerificationReport(
            is_valid=False,
            backup_dir=str(bundle_dir),
            verified_files=0,
            verified_cas_blobs=0,
            errors=(f"Missing or invalid backup manifest: {manifest_path}",),
        )

    try:
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = BackupManifest.model_validate(raw_manifest)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        return BackupVerificationReport(
            is_valid=False,
            backup_dir=str(bundle_dir),
            verified_files=0,
            verified_cas_blobs=0,
            errors=(f"Failed to parse or validate {BACKUP_MANIFEST_FILENAME}: {exc}",),
        )

    recomputed_manifest_sha = _compute_manifest_payload_sha256(manifest.model_dump(mode="json"))
    if recomputed_manifest_sha != manifest.manifest_payload_sha256:
        errors.append(
            "Manifest payload SHA-256 mismatch (manifest tampered): "
            f"expected {manifest.manifest_payload_sha256}, computed {recomputed_manifest_sha}"
        )
    else:
        verified_files += 1

    if manifest.cas_blob_count != len(manifest.cas_blob_sha256s):
        errors.append(
            f"Manifest cas_blob_count ({manifest.cas_blob_count}) does not match "
            f"len(cas_blob_sha256s) ({len(manifest.cas_blob_sha256s)})"
        )

    resolved_bundle_dir = bundle_dir.resolve()

    # 1. Verify database dump file SHA-256
    if not _is_safe_bundle_filename(manifest.database_dump_filename):
        errors.append(
            f"Unsafe database_dump_filename rejected: {manifest.database_dump_filename!r}"
        )
    else:
        db_dump_path = bundle_dir / manifest.database_dump_filename
        if (
            not db_dump_path.is_file()
            or db_dump_path.is_symlink()
            or not db_dump_path.resolve().is_relative_to(resolved_bundle_dir)
        ):
            errors.append(f"Database dump file missing or unsafe: {db_dump_path}")
        else:
            actual_db_sha = _sha256_file(db_dump_path)
            if actual_db_sha != manifest.database_dump_sha256:
                errors.append(
                    f"Database dump SHA-256 mismatch for {manifest.database_dump_filename!r}: "
                    f"expected {manifest.database_dump_sha256}, computed {actual_db_sha}"
                )
            else:
                verified_files += 1

    # 2. Verify CAS archive SHA-256 and stream-verify every member
    if not _is_safe_bundle_filename(manifest.cas_archive_filename):
        errors.append(f"Unsafe cas_archive_filename rejected: {manifest.cas_archive_filename!r}")
    else:
        cas_archive_path = bundle_dir / manifest.cas_archive_filename
        if (
            not cas_archive_path.is_file()
            or cas_archive_path.is_symlink()
            or not cas_archive_path.resolve().is_relative_to(resolved_bundle_dir)
        ):
            errors.append(f"CAS archive file missing or unsafe: {cas_archive_path}")
        else:
            actual_cas_sha = _sha256_file(cas_archive_path)
            if actual_cas_sha != manifest.cas_archive_sha256:
                errors.append(
                    f"CAS archive SHA-256 mismatch for {manifest.cas_archive_filename!r}: "
                    f"expected {manifest.cas_archive_sha256}, computed {actual_cas_sha}"
                )
            else:
                verified_files += 1

            seen_members: set[str] = set()
            try:
                with tarfile.open(cas_archive_path, mode="r:gz") as tar:
                    for member in tar.getmembers():
                        safety_err = _validate_tar_member_safety(member)
                        if safety_err is not None:
                            errors.append(safety_err)
                            continue
                        if member.isdir():
                            continue

                        member_rel = PurePosixPath(member.name).as_posix()
                        if member_rel != member.name:
                            errors.append(
                                f"Non-canonical tar member path rejected: {member.name!r}"
                            )
                            continue
                        if member_rel in seen_members:
                            errors.append(f"Duplicate tar member path rejected: {member_rel!r}")
                            continue
                        seen_members.add(member_rel)

                        extracted = tar.extractfile(member)
                        if extracted is None:
                            errors.append(f"Unable to read regular tar member: {member_rel!r}")
                            continue

                        hasher = hashlib.sha256()
                        with extracted:
                            while True:
                                chunk = extracted.read(_STREAM_CHUNK_BYTES)
                                if not chunk:
                                    break
                                hasher.update(chunk)
                        member_sha = hasher.hexdigest()

                        member_ok = True
                        expected_manifest_sha = manifest.cas_blob_sha256s.get(member_rel)
                        if expected_manifest_sha is None:
                            errors.append(
                                f"Unexpected CAS archive member absent from manifest: {member_rel!r}"
                            )
                            member_ok = False
                        elif member_sha != expected_manifest_sha:
                            errors.append(
                                f"CAS member SHA-256 mismatch for {member_rel!r}: "
                                f"expected {expected_manifest_sha}, computed {member_sha}"
                            )
                            member_ok = False

                        expected_name_sha = _extract_expected_cas_digest(member_rel)
                        if expected_name_sha is not None and member_sha != expected_name_sha:
                            errors.append(
                                f"CAS content-addressed filename mismatch for {member_rel!r}: "
                                f"filename expects {expected_name_sha}, computed {member_sha}"
                            )
                            member_ok = False

                        if member_ok:
                            verified_cas_blobs += 1
            except (tarfile.TarError, EOFError, OSError, zlib.error) as exc:
                errors.append(f"Corrupt or unreadable CAS tar archive {cas_archive_path}: {exc}")

            missing_blobs = sorted(set(manifest.cas_blob_sha256s.keys()) - seen_members)
            for missing_rel in missing_blobs:
                errors.append(f"Manifest CAS blob missing from archive: {missing_rel!r}")

    return BackupVerificationReport(
        is_valid=len(errors) == 0,
        backup_dir=str(bundle_dir),
        verified_files=verified_files,
        verified_cas_blobs=verified_cas_blobs,
        errors=tuple(errors),
    )


def _extract_verified_cas_archive(
    bundle_dir: Path,
    manifest: BackupManifest,
    dst_cas: Path,
    report: BackupVerificationReport,
) -> int:
    """Safely extract and SHA-256 verify all CAS blobs from `manifest.cas_archive_filename`."""
    dst_cas.mkdir(parents=True, exist_ok=True)
    resolved_cas_root = dst_cas.resolve()
    cas_archive_path = bundle_dir / manifest.cas_archive_filename
    restored_cas_blobs = 0

    with tarfile.open(cas_archive_path, mode="r:gz") as tar:
        for member in tar.getmembers():
            safety_err = _validate_tar_member_safety(member)
            if safety_err is not None:
                raise BackupIntegrityError(safety_err, report=report)
            if member.isdir():
                continue

            member_rel = PurePosixPath(member.name).as_posix()
            if member_rel != member.name:
                raise BackupIntegrityError(
                    f"Non-canonical tar member path rejected during restore: {member.name!r}",
                    report=report,
                )

            dest_file = (resolved_cas_root / member_rel).resolve()
            if dest_file == resolved_cas_root or not dest_file.is_relative_to(resolved_cas_root):
                raise BackupIntegrityError(
                    f"Tar member escapes target CAS directory: {member_rel!r}",
                    report=report,
                )

            # Verify no intermediate component is a symlink
            cur = resolved_cas_root
            for part in PurePosixPath(member_rel).parts[:-1]:
                cur = cur / part
                if cur.is_symlink():
                    raise BackupIntegrityError(
                        f"Refusing to extract through symlinked CAS directory: {cur}",
                        report=report,
                    )

            dest_file.parent.mkdir(parents=True, exist_ok=True)
            extracted = tar.extractfile(member)
            if extracted is None:
                raise BackupIntegrityError(
                    f"Unable to read regular tar member during restore: {member_rel!r}",
                    report=report,
                )

            tmp_blob_path: Path | None = None
            try:
                with (
                    extracted,
                    tempfile.NamedTemporaryFile(
                        dir=dest_file.parent,
                        prefix=".cas-restore-",
                        suffix=".tmp",
                        delete=False,
                    ) as tmp_blob_fp,
                ):
                    tmp_blob_path = Path(tmp_blob_fp.name)
                    blob_hasher = hashlib.sha256()
                    while True:
                        chunk = extracted.read(_STREAM_CHUNK_BYTES)
                        if not chunk:
                            break
                        tmp_blob_fp.write(chunk)
                        blob_hasher.update(chunk)
                    tmp_blob_fp.flush()
                    os.fsync(tmp_blob_fp.fileno())

                actual_blob_sha = blob_hasher.hexdigest()
                expected_blob_sha = manifest.cas_blob_sha256s.get(member_rel)
                if expected_blob_sha is None or actual_blob_sha != expected_blob_sha:
                    raise BackupIntegrityError(
                        f"CAS blob digest mismatch during restore for {member_rel!r}: "
                        f"expected {expected_blob_sha}, got {actual_blob_sha}",
                        report=report,
                    )
                os.replace(tmp_blob_path, dest_file)
                tmp_blob_path = None
                restored_cas_blobs += 1
            finally:
                if tmp_blob_path is not None:
                    tmp_blob_path.unlink(missing_ok=True)

    return restored_cas_blobs


def restore_verified_backup(
    backup_dir: Path,
    *,
    target_sqlite_path: Path,
    target_cas_dir: Path,
    overwrite: bool = False,
) -> BackupRestoreReport:
    """Verify a backup bundle and atomically restore its SQLite database and CAS blobs."""
    bundle_dir = Path(backup_dir)
    report = verify_backup_bundle(bundle_dir)
    if not report.is_valid:
        raise BackupIntegrityError(
            f"Refusing to restore invalid backup bundle {bundle_dir}: {'; '.join(report.errors)}",
            report=report,
        )

    manifest_path = bundle_dir / BACKUP_MANIFEST_FILENAME
    manifest = BackupManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))

    if manifest.dump_format == "pg_dump_custom":
        dump_file = bundle_dir / manifest.database_dump_filename
        raise BackupIntegrityError(
            "Cannot restore a PostgreSQL custom dump (`pg_dump_custom`) into a SQLite target. "
            "Use `restore_verified_postgresql_backup` or: "
            f"pg_restore --clean --if-exists --no-owner -d <DATABASE_URL> {dump_file}",
            report=report,
        )
    if manifest.database_dialect != "sqlite" or manifest.dump_format != "sqlite_online_backup":
        raise BackupIntegrityError(
            f"Unsupported backup dump format for SQLite restore: "
            f"dialect={manifest.database_dialect!r}, dump_format={manifest.dump_format!r}",
            report=report,
        )

    dst_sqlite = Path(target_sqlite_path)
    dst_cas = Path(target_cas_dir)

    if dst_sqlite.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing SQLite database (pass overwrite=True): {dst_sqlite}"
        )
    if dst_sqlite.exists() and dst_sqlite.is_dir():
        raise IsADirectoryError(f"Target SQLite path is a directory: {dst_sqlite}")
    if dst_cas.exists() and not dst_cas.is_dir():
        raise FileExistsError(f"Target CAS path exists and is not a directory: {dst_cas}")

    # 1. Atomic SQLite database restore via temp file + fsync + os.replace
    dst_sqlite.parent.mkdir(parents=True, exist_ok=True)
    src_dump = bundle_dir / manifest.database_dump_filename
    tmp_db_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=dst_sqlite.parent,
            prefix=".sonderance-restore-",
            suffix=".sqlite.tmp",
            delete=False,
        ) as tmp_fp:
            tmp_db_path = Path(tmp_fp.name)
            hasher = hashlib.sha256()
            with src_dump.open("rb") as src_fp:
                while True:
                    chunk = src_fp.read(_STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    tmp_fp.write(chunk)
                    hasher.update(chunk)
            tmp_fp.flush()
            os.fsync(tmp_fp.fileno())

        if hasher.hexdigest() != manifest.database_dump_sha256:
            raise BackupIntegrityError(
                "SQLite dump digest changed during restore copy.",
                report=report,
            )

        if overwrite:
            # Remove any stale SQLite WAL/SHM sidecars so they cannot corrupt the restored DB
            Path(f"{dst_sqlite}-wal").unlink(missing_ok=True)
            Path(f"{dst_sqlite}-shm").unlink(missing_ok=True)

        os.replace(tmp_db_path, dst_sqlite)
        tmp_db_path = None
    finally:
        if tmp_db_path is not None:
            tmp_db_path.unlink(missing_ok=True)

    # 2. Safe, verified CAS archive extraction
    restored_cas_blobs = _extract_verified_cas_archive(bundle_dir, manifest, dst_cas, report)

    # 3. Verify restored SQLite table row counts match manifest exactly
    verify_conn: sqlite3.Connection | None = None
    try:
        verify_conn = sqlite3.connect(str(dst_sqlite), timeout=30.0)
        verified_table_row_counts = _collect_sqlite_table_row_counts(verify_conn)
    finally:
        if verify_conn is not None:
            verify_conn.close()

    if verified_table_row_counts != manifest.table_row_counts:
        raise BackupIntegrityError(
            "Restored SQLite table row counts do not match backup manifest: "
            f"expected {manifest.table_row_counts}, got {verified_table_row_counts}",
            report=report,
        )

    return BackupRestoreReport(
        restored_database_path=str(dst_sqlite),
        restored_cas_dir=str(dst_cas),
        restored_cas_blobs=restored_cas_blobs,
        verified_table_row_counts=verified_table_row_counts,
    )


def restore_verified_postgresql_backup(
    backup_dir: Path,
    *,
    target_database_url: str,
    target_cas_dir: Path,
) -> BackupRestoreReport:
    """Verify a PostgreSQL backup bundle, restore via `pg_restore`, restore CAS, and verify counts."""
    bundle_dir = Path(backup_dir)
    report = verify_backup_bundle(bundle_dir)
    if not report.is_valid:
        raise BackupIntegrityError(
            f"Refusing to restore invalid backup bundle {bundle_dir}: {'; '.join(report.errors)}",
            report=report,
        )

    manifest_path = bundle_dir / BACKUP_MANIFEST_FILENAME
    manifest = BackupManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))

    if manifest.database_dialect != "postgresql" or manifest.dump_format != "pg_dump_custom":
        raise BackupIntegrityError(
            "PostgreSQL restore requires a verified `pg_dump_custom` PostgreSQL backup bundle "
            f"(got dialect={manifest.database_dialect!r}, dump_format={manifest.dump_format!r}).",
            report=report,
        )

    parsed_target = make_url(target_database_url)
    if parsed_target.get_backend_name() not in {"postgresql", "postgres"}:
        raise ValueError(
            f"target_database_url must use PostgreSQL dialect, got {parsed_target.get_backend_name()!r}"
        )

    dst_cas = Path(target_cas_dir)
    if dst_cas.exists() and not dst_cas.is_dir():
        raise FileExistsError(f"Target CAS path exists and is not a directory: {dst_cas}")

    sa_engine = create_engine(target_database_url, future=True)
    try:
        server_major = _get_postgresql_server_major_version(sa_engine)
        pg_restore_bin = _select_pg_binary("pg_restore", server_major_version=server_major)
        if pg_restore_bin is None:
            raise BackupIntegrityError(
                "Cannot restore PostgreSQL custom dump: `pg_restore` executable was not found on PATH.",
                report=report,
            )

        src_dump = bundle_dir / manifest.database_dump_filename
        if _sha256_file(src_dump) != manifest.database_dump_sha256:
            raise BackupIntegrityError(
                "PostgreSQL dump digest changed before pg_restore execution.",
                report=report,
            )

        libpq_url = _strip_sqlalchemy_driver_for_libpq(target_database_url)
        proc = subprocess.run(
            [
                pg_restore_bin,
                "--clean",
                "--if-exists",
                "--no-owner",
                "--no-privileges",
                f"--dbname={libpq_url}",
                str(src_dump),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            err_text = proc.stderr.strip() or proc.stdout.strip()
            is_pg17_tx_timeout_only = (
                'unrecognized configuration parameter "transaction_timeout"' in err_text
                and (server_major is None or server_major < 17)
            )
            psql_bin = (
                _select_pg_binary("psql", server_major_version=server_major)
                if is_pg17_tx_timeout_only
                else None
            )
            if is_pg17_tx_timeout_only and psql_bin is not None:
                sql_proc = subprocess.run(
                    [
                        pg_restore_bin,
                        "--clean",
                        "--if-exists",
                        "--no-owner",
                        "--no-privileges",
                        "--file=-",
                        str(src_dump),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                if sql_proc.returncode != 0:
                    raise BackupIntegrityError(
                        f"pg_restore SQL export failed with exit code {sql_proc.returncode}: "
                        f"{sql_proc.stderr.strip() or sql_proc.stdout.strip()}",
                        report=report,
                    )
                filtered_sql = _PG_TRANSACTION_TIMEOUT_SET_RE.sub("", sql_proc.stdout)
                replay_proc = subprocess.run(
                    [
                        psql_bin,
                        "--no-psqlrc",
                        "--set=ON_ERROR_STOP=1",
                        f"--dbname={libpq_url}",
                    ],
                    input=filtered_sql,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                if replay_proc.returncode != 0:
                    raise BackupIntegrityError(
                        f"PostgreSQL filtered restore replay failed with exit code "
                        f"{replay_proc.returncode}: "
                        f"{replay_proc.stderr.strip() or replay_proc.stdout.strip()}",
                        report=report,
                    )
            else:
                raise BackupIntegrityError(
                    f"pg_restore failed with exit code {proc.returncode}: {err_text}",
                    report=report,
                )

        restored_cas_blobs = _extract_verified_cas_archive(bundle_dir, manifest, dst_cas, report)

        metadata = MetaData()
        metadata.reflect(bind=sa_engine)
        verified_table_row_counts: dict[str, int] = {}
        with sa_engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
            for table_name in sorted(metadata.tables.keys()):
                table = metadata.tables[table_name]
                cnt = conn.execute(select(func.count()).select_from(table)).scalar_one()
                verified_table_row_counts[table_name] = int(cnt)
    finally:
        sa_engine.dispose()

    if verified_table_row_counts != manifest.table_row_counts:
        raise BackupIntegrityError(
            "Restored PostgreSQL table row counts do not match backup manifest: "
            f"expected {manifest.table_row_counts}, got {verified_table_row_counts}",
            report=report,
        )

    return BackupRestoreReport(
        restored_database_path=parsed_target.render_as_string(hide_password=True),
        restored_cas_dir=str(dst_cas),
        restored_cas_blobs=restored_cas_blobs,
        verified_table_row_counts=verified_table_row_counts,
    )


__all__ = [
    "BACKUP_MANIFEST_FILENAME",
    "DEFAULT_CAS_ARCHIVE_FILENAME",
    "PG_DUMP_CUSTOM_FILENAME",
    "PORTABLE_JSON_SNAPSHOT_FILENAME",
    "SQLITE_DUMP_FILENAME",
    "BackupIntegrityError",
    "BackupManifest",
    "BackupRestoreReport",
    "BackupVerificationReport",
    "create_verified_backup",
    "restore_verified_backup",
    "restore_verified_postgresql_backup",
    "verify_backup_bundle",
]
