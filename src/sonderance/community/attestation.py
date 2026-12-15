"""ORCID iD ISO/IEC 7064 Checksum & OAuth Verification, Ed25519 Cryptographic Steward
Attestation Envelopes, and Immutable SHA-256 Hash-Chained Governance Audit Ledger.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import Settings, get_settings
from sonderance.kernel.ids import canonical_json_bytes, canonical_sha256, new_uuid7, sha256_bytes
from sonderance.kernel.models import GovernanceAuditEvent, StewardIdentity

STEWARD_ATTESTATION_DOMAIN = "SONDERANCE_STEWARD_ATTESTATION_V1"
GOVERNANCE_AUDIT_CHAIN_DOMAIN = "SONDERANCE_GOVERNANCE_AUDIT_CHAIN_V1"
GENESIS_AUDIT_PREV_SHA256 = "0" * 64


class GovernanceWorkflowError(ValueError):
    """Base error for collective intelligence, quorum, independence, attestation, or R3 safety violations."""


class OrcidValidationError(GovernanceWorkflowError):
    """Raised when an ORCID iD fails syntax validation, ISO 7064 MOD 11-2 checksum, or OAuth verification."""


class StewardAttestationError(GovernanceWorkflowError):
    """Raised when an Ed25519 steward key, signature envelope, replay nonce, or identity check fails."""


class StewardAttestationMode(StrEnum):
    """Supported identity attestation regimes for governance stewards and local development."""

    ORCID_VERIFIED = "ORCID_VERIFIED"
    PSEUDONYMOUS_STEWARD_KEY = "PSEUDONYMOUS_STEWARD_KEY"
    INSTITUTIONAL_ROLE = "INSTITUTIONAL_ROLE"
    UNATTESTED_DEV_LOCAL = "UNATTESTED_DEV_LOCAL"


class GovernanceAttestationAction(StrEnum):
    """Canonical domain-separated action identifiers for Ed25519 steward signatures."""

    SUBMIT_CONTRIBUTION = "SUBMIT_CONTRIBUTION"
    SUBMIT_REVIEW = "SUBMIT_REVIEW"
    ADJUDICATE_QUORUM = "ADJUDICATE_QUORUM"
    REVISE_ASSERTION = "REVISE_ASSERTION"


class GovernanceAuditEventType(StrEnum):
    """Canonical event types recorded in the SHA-256 hash-chained `GovernanceAuditEvent` ledger."""

    STEWARD_REGISTERED = "STEWARD_REGISTERED"
    STEWARD_REVOKED = "STEWARD_REVOKED"
    CONTRIBUTION_SUBMITTED = "CONTRIBUTION_SUBMITTED"
    REVIEW_SUBMITTED = "REVIEW_SUBMITTED"
    QUORUM_ADJUDICATED = "QUORUM_ADJUDICATED"
    ASSERTION_REVISED = "ASSERTION_REVISED"


VALID_REGISTERED_ATTESTATION_MODES: frozenset[str] = frozenset(
    {
        StewardAttestationMode.ORCID_VERIFIED.value,
        StewardAttestationMode.PSEUDONYMOUS_STEWARD_KEY.value,
        StewardAttestationMode.INSTITUTIONAL_ROLE.value,
    }
)

_ORCID_RAW_RE = re.compile(
    r"^(?:https?://(?:www\.|sandbox\.)?orcid\.org/)?"
    r"([0-9]{4})-([0-9]{4})-([0-9]{4})-([0-9]{3}[0-9Xx])$",
    flags=re.ASCII,
)
_HEX_64_RE = re.compile(r"^[0-9a-f]{64}$")
_HEX_128_RE = re.compile(r"^[0-9a-f]{128}$")


# ===========================================================================
# 1. ISO/IEC 7064:2003 MOD 11-2 ORCID iD Validation & OAuth Verifier
# ===========================================================================


def compute_orcid_check_digit(digits_15: str) -> str:
    """Compute the ISO/IEC 7064:2003 MOD 11-2 check character ('0'-'9' or 'X') for 15 base digits."""
    if not isinstance(digits_15, str) or len(digits_15) != 15 or not (
        digits_15.isascii() and digits_15.isdigit()
    ):
        raise OrcidValidationError(
            f"ORCID base digits must be an exact 15-character ASCII digit string, got {digits_15!r}."
        )
    total = 0
    for ch in digits_15:
        total = (total + int(ch)) * 2
    remainder = total % 11
    result = (12 - remainder) % 11
    return "X" if result == 10 else str(result)


def normalize_and_validate_orcid(raw: str) -> str:
    """Normalize a bare or URL-prefixed ORCID iD to `XXXX-XXXX-XXXX-XXXX` and verify its MOD 11-2 check digit."""
    if not isinstance(raw, str):
        raise OrcidValidationError("ORCID iD must be a string.")
    cleaned = raw.strip()
    if not cleaned:
        raise OrcidValidationError("ORCID iD cannot be empty.")

    match = _ORCID_RAW_RE.match(cleaned)
    if match is None:
        raise OrcidValidationError(
            f"Invalid ORCID iD syntax {raw!r}; expected 'XXXX-XXXX-XXXX-XXXX' or 'https://orcid.org/XXXX-XXXX-XXXX-XXXX'."
        )

    g1, g2, g3, g4 = match.group(1), match.group(2), match.group(3), match.group(4)
    digits_15 = f"{g1}{g2}{g3}{g4[:3]}"
    given_check = g4[3].upper()
    expected_check = compute_orcid_check_digit(digits_15)
    canonical = f"{g1}-{g2}-{g3}-{g4[:3]}{expected_check}"
    if given_check != expected_check:
        raise OrcidValidationError(
            f"ORCID iD ISO 7064 MOD 11-2 checksum mismatch for '{g1}-{g2}-{g3}-{g4.upper()}': "
            f"expected check digit {expected_check!r}, got {given_check!r}."
        )
    return canonical


@dataclass(frozen=True, slots=True)
class VerifiedOrcidProfile:
    """Sanitized ORCID OAuth verification record (raw OAuth bearer secret is never retained)."""

    orcid_id: str
    display_name: str
    scope: str
    access_token_sha256: str

    def __iter__(self) -> Iterator[str]:
        yield self.orcid_id
        yield self.display_name
        yield self.scope
        yield self.access_token_sha256


class OrcidOAuthVerifier:
    """Verifies scholar ORCID identities via OAuth 2.0 code exchange and ORCID v3.0 Public API."""

    def __init__(
        self,
        *,
        http_client: httpx.Client | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._http_client = http_client
        self._settings = settings or get_settings()

    def exchange_authorization_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str | None = None,
    ) -> VerifiedOrcidProfile:
        """Exchange an OAuth authorization code at `{orcid_oauth_token_url}`, validate the returned
        ORCID iD checksum, and hash the bearer token with SHA-256 so raw secrets are never persisted.
        """
        clean_code = code.strip()
        clean_redirect = redirect_uri.strip()
        if not clean_code:
            raise OrcidValidationError("ORCID OAuth authorization code must be non-empty.")
        if not clean_redirect:
            raise OrcidValidationError("ORCID OAuth redirect_uri must be non-empty.")

        client_id = self._settings.orcid_client_id
        client_secret = self._settings.orcid_client_secret
        if self._http_client is None and (not client_id or not client_secret):
            raise OrcidValidationError(
                "ORCID OAuth client credentials (orcid_client_id / orcid_client_secret) are not configured."
            )

        form_data = {
            "client_id": client_id or "",
            "client_secret": client_secret or "",
            "grant_type": "authorization_code",
            "code": clean_code,
            "redirect_uri": clean_redirect,
        }
        if code_verifier and code_verifier.strip():
            form_data["code_verifier"] = code_verifier.strip()
        headers = {
            "Accept": "application/json",
            "User-Agent": self._settings.user_agent,
        }
        token_url = self._settings.orcid_oauth_token_url.rstrip("/")

        try:
            if self._http_client is not None:
                response = self._http_client.post(token_url, data=form_data, headers=headers)
            else:
                with httpx.Client(timeout=self._settings.http_timeout_seconds) as client:
                    response = client.post(token_url, data=form_data, headers=headers)
        except httpx.HTTPError as exc:
            raise OrcidValidationError(f"ORCID OAuth token exchange failed: {exc}") from exc

        if response.status_code != 200:
            raise OrcidValidationError(
                f"ORCID OAuth token endpoint returned HTTP {response.status_code}."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise OrcidValidationError("ORCID OAuth token endpoint returned invalid JSON.") from exc

        if not isinstance(payload, Mapping):
            raise OrcidValidationError("ORCID OAuth token response must be a JSON object.")

        raw_orcid = str(payload.get("orcid") or "").strip()
        normalized_orcid = normalize_and_validate_orcid(raw_orcid)

        raw_access_token = str(payload.get("access_token") or "").strip()
        if not raw_access_token:
            raise OrcidValidationError("ORCID OAuth token response is missing 'access_token'.")
        token_digest = sha256_bytes(raw_access_token.encode("utf-8"))

        display_name = str(payload.get("name") or "").strip() or normalized_orcid
        scope = str(payload.get("scope") or "/authenticate").strip()

        return VerifiedOrcidProfile(
            orcid_id=normalized_orcid,
            display_name=display_name,
            scope=scope,
            access_token_sha256=token_digest,
        )

    def verify_public_orcid_record(self, orcid_id: str) -> dict[str, Any]:
        """Fetch and verify `{orcid_api_base_url}/{normalized}/person` using `Accept: application/orcid+json`."""
        normalized = normalize_and_validate_orcid(orcid_id)
        person_url = f"{self._settings.orcid_api_base_url.rstrip('/')}/{normalized}/person"
        headers = {
            "Accept": "application/orcid+json",
            "User-Agent": self._settings.user_agent,
        }

        try:
            if self._http_client is not None:
                response = self._http_client.get(person_url, headers=headers)
            else:
                with httpx.Client(timeout=self._settings.http_timeout_seconds) as client:
                    response = client.get(person_url, headers=headers)
        except httpx.HTTPError as exc:
            raise OrcidValidationError(
                f"ORCID public record request failed for {normalized}: {exc}"
            ) from exc

        if response.status_code != 200:
            raise OrcidValidationError(
                f"ORCID public record verification for {normalized} failed with HTTP {response.status_code}."
            )

        try:
            record = response.json()
        except ValueError as exc:
            raise OrcidValidationError(
                f"ORCID public API returned malformed JSON for {normalized}."
            ) from exc

        if not isinstance(record, dict):
            raise OrcidValidationError("ORCID public person record must be a JSON object.")

        name_block = record.get("name")
        if isinstance(name_block, Mapping) and name_block.get("path"):
            returned_orcid = normalize_and_validate_orcid(str(name_block["path"]))
            if returned_orcid != normalized:
                raise OrcidValidationError(
                    f"ORCID public record path mismatch: requested {normalized}, got {returned_orcid}."
                )

        return record


# ===========================================================================
# 2. Ed25519 Asymmetric Steward Keys & Cryptographic Attestation Envelopes
# ===========================================================================


def generate_ed25519_keypair_hex() -> tuple[str, str]:
    """Generate a fresh Ed25519 keypair encoded as 64-character lowercase hex `(private_key_hex, public_key_hex)`."""
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    return (
        private_key.private_bytes_raw().hex(),
        public_key.public_bytes_raw().hex(),
    )


class StewardAttestationEnvelope(BaseModel):
    """Immutable, domain-separated Ed25519 cryptographic attestation over a governance mutation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    actor_id: str = Field(min_length=1, max_length=128)
    action: str = Field(min_length=1, max_length=64)
    target_identifier: str = Field(min_length=1, max_length=256)
    payload_sha256: str = Field(min_length=64, max_length=64)
    signed_at: str = Field(min_length=10, max_length=64)
    nonce: str = Field(min_length=16, max_length=96)
    signature_hex: str = Field(min_length=128, max_length=128)


