"""Content-Addressed Store (CAS) for immutable archival blobs and Apache Parquet frames."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from sonderance.kernel.ids import sha256_bytes


class ContentIntegrityError(RuntimeError):
    """Raised when stored CAS content does not match its expected SHA-256 digest."""


class ContentAddressedStore:
    """Filesystem-backed Content-Addressed Store supporting blobs, Parquet frames, and shredding."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self.blobs_dir = self.root_dir / "blobs"
        self.parquet_dir = self.root_dir / "parquet"
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        self.parquet_dir.mkdir(parents=True, exist_ok=True)

    def _sharded_path(self, base: Path, digest: str, suffix: str = "") -> Path:
        if len(digest) != 64:
            raise ValueError(f"Expected 64-char hex SHA-256 digest, got {digest!r}")
        shard_dir = base / digest[:2] / digest[2:4]
        shard_dir.mkdir(parents=True, exist_ok=True)
        return shard_dir / f"{digest}{suffix}"

    def put_bytes(self, data: bytes) -> tuple[str, str]:
        """Store raw immutable bytes and return (sha256_hex, relative_path)."""
        digest = sha256_bytes(data)
        target = self._sharded_path(self.blobs_dir, digest)
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        rel = str(target.relative_to(self.root_dir))
        return digest, rel

    def get_bytes(self, expected_sha256: str) -> bytes:
        """Read bytes and verify cryptographic integrity against `expected_sha256`."""
        target = self._sharded_path(self.blobs_dir, expected_sha256)
        if not target.exists():
            raise FileNotFoundError(f"CAS blob missing or tombstoned: {expected_sha256}")
        raw = target.read_bytes()
        actual = sha256_bytes(raw)
        if actual != expected_sha256:
            raise ContentIntegrityError(
                f"CAS integrity mismatch: expected {expected_sha256}, computed {actual}"
            )
        return raw

    def put_parquet_rows(self, rows: list[dict[str, Any]], schema: pa.Schema | None = None) -> tuple[str, str, dict[str, str]]:
        """Write deterministic Zstandard-compressed Apache Parquet table into CAS."""
        table = pa.Table.from_pylist(rows, schema=schema)
        sink = pa.BufferOutputStream()
        pq.write_table(
            table,
            sink,
            compression="zstd",
            write_statistics=True,
            store_schema=True,
        )
        raw_bytes = sink.getvalue().to_pybytes()
        digest = sha256_bytes(raw_bytes)
        target = self._sharded_path(self.parquet_dir, digest, suffix=".parquet")
        if not target.exists():
            tmp = target.with_suffix(".parquet.tmp")
            tmp.write_bytes(raw_bytes)
            tmp.replace(target)
        schema_dict = {field.name: str(field.type) for field in table.schema}
        rel = str(target.relative_to(self.root_dir))
        return digest, rel, schema_dict

    def read_parquet_table(self, expected_sha256: str) -> pa.Table:
        """Verify SHA-256 digest of Parquet frame and return PyArrow Table."""
        target = self._sharded_path(self.parquet_dir, expected_sha256, suffix=".parquet")
        if not target.exists():
            raise FileNotFoundError(f"CAS Parquet frame missing: {expected_sha256}")
        raw = target.read_bytes()
        actual = sha256_bytes(raw)
        if actual != expected_sha256:
            raise ContentIntegrityError(
                f"Parquet CAS integrity mismatch: expected {expected_sha256}, computed {actual}"
            )
        return pq.read_table(pa.BufferReader(raw))

    def parquet_path(self, expected_sha256: str) -> Path:
        """Return verified filesystem path to Parquet file (e.g., for DuckDB zero-copy scans)."""
        target = self._sharded_path(self.parquet_dir, expected_sha256, suffix=".parquet")
        if not target.exists():
            raise FileNotFoundError(f"CAS Parquet frame missing: {expected_sha256}")
        actual = sha256_bytes(target.read_bytes())
        if actual != expected_sha256:
            raise ContentIntegrityError(
                f"Parquet CAS integrity mismatch: expected {expected_sha256}, computed {actual}"
            )
        return target

    def shred_blob(self, digest: str) -> bool:
        """Remove raw blob bytes during lawful/consent tombstone execution."""
        target = self._sharded_path(self.blobs_dir, digest)
        if target.exists():
            # Overwrite prior to unlink as basic local hygiene before unlinking
            size = target.stat().st_size
            target.write_bytes(b"\x00" * size)
            target.unlink()
            return True
        return False
