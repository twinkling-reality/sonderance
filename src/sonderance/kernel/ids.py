"""Identifiers, ARK persistent URIs, RFC 8785 canonical JSON digests, and synthetic guards."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
import time
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

SYNTHETIC_URI_SCHEME = "SYNTHETIC://"
SYNTHETIC_CANARY_TOKEN = "SONDERANCE_SYNTHETIC_CANARY_DO_NOT_PUBLISH"
# Deterministic UUIDv8 prefix 00000000-5359-8e54-b445-... ('SY', 'NT', 'TE' markers)
SYNTHETIC_UUID_PREFIX_HEX = "000000005359"


class SyntheticLeakageError(RuntimeError):
    """Raised if a synthetic test record attempts to enter a production-guarded path."""


class ArkObjectKind(StrEnum):
    """Canonical ARK shoulder namespaces across all citable Sonderance granularities."""

    SOURCE = "src"
    SPAN = "span"
    ENTITY = "ent"
    PLACE = "place"
    VOCAB = "vocab"
    ASSERTION = "asrt"
    RELATIONSHIP = "rel"
    HYPOTHESIS = "hyp"
    CASE_PROFILE = "cp"
    DATASET = "ds"
    ANALYTICAL_RUN = "run"
    FORECAST = "fcst"
    TASK = "task"
    CONTRIBUTION = "contrib"
    SNAPSHOT = "snap"
    PLAN = "plan"


def new_uuid7() -> uuid.UUID:
    """Generate a time-ordered RFC 9562 UUIDv7 using 48-bit UTC millisecond timestamp."""
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    value = (
        (ts_ms << 80)
        | (0x7 << 76)
        | (rand_a << 64)
        | (0b10 << 62)
        | rand_b
    )
    return uuid.UUID(int=value)


def synthetic_uuid(seed_label: str) -> uuid.UUID:
    """Generate a deterministic, unmistakably prefixed UUIDv8 reserved for synthetic fixtures."""
    digest = hashlib.sha256(f"{SYNTHETIC_CANARY_TOKEN}:{seed_label}".encode()).digest()
    # Keep top 48 bits = 0x000000005359 ('SY'), version = 8, variant = RFC 4122 (0b10)
    low_bytes = bytearray(digest[:10])
    low_bytes[0] = (low_bytes[0] & 0x0F) | 0x80  # version 8
    low_bytes[2] = (low_bytes[2] & 0x3F) | 0x80  # variant 0b10
    hex_str = SYNTHETIC_UUID_PREFIX_HEX + low_bytes.hex()
    return uuid.UUID(hex=hex_str)


def is_synthetic_uuid(identifier: uuid.UUID | str) -> bool:
    """Return True if the UUID carries the reserved synthetic fixture prefix."""
    raw = identifier.hex if isinstance(identifier, uuid.UUID) else uuid.UUID(str(identifier)).hex
    return raw.startswith(SYNTHETIC_UUID_PREFIX_HEX)


def is_synthetic_uri(uri: str) -> bool:
    """Return True if the URI belongs to the non-routable SYNTHETIC:// test namespace."""
    return uri.startswith(SYNTHETIC_URI_SCHEME)


def assert_synthetic_allowed(
    *,
    is_synthetic: bool,
    uri: str | None = None,
    record_id: uuid.UUID | None = None,
    allow_synthetic: bool,
) -> None:
    """Enforce defense-in-depth synthetic record isolation invariants."""
    uri_syn = is_synthetic_uri(uri) if uri else False
    id_syn = is_synthetic_uuid(record_id) if record_id else False
    if (uri_syn or id_syn) and not is_synthetic:
        raise SyntheticLeakageError(
            "Record uses a SYNTHETIC:// URI or synthetic UUIDv8 prefix without is_synthetic=True."
        )
    if is_synthetic and uri and not uri_syn:
        raise SyntheticLeakageError(
            f"Synthetic record must use '{SYNTHETIC_URI_SCHEME}' URI scheme, got: {uri!r}"
        )
    if (is_synthetic or uri_syn or id_syn) and not allow_synthetic:
        raise SyntheticLeakageError(
            "Synthetic records are strictly blocked in production-mode operations."
        )


def mint_ark(
    kind: ArkObjectKind,
    identifier: uuid.UUID | str,
    *,
    version: int | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> str:
    """Mint a deterministic, human-inspectable Archival Resource Key (ARK)."""
    slug = str(identifier).strip("/")
    base = f"ark:/{naan}/{shoulder}/{kind.value}/{slug}"
    if version is not None:
        if version < 1:
            raise ValueError(f"ARK version must be >= 1, got {version}")
        return f"{base}/v{version}"
    return base


def _normalize_jcs_value(value: Any) -> Any:
    """Normalize Python types for deterministic RFC 8785 JSON Canonicalization."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("RFC 8785 JCS forbids NaN or Infinity floats.")
        if value == 0.0:
            return 0
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        dt_utc = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
        return dt_utc.isoformat().replace("+00:00", "Z")
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, (list, tuple)):
        return [_normalize_jcs_value(item) for item in value]
    if isinstance(value, dict):
        # RFC 8785 sorts object keys lexicographically by UTF-16 code units
        sorted_items = sorted(
            ((str(k), _normalize_jcs_value(v)) for k, v in value.items()),
            key=lambda kv: kv[0].encode("utf-16-be"),
        )
        return dict(sorted_items)
    raise TypeError(f"Unsupported type for canonical JSON serialization: {type(value)!r}")


def canonical_json_bytes(payload: Any) -> bytes:
    """Serialize payload into deterministic RFC 8785-compatible UTF-8 bytes."""
    normalized = _normalize_jcs_value(payload)
    text = json.dumps(
        normalized,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Compute lowercase hexadecimal SHA-256 digest."""
    return hashlib.sha256(data).hexdigest()


def canonical_sha256(payload: Any) -> str:
    """Compute SHA-256 digest over RFC 8785 canonical JSON serialization."""
    return sha256_bytes(canonical_json_bytes(payload))


def generate_record_salt() -> str:
    """Generate a 256-bit cryptographic salt (hex) for salted Merkle envelope commitments."""
    return os.urandom(32).hex()


def salted_envelope_commitment(salt_hex: str, payload: Any) -> str:
    """Compute HMAC-SHA256(salt, JCS(payload)) for redactable Merkle snapshot leaves."""
    salt_bytes = bytes.fromhex(salt_hex)
    return hmac.new(salt_bytes, canonical_json_bytes(payload), hashlib.sha256).hexdigest()