def build_canonical_attestation_bytes(
    *,
    actor_id: str,
    action: str,
    target_identifier: str,
    payload_sha256: str,
    signed_at: str,
    nonce: str,
) -> bytes:
    """Build deterministic RFC 8785 JCS UTF-8 bytes for `SONDERANCE_STEWARD_ATTESTATION_V1` signing."""
    return canonical_json_bytes(
        {
            "domain": STEWARD_ATTESTATION_DOMAIN,
            "actor_id": actor_id,
            "action": action,
            "target_identifier": target_identifier,
            "payload_sha256": payload_sha256,
            "signed_at": signed_at,
            "nonce": nonce,
        }
    )


def _format_utc_iso(dt: datetime) -> str:
    dt_utc = dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return dt_utc.isoformat(timespec="microseconds").replace("+00:00", "Z")


def sign_steward_attestation(
    *,
    private_key_hex: str,
    actor_id: str,
    action: str,
    target_identifier: str,
    payload_sha256: str,
    nonce: str | None = None,
    signed_at: datetime | None = None,
) -> StewardAttestationEnvelope:
    """Sign a canonical governance payload digest with a 32-byte Ed25519 private key."""
    clean_priv_hex = private_key_hex.strip().lower()
    if not _HEX_64_RE.match(clean_priv_hex):
        raise StewardAttestationError(
            "Ed25519 private_key_hex must be a 64-character lowercase hexadecimal string."
        )
    try:
        priv_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(clean_priv_hex))
    except ValueError as exc:
        raise StewardAttestationError("Invalid 32-byte Ed25519 private key.") from exc

    clean_actor = actor_id.strip()
    clean_action = action.strip()
    clean_target = target_identifier.strip()
    clean_digest = payload_sha256.strip().lower()
    if not clean_actor or not clean_action or not clean_target:
        raise StewardAttestationError(
            "actor_id, action, and target_identifier must all be non-empty."
        )
    if not _HEX_64_RE.match(clean_digest):
        raise StewardAttestationError(
            "payload_sha256 must be a 64-character lowercase hexadecimal SHA-256 digest."
        )

    effective_nonce = nonce if nonce is not None else secrets.token_hex(16)
    if len(effective_nonce) < 16 or len(effective_nonce) > 96:
        raise StewardAttestationError("Attestation nonce must be between 16 and 96 characters.")

    ts = signed_at if signed_at is not None else datetime.now(UTC)
    signed_at_iso = _format_utc_iso(ts)

    message_bytes = build_canonical_attestation_bytes(
        actor_id=clean_actor,
        action=clean_action,
        target_identifier=clean_target,
        payload_sha256=clean_digest,
        signed_at=signed_at_iso,
        nonce=effective_nonce,
    )
    signature_hex = priv_key.sign(message_bytes).hex()

    return StewardAttestationEnvelope(
        actor_id=clean_actor,
        action=clean_action,
        target_identifier=clean_target,
        payload_sha256=clean_digest,
        signed_at=signed_at_iso,
        nonce=effective_nonce,
        signature_hex=signature_hex,
    )


def register_steward_identity(
    session: Session,
    *,
    actor_id: str,
    display_label: str,
    ed25519_public_key_hex: str,
    attestation_mode: str = StewardAttestationMode.PSEUDONYMOUS_STEWARD_KEY.value,
    orcid_id: str | None = None,
    orcid_verified: bool = False,
    communities: Sequence[str] = (),
    roles: Sequence[str] = (),
    affiliation_institution: str | None = None,
) -> StewardIdentity:
    """Register a contributor/reviewer `StewardIdentity` with validated Ed25519 public key and optional ORCID iD,
    and append `STEWARD_REGISTERED` to the immutable `GovernanceAuditEvent` hash chain.
    """
    clean_actor = actor_id.strip()
    clean_label = display_label.strip()
    if not clean_actor:
        raise StewardAttestationError("actor_id must be non-empty.")
    if not clean_label:
        raise StewardAttestationError("display_label must be non-empty.")

    if attestation_mode not in VALID_REGISTERED_ATTESTATION_MODES:
        raise StewardAttestationError(
            f"Unsupported attestation_mode {attestation_mode!r}; expected one of "
            f"{sorted(VALID_REGISTERED_ATTESTATION_MODES)}."
        )

    normalized_orcid: str | None = None
    if orcid_id is not None and orcid_id.strip():
        normalized_orcid = normalize_and_validate_orcid(orcid_id)

    if attestation_mode == StewardAttestationMode.ORCID_VERIFIED.value and normalized_orcid is None:
        raise OrcidValidationError(
            "attestation_mode='ORCID_VERIFIED' requires a valid ORCID iD."
        )

    clean_pub_hex = ed25519_public_key_hex.strip().lower()
    if not _HEX_64_RE.match(clean_pub_hex):
        raise StewardAttestationError(
            "ed25519_public_key_hex must be a 64-character hexadecimal string representing 32 raw bytes."
        )
    pub_bytes = bytes.fromhex(clean_pub_hex)
    try:
        Ed25519PublicKey.from_public_bytes(pub_bytes)
    except ValueError as exc:
        raise StewardAttestationError("Invalid 32-byte Ed25519 public key.") from exc

    key_fingerprint = sha256_bytes(pub_bytes)

    if (
        session.scalar(select(StewardIdentity.id).where(StewardIdentity.actor_id == clean_actor))
        is not None
    ):
        raise StewardAttestationError(f"Steward actor_id {clean_actor!r} is already registered.")

    if (
        session.scalar(
            select(StewardIdentity.id).where(
                StewardIdentity.ed25519_public_key_hex == clean_pub_hex
            )
        )
        is not None
    ):
        raise StewardAttestationError(
            "Ed25519 public key is already registered to an existing StewardIdentity."
        )

    if (
        normalized_orcid is not None
        and session.scalar(
            select(StewardIdentity.id).where(StewardIdentity.orcid_id == normalized_orcid)
        )
        is not None
    ):
        raise StewardAttestationError(
            f"ORCID iD {normalized_orcid} is already bound to an existing StewardIdentity."
        )

    now = datetime.now(UTC)
    verified_at = (
        now
        if normalized_orcid is not None
        and (orcid_verified or attestation_mode == StewardAttestationMode.ORCID_VERIFIED.value)
        else None
    )
    clean_communities = [c.strip() for c in communities if c.strip()]
    clean_roles = [r.strip() for r in roles if r.strip()]
    clean_affil = affiliation_institution.strip() if affiliation_institution else None

    identity = StewardIdentity(
        id=new_uuid7(),
        actor_id=clean_actor,
        display_label=clean_label,
        attestation_mode=attestation_mode,
        orcid_id=normalized_orcid,
        orcid_verified_at=verified_at,
        ed25519_public_key_hex=clean_pub_hex,
        communities_json=clean_communities,
        roles_json=clean_roles,
        affiliation_institution=clean_affil,
        key_fingerprint_sha256=key_fingerprint,
        registered_at=now,
    )
    session.add(identity)
    session.flush()

    registration_metadata: dict[str, Any] = {
        "display_label": clean_label,
        "orcid_id": normalized_orcid,
        "orcid_verified": verified_at is not None,
        "key_fingerprint_sha256": key_fingerprint,
        "communities": clean_communities,
        "roles": clean_roles,
        "affiliation_institution": clean_affil,
    }
    append_governance_audit_event(
        session,
        event_type=GovernanceAuditEventType.STEWARD_REGISTERED.value,
        actor_id=clean_actor,
        attestation_mode=attestation_mode,
        payload_sha256=canonical_sha256(
            {
                "actor_id": clean_actor,
                "attestation_mode": attestation_mode,
                **registration_metadata,
            }
        ),
        metadata=registration_metadata,
    )
    return identity


def revoke_steward_identity(
    session: Session,
    *,
    actor_id: str,
    reason: str,
    revoked_by: str,
) -> StewardIdentity:
    """Revoke a `StewardIdentity` so future attestations under its key are rejected, and append `STEWARD_REVOKED`."""
    clean_actor = actor_id.strip()
    clean_reason = reason.strip()
    clean_revoker = revoked_by.strip()
    if not clean_actor:
        raise StewardAttestationError("actor_id must be non-empty.")
    if not clean_reason:
        raise StewardAttestationError("Revocation reason must be non-empty.")
    if not clean_revoker:
        raise StewardAttestationError("revoked_by must be non-empty.")

    identity = session.scalar(
        select(StewardIdentity).where(StewardIdentity.actor_id == clean_actor)
    )
    if identity is None:
        raise StewardAttestationError(f"StewardIdentity {clean_actor!r} not found.")
    if identity.revoked_at is not None:
        raise StewardAttestationError(f"StewardIdentity {clean_actor!r} is already revoked.")

    now = datetime.now(UTC)
    identity.revoked_at = now
    identity.revocation_reason = clean_reason[:256]
    session.flush()

    revocation_meta: dict[str, Any] = {
        "revoked_actor_id": identity.actor_id,
        "revoked_by": clean_revoker,
        "reason": identity.revocation_reason,
        "key_fingerprint_sha256": identity.key_fingerprint_sha256,
    }
    append_governance_audit_event(
        session,
        event_type=GovernanceAuditEventType.STEWARD_REVOKED.value,
        actor_id=clean_revoker,
        attestation_mode=identity.attestation_mode,
        payload_sha256=canonical_sha256(revocation_meta),
        metadata=revocation_meta,
    )
    return identity


def verify_steward_attestation(
    session: Session,
    envelope: StewardAttestationEnvelope,
    *,
    expected_actor_id: str,
    expected_action: str,
    expected_payload_sha256: str,
    expected_target_identifier: str | None = None,
    now: datetime | None = None,
    max_clock_skew_seconds: int = 900,
) -> StewardIdentity:
    """Cryptographically verify an Ed25519 `StewardAttestationEnvelope` against registered key state,
    expected action/payload/target bindings, clock-skew bounds, and historical nonce replay log.
    """
    clean_expected_actor = expected_actor_id.strip()
    if envelope.actor_id.strip() != clean_expected_actor:
        raise StewardAttestationError(
            f"Attestation actor_id {envelope.actor_id!r} does not match expected actor {clean_expected_actor!r}."
        )
    if envelope.action != expected_action:
        raise StewardAttestationError(
            f"Attestation action {envelope.action!r} does not match expected action {expected_action!r}."
        )
    if envelope.payload_sha256.lower() != expected_payload_sha256.lower():
        raise StewardAttestationError(
            "Attestation payload_sha256 mismatch: signed digest does not match canonical action payload."
        )
    if (
        expected_target_identifier is not None
        and envelope.target_identifier != expected_target_identifier
    ):
        raise StewardAttestationError(
            f"Attestation target_identifier {envelope.target_identifier!r} does not match "
            f"expected target {expected_target_identifier!r}."
        )
    if len(envelope.nonce) < 16 or len(envelope.nonce) > 96:
        raise StewardAttestationError("Attestation nonce must be between 16 and 96 characters.")
    if not _HEX_128_RE.match(envelope.signature_hex):
        raise StewardAttestationError(
            "Attestation signature_hex must be a 128-character lowercase hexadecimal Ed25519 signature."
        )

    identity = session.scalar(
        select(StewardIdentity).where(StewardIdentity.actor_id == clean_expected_actor)
    )
    if identity is None:
        raise StewardAttestationError(
            f"StewardIdentity {clean_expected_actor!r} is not registered."
        )
    if identity.revoked_at is not None:
        raise StewardAttestationError(
            f"StewardIdentity {clean_expected_actor!r} has been revoked: {identity.revocation_reason}."
        )

    try:
        parsed_signed_at = datetime.fromisoformat(envelope.signed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise StewardAttestationError(
            f"Invalid ISO-8601 signed_at timestamp {envelope.signed_at!r}."
        ) from exc
    if parsed_signed_at.tzinfo is None:
        raise StewardAttestationError(
            "Attestation signed_at timestamp must include an explicit UTC timezone."
        )

    ref_now = now if now is not None else datetime.now(UTC)
    ref_now_utc = ref_now.astimezone(UTC) if ref_now.tzinfo is not None else ref_now.replace(tzinfo=UTC)
    skew_seconds = abs((ref_now_utc - parsed_signed_at.astimezone(UTC)).total_seconds())
    if skew_seconds > max_clock_skew_seconds:
        raise StewardAttestationError(
            f"Attestation signed_at clock skew ({skew_seconds:.1f}s) exceeds maximum allowed "
            f"{max_clock_skew_seconds}s window."
        )

    replayed_event_id = session.scalar(
        select(GovernanceAuditEvent.id).where(GovernanceAuditEvent.signed_nonce == envelope.nonce)
    )
    if replayed_event_id is not None:
        raise StewardAttestationError(
            f"Attestation replay rejected: nonce {envelope.nonce!r} was already consumed."
        )

    try:
        pub_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(identity.ed25519_public_key_hex))
        sig_bytes = bytes.fromhex(envelope.signature_hex)
    except ValueError as exc:
        raise StewardAttestationError("Malformed Ed25519 key or signature hex bytes.") from exc

    canonical_bytes = build_canonical_attestation_bytes(
        actor_id=envelope.actor_id,
        action=envelope.action,
        target_identifier=envelope.target_identifier,
        payload_sha256=envelope.payload_sha256,
        signed_at=envelope.signed_at,
        nonce=envelope.nonce,
    )
    try:
        pub_key.verify(sig_bytes, canonical_bytes)
    except InvalidSignature as exc:
        raise StewardAttestationError(
            "Ed25519 cryptographic signature verification failed for steward attestation."
        ) from exc

    return identity


# ===========================================================================
# 3. Immutable SHA-256 Hash-Chained `GovernanceAuditEvent` Ledger
# ===========================================================================


@dataclass(frozen=True, slots=True)
class GovernanceAuditVerificationReport:
    """Verification report produced by auditing the contiguous SHA-256 governance event chain."""

    is_valid: bool
    checked_event_count: int
    head_event_sha256: str
    first_broken_sequence: int | None = None
    violation_detail: str | None = None


def _compute_governance_audit_event_sha256(
    *,
    sequence_number: int,
    event_type: str,
    actor_id: str,
    target_ark_id: str | None,
    attestation_mode: str,
    ed25519_signature_hex: str | None,
    signed_nonce: str | None,
    payload_sha256: str,
    event_metadata: Mapping[str, Any],
    prev_event_sha256: str,
    occurred_at: datetime,
) -> str:
    return canonical_sha256(
        {
            "domain": GOVERNANCE_AUDIT_CHAIN_DOMAIN,
            "sequence_number": sequence_number,
            "event_type": event_type,
            "actor_id": actor_id,
            "target_ark_id": target_ark_id,
            "attestation_mode": attestation_mode,
            "ed25519_signature_hex": ed25519_signature_hex,
            "signed_nonce": signed_nonce,
            "payload_sha256": payload_sha256,
            "event_metadata": dict(event_metadata),
            "prev_event_sha256": prev_event_sha256,
            "occurred_at": _format_utc_iso(occurred_at),
        }
    )


def append_governance_audit_event(
    session: Session,
    *,
    event_type: str,
    actor_id: str,
    payload_sha256: str,
    target_ark_id: str | None = None,
    attestation_mode: str = StewardAttestationMode.UNATTESTED_DEV_LOCAL.value,
    ed25519_signature_hex: str | None = None,
    signed_nonce: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> GovernanceAuditEvent:
    """Append an immutable SHA-256 hash-chained event linking to the prior head `GovernanceAuditEvent`."""
    clean_event_type = event_type.strip()
    clean_actor = actor_id.strip()
    clean_payload_sha = payload_sha256.strip().lower()
    if not clean_event_type or not clean_actor:
        raise GovernanceWorkflowError("Audit event requires non-empty event_type and actor_id.")
    if not _HEX_64_RE.match(clean_payload_sha):
        raise GovernanceWorkflowError(
            "Audit event payload_sha256 must be a 64-character lowercase hexadecimal SHA-256 digest."
        )

    latest = session.scalar(
        select(GovernanceAuditEvent)
        .order_by(GovernanceAuditEvent.sequence_number.desc())
        .limit(1)
    )
    prev_sha = latest.event_sha256 if latest is not None else GENESIS_AUDIT_PREV_SHA256
    next_seq = (latest.sequence_number + 1) if latest is not None else 1

    occurred_at = datetime.now(UTC)
    meta_dict = dict(metadata) if metadata is not None else {}

    event_sha = _compute_governance_audit_event_sha256(
        sequence_number=next_seq,
        event_type=clean_event_type,
        actor_id=clean_actor,
        target_ark_id=target_ark_id,
        attestation_mode=attestation_mode,
        ed25519_signature_hex=ed25519_signature_hex,
        signed_nonce=signed_nonce,
        payload_sha256=clean_payload_sha,
        event_metadata=meta_dict,
        prev_event_sha256=prev_sha,
        occurred_at=occurred_at,
    )

    event_row = GovernanceAuditEvent(
        id=new_uuid7(),
        sequence_number=next_seq,
        event_type=clean_event_type,
        actor_id=clean_actor,
        target_ark_id=target_ark_id,
        attestation_mode=attestation_mode,
        ed25519_signature_hex=ed25519_signature_hex,
        signed_nonce=signed_nonce,
        payload_sha256=clean_payload_sha,
        event_metadata_json=meta_dict,
        prev_event_sha256=prev_sha,
        event_sha256=event_sha,
        occurred_at=occurred_at,
    )
    session.add(event_row)
    session.flush()
    return event_row


def verify_governance_audit_chain(session: Session) -> GovernanceAuditVerificationReport:
    """Verify contiguous sequence numbering (`1..N`), exact `prev_event_sha256` linkage from genesis
    (`"0" * 64`), and recomputed canonical `event_sha256` integrity across all `GovernanceAuditEvent` rows.
    """
    events = list(
        session.scalars(
            select(GovernanceAuditEvent)
            .order_by(GovernanceAuditEvent.sequence_number.asc())
            .execution_options(populate_existing=True)
        ).all()
    )
    if not events:
        return GovernanceAuditVerificationReport(
            is_valid=True,
            checked_event_count=0,
            head_event_sha256=GENESIS_AUDIT_PREV_SHA256,
            first_broken_sequence=None,
            violation_detail=None,
        )

    expected_prev_sha = GENESIS_AUDIT_PREV_SHA256
    for expected_seq, ev in enumerate(events, start=1):
        if ev.sequence_number != expected_seq:
            return GovernanceAuditVerificationReport(
                is_valid=False,
                checked_event_count=expected_seq,
                head_event_sha256=expected_prev_sha,
                first_broken_sequence=expected_seq,
                violation_detail=(
                    f"Non-contiguous audit sequence: expected sequence_number={expected_seq}, "
                    f"found {ev.sequence_number} (possible row deletion or insertion tamper)."
                ),
            )

        if ev.prev_event_sha256 != expected_prev_sha:
            return GovernanceAuditVerificationReport(
                is_valid=False,
                checked_event_count=expected_seq,
                head_event_sha256=expected_prev_sha,
                first_broken_sequence=ev.sequence_number,
                violation_detail=(
                    f"Broken hash chain link at sequence_number={ev.sequence_number}: "
                    f"expected prev_event_sha256={expected_prev_sha}, found {ev.prev_event_sha256}."
                ),
            )

        recomputed_sha = _compute_governance_audit_event_sha256(
            sequence_number=ev.sequence_number,
            event_type=ev.event_type,
            actor_id=ev.actor_id,
            target_ark_id=ev.target_ark_id,
            attestation_mode=ev.attestation_mode,
            ed25519_signature_hex=ev.ed25519_signature_hex,
            signed_nonce=ev.signed_nonce,
            payload_sha256=ev.payload_sha256,
            event_metadata=ev.event_metadata_json or {},
            prev_event_sha256=ev.prev_event_sha256,
            occurred_at=ev.occurred_at,
        )
        if recomputed_sha != ev.event_sha256:
            return GovernanceAuditVerificationReport(
                is_valid=False,
                checked_event_count=expected_seq,
                head_event_sha256=expected_prev_sha,
                first_broken_sequence=ev.sequence_number,
                violation_detail=(
                    f"Tampered audit event payload at sequence_number={ev.sequence_number}: "
                    f"stored event_sha256={ev.event_sha256} != recomputed {recomputed_sha}."
                ),
            )

        expected_prev_sha = ev.event_sha256

    return GovernanceAuditVerificationReport(
        is_valid=True,
        checked_event_count=len(events),
        head_event_sha256=expected_prev_sha,
        first_broken_sequence=None,
        violation_detail=None,
    )
