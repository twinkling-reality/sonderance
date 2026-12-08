"""Comprehensive unit and adversarial red-team tests for:
- ISO/IEC 7064:2003 MOD 11-2 ORCID iD Checksum Validation & `OrcidOAuthVerifier`
- Ed25519 Asymmetric Steward Keys, Registration, Revocation, Domain-Separated Envelopes,
  Replay Nonce Protection, Clock-Skew Expiry, and Payload Tamper Rejection
- Cryptographically Attested Collective Intelligence Workflows (`require_steward_attestation=True`)
- Sybil / Sockpuppet Shared-ORCID & Shared-Key Self-Review and Duplicate-Review Blocking
- Immutable SHA-256 Hash-Chained `GovernanceAuditEvent` Ledger & SQL Tamper/Deletion Detection.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from sonderance.community import (
    GENESIS_AUDIT_PREV_SHA256,
    ContributionType,
    DuplicateReviewError,
    GovernanceAttestationAction,
    GovernanceAuditEventType,
    GovernanceWorkflowError,
    OrcidOAuthVerifier,
    OrcidValidationError,
    ReviewDecision,
    SelfReviewForbiddenError,
    StewardAttestationEnvelope,
    StewardAttestationError,
    StewardAttestationMode,
    adjudicate_contribution_quorum,
    compute_assertion_revision_payload_sha256,
    compute_contribution_payload_sha256,
    compute_orcid_check_digit,
    compute_quorum_adjudication_payload_sha256,
    compute_review_payload_sha256,
    generate_ed25519_keypair_hex,
    normalize_and_validate_orcid,
    register_steward_identity,
    revise_assertion_version,
    revoke_steward_identity,
    sign_steward_attestation,
    submit_contribution,
    submit_contribution_review,
    verify_governance_audit_chain,
    verify_steward_attestation,
)
from sonderance.config import Settings, get_settings
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, sha256_bytes
from sonderance.kernel.models import (
    Assertion,
    Entity,
    EvidenceSpan,
    GovernanceAuditEvent,
    SourceArtifact,
)


def _make_session() -> Session:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    factory = build_session_factory(engine)
    return factory()


def _seed_entity_and_span(session: Session) -> tuple[Entity, EvidenceSpan]:
    ent = Entity(
        ark_id=mint_ark(ArkObjectKind.ENTITY, "manzanar-coop"),
        entity_type="INSTITUTION",
        canonical_label="Manzanar Cooperative Enterprises",
    )
    src = SourceArtifact(
        ark_id=mint_ark(ArkObjectKind.SOURCE, "mfp-1943-ledger"),
        uri="https://www.loc.gov/item/mfp-1943-ledger",
        title="Manzanar Cooperative Audit Report, 1943",
        source_type="LEDGER",
        reported_edtf="1943-08-12",
        content_sha256="a" * 64,
    )
    session.add_all([ent, src])
    session.flush()

    span = EvidenceSpan(
        ark_id=mint_ark(ArkObjectKind.SPAN, "mfp-1943-span-1"),
        source_id=src.id,
        exact_quote="Cooperative membership reached 6,840 camp residents by August 1943.",
        span_sha256="b" * 64,
    )
    session.add(span)
    session.flush()
    return ent, span


# ===========================================================================
# 1. ISO/IEC 7064:2003 MOD 11-2 ORCID Validation & OAuth Verification
# ===========================================================================


def test_orcid_iso7064_mod_11_2_checksum_and_url_normalization() -> None:
    assert issubclass(OrcidValidationError, GovernanceWorkflowError)
    assert issubclass(StewardAttestationError, GovernanceWorkflowError)

    # Numeric check digit ('7') and 'X' check digit ('10')
    assert compute_orcid_check_digit("000000021825009") == "7"
    assert compute_orcid_check_digit("000000021694233") == "X"

    assert normalize_and_validate_orcid("0000-0002-1825-0097") == "0000-0002-1825-0097"
    assert normalize_and_validate_orcid("  0000-0002-1694-233X  ") == "0000-0002-1694-233X"
    assert normalize_and_validate_orcid("0000-0002-1694-233x") == "0000-0002-1694-233X"
    assert (
        normalize_and_validate_orcid("https://orcid.org/0000-0002-1825-0097")
        == "0000-0002-1825-0097"
    )
    assert (
        normalize_and_validate_orcid("http://orcid.org/0000-0002-1694-233X")
        == "0000-0002-1694-233X"
    )

    # Reject bad checksums
    with pytest.raises(OrcidValidationError, match="checksum"):
        normalize_and_validate_orcid("0000-0002-1825-0098")
    with pytest.raises(OrcidValidationError, match="checksum"):
        normalize_and_validate_orcid("0000-0002-1694-2330")

    # Reject malformed syntax, non-ORCID domains, and invalid base digit lengths
    for bad_raw in (
        "",
        "0000000218250097",
        "0000-0002-1825-009",
        "https://attacker.example/0000-0002-1825-0097",
        "ABCD-0002-1825-0097",
    ):
        with pytest.raises(OrcidValidationError):
            normalize_and_validate_orcid(bad_raw)

    with pytest.raises(OrcidValidationError):
        compute_orcid_check_digit("12345")


def test_orcid_oauth_verifier_with_mock_transport_never_retains_raw_bearer_token() -> None:
    raw_secret_bearer = "orcid-secret-bearer-token-do-not-persist-998877"
    expected_token_sha = sha256_bytes(raw_secret_bearer.encode("utf-8"))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and str(request.url) == "https://orcid.org/oauth/token":
            body_text = request.content.decode("utf-8")
            if "code=bad-checksum-code" in body_text:
                return httpx.Response(
                    200,
                    json={
                        "access_token": raw_secret_bearer,
                        "orcid": "0000-0002-1825-0090",  # invalid MOD 11-2 checksum
                        "name": "Forged Checksum User",
                        "scope": "/authenticate",
                    },
                )
            if "code=valid-auth-code" in body_text:
                return httpx.Response(
                    200,
                    json={
                        "access_token": raw_secret_bearer,
                        "token_type": "bearer",
                        "orcid": "0000-0002-1694-233X",
                        "name": "Dr. Josiah S. Carberry",
                        "scope": "/authenticate",
                    },
                )
            return httpx.Response(401, json={"error": "invalid_grant"})

        if (
            request.method == "GET"
            and str(request.url) == "https://pub.orcid.org/v3.0/0000-0002-1694-233X/person"
        ):
            assert request.headers.get("accept") == "application/orcid+json"
            return httpx.Response(
                200,
                json={
                    "name": {
                        "given-names": {"value": "Josiah"},
                        "family-name": {"value": "Carberry"},
                        "path": "0000-0002-1694-233X",
                    }
                },
            )
        return httpx.Response(404, json={"error": "not_found"})

    settings = Settings(
        env="testing",
        orcid_client_id="APP-SONDERANCE01",
        orcid_client_secret="client-secret-xyz",
    )
    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    verifier = OrcidOAuthVerifier(http_client=mock_client, settings=settings)

    profile = verifier.exchange_authorization_code(
        code="valid-auth-code",
        redirect_uri="https://sonderance.org/auth/orcid/callback",
    )
    assert profile.orcid_id == "0000-0002-1694-233X"
    assert profile.display_name == "Dr. Josiah S. Carberry"
    assert profile.scope == "/authenticate"
    assert profile.access_token_sha256 == expected_token_sha
    assert raw_secret_bearer not in repr(profile)
    assert tuple(profile) == (
        "0000-0002-1694-233X",
        "Dr. Josiah S. Carberry",
        "/authenticate",
        expected_token_sha,
    )

    person_doc = verifier.verify_public_orcid_record("https://orcid.org/0000-0002-1694-233X")
    assert person_doc["name"]["family-name"]["value"] == "Carberry"

    # Bad ORCID checksum returned by upstream OAuth response is rejected
    with pytest.raises(OrcidValidationError, match="checksum"):
        verifier.exchange_authorization_code(
            code="bad-checksum-code",
            redirect_uri="https://sonderance.org/auth/orcid/callback",
        )

    # Failed OAuth exchange HTTP status is rejected
    with pytest.raises(OrcidValidationError, match="HTTP 401"):
        verifier.exchange_authorization_code(
            code="expired-code",
            redirect_uri="https://sonderance.org/auth/orcid/callback",
        )


# ===========================================================================
# 2. Ed25519 Keygen, Registration, Signing, Tamper/Replay/Skew/Revocation
# ===========================================================================


def test_ed25519_steward_attestation_tamper_replay_clock_skew_and_revocation() -> None:
    with _make_session() as session:
        priv_hex, pub_hex = generate_ed25519_keypair_hex()
        other_priv_hex, _other_pub_hex = generate_ed25519_keypair_hex()
        assert len(priv_hex) == 64
        assert len(pub_hex) == 64

        # ORCID_VERIFIED requires valid ORCID iD
        with pytest.raises(OrcidValidationError):
            register_steward_identity(
                session,
                actor_id="missing_orcid_scholar",
                display_label="Scholar Without ORCID",
                ed25519_public_key_hex=pub_hex,
                attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
                orcid_id=None,
            )

        steward = register_steward_identity(
            session,
            actor_id="dr_mei_lin_archivist",
            display_label="Dr. Mei Lin",
            ed25519_public_key_hex=pub_hex,
            attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
            orcid_id="https://orcid.org/0000-0002-1825-0097",
            orcid_verified=True,
            communities=["chinese-historical-society"],
            roles=["STEWARD", "REVIEWER"],
            affiliation_institution="University Archival Special Collections",
        )
        assert steward.orcid_id == "0000-0002-1825-0097"
        assert steward.orcid_verified_at is not None
        assert len(steward.key_fingerprint_sha256) == 64

        payload_sha = canonical_sha256({"claim": "Primary ledger verified", "folio": "12A"})
        fixed_now = datetime(2026, 12, 8, 15, 0, 0, tzinfo=UTC)

        valid_env = sign_steward_attestation(
            private_key_hex=priv_hex,
            actor_id="dr_mei_lin_archivist",
            action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
            target_identifier="EVIDENCE_SUBMISSION",
            payload_sha256=payload_sha,
            nonce="unique_nonce_alpha_0001",
            signed_at=fixed_now,
        )
        verified_id = verify_steward_attestation(
            session,
            valid_env,
            expected_actor_id="dr_mei_lin_archivist",
            expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
            expected_payload_sha256=payload_sha,
            expected_target_identifier="EVIDENCE_SUBMISSION",
            now=fixed_now + timedelta(seconds=120),
        )
        assert verified_id.id == steward.id

        # 1. Tampered payload rejection (both caller payload mismatch and forged envelope digest)
        tampered_sha = canonical_sha256({"claim": "Tampered claim", "folio": "99Z"})
        with pytest.raises(StewardAttestationError, match="payload_sha256"):
            verify_steward_attestation(
                session,
                valid_env,
                expected_actor_id="dr_mei_lin_archivist",
                expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                expected_payload_sha256=tampered_sha,
                now=fixed_now,
            )

        forged_env = StewardAttestationEnvelope(
            actor_id=valid_env.actor_id,
            action=valid_env.action,
            target_identifier=valid_env.target_identifier,
            payload_sha256=tampered_sha,
            signed_at=valid_env.signed_at,
            nonce=valid_env.nonce,
            signature_hex=valid_env.signature_hex,
        )
        with pytest.raises(StewardAttestationError, match="signature verification failed"):
            verify_steward_attestation(
                session,
                forged_env,
                expected_actor_id="dr_mei_lin_archivist",
                expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                expected_payload_sha256=tampered_sha,
                now=fixed_now,
            )

        # 2. Wrong private key signature rejection
        wrong_key_env = sign_steward_attestation(
            private_key_hex=other_priv_hex,
            actor_id="dr_mei_lin_archivist",
            action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
            target_identifier="EVIDENCE_SUBMISSION",
            payload_sha256=payload_sha,
            signed_at=fixed_now,
        )
        with pytest.raises(StewardAttestationError, match="signature verification failed"):
            verify_steward_attestation(
                session,
                wrong_key_env,
                expected_actor_id="dr_mei_lin_archivist",
                expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                expected_payload_sha256=payload_sha,
                now=fixed_now,
            )

        # 3. Clock-skew expiry rejection (stale past & far future)
        with pytest.raises(StewardAttestationError, match="clock skew"):
            verify_steward_attestation(
                session,
                valid_env,
                expected_actor_id="dr_mei_lin_archivist",
                expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                expected_payload_sha256=payload_sha,
                now=fixed_now + timedelta(seconds=1200),
                max_clock_skew_seconds=900,
            )
        with pytest.raises(StewardAttestationError, match="clock skew"):
            verify_steward_attestation(
                session,
                valid_env,
                expected_actor_id="dr_mei_lin_archivist",
                expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                expected_payload_sha256=payload_sha,
                now=fixed_now - timedelta(seconds=1200),
                max_clock_skew_seconds=900,
            )

        # 4. Replay nonce rejection once recorded in GovernanceAuditEvent
        contrib_payload: dict[str, Any] = {"note": "Archival finding aid"}
        c_sha = compute_contribution_payload_sha256(
            contribution_type=ContributionType.SOURCE_DISCOVERY,
            contributor_id="dr_mei_lin_archivist",
            payload=contrib_payload,
        )
        first_use_env = sign_steward_attestation(
            private_key_hex=priv_hex,
            actor_id="dr_mei_lin_archivist",
            action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
            target_identifier="SOURCE_DISCOVERY",
            payload_sha256=c_sha,
            nonce="replay_test_nonce_99998888",
        )
        submit_contribution(
            session,
            contribution_type=ContributionType.SOURCE_DISCOVERY,
            contributor_id="dr_mei_lin_archivist",
            payload=contrib_payload,
            attestation=first_use_env,
        )

        # Exact replay or new signature reusing the same nonce must be rejected!
        with pytest.raises(StewardAttestationError, match="replay"):
            submit_contribution(
                session,
                contribution_type=ContributionType.SOURCE_DISCOVERY,
                contributor_id="dr_mei_lin_archivist",
                payload=contrib_payload,
                attestation=first_use_env,
            )

        reused_nonce_env = sign_steward_attestation(
            private_key_hex=priv_hex,
            actor_id="dr_mei_lin_archivist",
            action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
            target_identifier="SOURCE_DISCOVERY",
            payload_sha256=c_sha,
            nonce="replay_test_nonce_99998888",
        )
        with pytest.raises(StewardAttestationError, match="replay"):
            verify_steward_attestation(
                session,
                reused_nonce_env,
                expected_actor_id="dr_mei_lin_archivist",
                expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                expected_payload_sha256=c_sha,
            )

        # 5. Revoked key rejection
        revoked = revoke_steward_identity(
            session,
            actor_id="dr_mei_lin_archivist",
            reason="Key rotation after workstation replacement",
            revoked_by="security_council_lead",
        )
        assert revoked.revoked_at is not None

        post_revoke_env = sign_steward_attestation(
            private_key_hex=priv_hex,
            actor_id="dr_mei_lin_archivist",
            action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
            target_identifier="SOURCE_DISCOVERY",
            payload_sha256=c_sha,
        )
        with pytest.raises(StewardAttestationError, match="revoked"):
            submit_contribution(
                session,
                contribution_type=ContributionType.SOURCE_DISCOVERY,
                contributor_id="dr_mei_lin_archivist",
                payload=contrib_payload,
                attestation=post_revoke_env,
            )


# ===========================================================================
# 3. `require_steward_attestation=True` Enforcement & Full Lifecycle
# ===========================================================================


def test_require_steward_attestation_blocks_unattested_writes_and_verifies_signed_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SONDERANCE_REQUIRE_STEWARD_ATTESTATION", "true")
    get_settings.cache_clear()
    try:
        assert get_settings().require_steward_attestation is True

        with _make_session() as session:
            ent, span = _seed_entity_and_span(session)

            c_priv, c_pub = generate_ed25519_keypair_hex()
            r1_priv, r1_pub = generate_ed25519_keypair_hex()
            r2_priv, r2_pub = generate_ed25519_keypair_hex()

            register_steward_identity(
                session,
                actor_id="contributor_steward",
                display_label="Contributor Steward",
                ed25519_public_key_hex=c_pub,
                attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
                orcid_id="0000-0002-1825-0097",
                orcid_verified=True,
            )
            register_steward_identity(
                session,
                actor_id="reviewer_steward_1",
                display_label="Reviewer Steward 1",
                ed25519_public_key_hex=r1_pub,
                attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
                orcid_id="0000-0002-1694-233X",
                orcid_verified=True,
            )
            register_steward_identity(
                session,
                actor_id="reviewer_steward_2",
                display_label="Reviewer Steward 2",
                ed25519_public_key_hex=r2_pub,
                attestation_mode=StewardAttestationMode.INSTITUTIONAL_ROLE.value,
                affiliation_institution="Densho Digital Repository Partner",
            )

            contrib_payload: dict[str, Any] = {
                "subject_entity_id": str(ent.id),
                "predicate": "cooperative_membership_count",
                "summary_statement": "Manzanar Cooperative membership reached 6,840 residents in August 1943.",
                "valid_edtf": "1943-08",
                "evidence_span_ids": [str(span.id)],
            }

            # 1. Unattested contribution write blocked!
            with pytest.raises(StewardAttestationError, match="require_steward_attestation"):
                submit_contribution(
                    session,
                    contribution_type=ContributionType.TESTIMONY_SUBMISSION,
                    contributor_id="contributor_steward",
                    risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
                    payload=contrib_payload,
                )

            # Attested contribution succeeds
            c_digest = compute_contribution_payload_sha256(
                contribution_type=ContributionType.TESTIMONY_SUBMISSION,
                contributor_id="contributor_steward",
                payload=contrib_payload,
            )
            c_att = sign_steward_attestation(
                private_key_hex=c_priv,
                actor_id="contributor_steward",
                action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                target_identifier="TESTIMONY_SUBMISSION",
                payload_sha256=c_digest,
            )
            contrib = submit_contribution(
                session,
                contribution_type=ContributionType.TESTIMONY_SUBMISSION,
                contributor_id="contributor_steward",
                risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
                payload=contrib_payload,
                attestation=c_att,
            )

            # 2. Unattested review write blocked!
            with pytest.raises(StewardAttestationError, match="require_steward_attestation"):
                submit_contribution_review(
                    session,
                    contribution_id=contrib.id,
                    reviewer_id="reviewer_steward_1",
                    decision=ReviewDecision.APPROVE,
                    evidentiary_rationale="Verified against August 1943 cooperative audit report.",
                )

            # Attested reviews #1 and #2 succeed
            rev1_rationale = "Verified against August 1943 cooperative audit report."
            r1_digest = compute_review_payload_sha256(
                contribution_id=contrib.id,
                reviewer_id="reviewer_steward_1",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=rev1_rationale,
            )
            r1_att = sign_steward_attestation(
                private_key_hex=r1_priv,
                actor_id="reviewer_steward_1",
                action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
                target_identifier=contrib.ark_id,
                payload_sha256=r1_digest,
            )
            submit_contribution_review(
                session,
                contribution_id=contrib.id,
                reviewer_id="reviewer_steward_1",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=rev1_rationale,
                reviewer_expertise_tags=["japanese_american_history"],
                attestation=r1_att,
            )

            rev2_rationale = "Independent check of Block 14 cooperative membership ledger."
            r2_digest = compute_review_payload_sha256(
                contribution_id=contrib.id,
                reviewer_id="reviewer_steward_2",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=rev2_rationale,
            )
            r2_att = sign_steward_attestation(
                private_key_hex=r2_priv,
                actor_id="reviewer_steward_2",
                action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
                target_identifier=str(contrib.id),
                payload_sha256=r2_digest,
            )
            submit_contribution_review(
                session,
                contribution_id=contrib.id,
                reviewer_id="reviewer_steward_2",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=rev2_rationale,
                reviewer_expertise_tags=["archival_ledgers"],
                attestation=r2_att,
            )

            # 3. Unattested quorum adjudication blocked!
            with pytest.raises(StewardAttestationError, match="require_steward_attestation"):
                adjudicate_contribution_quorum(session, contribution_id=contrib.id)

            adj_digest = compute_quorum_adjudication_payload_sha256(contribution_id=contrib.id)
            adj_att = sign_steward_attestation(
                private_key_hex=r1_priv,
                actor_id="reviewer_steward_1",
                action=GovernanceAttestationAction.ADJUDICATE_QUORUM.value,
                target_identifier=contrib.ark_id,
                payload_sha256=adj_digest,
            )
            adj_out = adjudicate_contribution_quorum(
                session,
                contribution_id=contrib.id,
                adjudicator_id="reviewer_steward_1",
                attestation=adj_att,
            )
            assert adj_out.status == "INCORPORATED"
            assert adj_out.incorporated_object_ark is not None

            created_asrt = session.scalar(
                select(Assertion).where(Assertion.ark_id == adj_out.incorporated_object_ark)
            )
            assert created_asrt is not None

            # 4. Unattested assertion revision blocked!
            updated_stmt = (
                "Manzanar Cooperative Enterprises recorded 6,840 resident members on August 12, 1943."
            )
            rev_rationale = "Specified exact audit report date August 12, 1943."
            with pytest.raises(StewardAttestationError, match="require_steward_attestation"):
                revise_assertion_version(
                    session,
                    assertion_id=created_asrt.id,
                    updated_summary_statement=updated_stmt,
                    revised_by="reviewer_steward_2",
                    change_rationale=rev_rationale,
                )

            rev_digest = compute_assertion_revision_payload_sha256(
                assertion_id=created_asrt.id,
                updated_summary_statement=updated_stmt,
                revised_by="reviewer_steward_2",
                change_rationale=rev_rationale,
                updated_valid_edtf="1943-08-12",
            )
            rev_att = sign_steward_attestation(
                private_key_hex=r2_priv,
                actor_id="reviewer_steward_2",
                action=GovernanceAttestationAction.REVISE_ASSERTION.value,
                target_identifier=created_asrt.ark_id,
                payload_sha256=rev_digest,
            )
            rev_out = revise_assertion_version(
                session,
                assertion_id=created_asrt.id,
                updated_summary_statement=updated_stmt,
                revised_by="reviewer_steward_2",
                change_rationale=rev_rationale,
                updated_valid_edtf="1943-08-12",
                attestation=rev_att,
            )
            assert rev_out.revision.version_number == 2

            # Verify full governance audit chain integrity across all 8 events!
            chain_report = verify_governance_audit_chain(session)
            assert chain_report.is_valid is True
            assert chain_report.checked_event_count == 8

            event_types = list(
                session.scalars(
                    select(GovernanceAuditEvent.event_type).order_by(
                        GovernanceAuditEvent.sequence_number.asc()
                    )
                ).all()
            )
            assert event_types == [
                GovernanceAuditEventType.STEWARD_REGISTERED.value,
                GovernanceAuditEventType.STEWARD_REGISTERED.value,
                GovernanceAuditEventType.STEWARD_REGISTERED.value,
                GovernanceAuditEventType.CONTRIBUTION_SUBMITTED.value,
                GovernanceAuditEventType.REVIEW_SUBMITTED.value,
                GovernanceAuditEventType.REVIEW_SUBMITTED.value,
                GovernanceAuditEventType.QUORUM_ADJUDICATED.value,
                GovernanceAuditEventType.ASSERTION_REVISED.value,
            ]
    finally:
        monkeypatch.delenv("SONDERANCE_REQUIRE_STEWARD_ATTESTATION", raising=False)
        get_settings.cache_clear()


# ===========================================================================
# 4. Sybil / Sockpuppet Shared-ORCID & Shared-Key Independence Defense
# ===========================================================================


def test_sybil_shared_orcid_and_shared_key_self_review_and_duplicate_review_blocked() -> None:
    with _make_session() as session:
        _priv_a, pub_a = generate_ed25519_keypair_hex()
        _priv_b, pub_b = generate_ed25519_keypair_hex()
        _priv_c, pub_c = generate_ed25519_keypair_hex()

        id_a = register_steward_identity(
            session,
            actor_id="scholar_primary_handle",
            display_label="Scholar Primary",
            ed25519_public_key_hex=pub_a,
            attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
            orcid_id="0000-0002-1825-0097",
            orcid_verified=True,
        )

        # Registration-layer Sybil block: cannot register a second alias with same ORCID or same Ed25519 key
        with pytest.raises(StewardAttestationError, match="ORCID"):
            register_steward_identity(
                session,
                actor_id="scholar_sockpuppet_orcid",
                display_label="Sockpuppet Alias",
                ed25519_public_key_hex=pub_b,
                attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
                orcid_id="https://orcid.org/0000-0002-1825-0097",
            )
        with pytest.raises(StewardAttestationError, match="public key"):
            register_steward_identity(
                session,
                actor_id="scholar_sockpuppet_key",
                display_label="Key Reuse Alias",
                ed25519_public_key_hex=pub_a,
                attestation_mode=StewardAttestationMode.PSEUDONYMOUS_STEWARD_KEY.value,
            )

        # Case 1: Contributor submits using their ORCID URI / iD and tries to self-review via registered alias!
        c1 = submit_contribution(
            session,
            contribution_type=ContributionType.HISTORICAL_INTERPRETATION,
            contributor_id="https://orcid.org/0000-0002-1825-0097",
            payload={"note": "Submitted under ORCID URI"},
        )
        with pytest.raises(SelfReviewForbiddenError, match="Sybil"):
            submit_contribution_review(
                session,
                contribution_id=c1.id,
                reviewer_id="scholar_primary_handle",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Attempting self-review via alias sharing ORCID.",
            )

        # Case 2: Reviewer 1 reviews under bare ORCID iD, then tries a second quorum vote under registered alias!
        c2 = submit_contribution(
            session,
            contribution_type=ContributionType.TESTIMONY_SUBMISSION,
            contributor_id="independent_community_author",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
            payload={"note": "Requires 2 independent R2 reviewers"},
        )
        submit_contribution_review(
            session,
            contribution_id=c2.id,
            reviewer_id="0000-0002-1825-0097",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="First review under bare ORCID string.",
        )
        with pytest.raises(DuplicateReviewError, match="Sybil"):
            submit_contribution_review(
                session,
                contribution_id=c2.id,
                reviewer_id="scholar_primary_handle",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Second vote attempt by same scholar via handle alias!",
            )

        # Case 3: Shared key_fingerprint_sha256 across two distinct StewardIdentity rows (defense-in-depth)
        id_b = register_steward_identity(
            session,
            actor_id="pseudonymous_alias_beta",
            display_label="Pseudonymous Beta",
            ed25519_public_key_hex=pub_b,
            attestation_mode=StewardAttestationMode.PSEUDONYMOUS_STEWARD_KEY.value,
        )
        id_c = register_steward_identity(
            session,
            actor_id="pseudonymous_alias_gamma",
            display_label="Pseudonymous Gamma",
            ed25519_public_key_hex=pub_c,
            attestation_mode=StewardAttestationMode.PSEUDONYMOUS_STEWARD_KEY.value,
        )
        # Simulate migrated/colliding key fingerprint between id_a and id_b, and between id_b and id_c
        session.execute(
            text(
                "UPDATE steward_identities SET key_fingerprint_sha256 = :fp WHERE id IN (:id_b, :id_c)"
            ),
            {"fp": id_a.key_fingerprint_sha256, "id_b": id_b.id.hex, "id_c": id_c.id.hex},
        )
        session.expire_all()

        c3 = submit_contribution(
            session,
            contribution_type=ContributionType.SOURCE_DISCOVERY,
            contributor_id="scholar_primary_handle",
            payload={"note": "Submitted by primary handle"},
        )
        with pytest.raises(SelfReviewForbiddenError, match="key fingerprint"):
            submit_contribution_review(
                session,
                contribution_id=c3.id,
                reviewer_id="pseudonymous_alias_beta",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Self-review via shared key fingerprint.",
            )

        c4 = submit_contribution(
            session,
            contribution_type=ContributionType.TESTIMONY_SUBMISSION,
            contributor_id="another_author",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
            payload={"note": "R2 submission"},
        )
        submit_contribution_review(
            session,
            contribution_id=c4.id,
            reviewer_id="pseudonymous_alias_beta",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="First review.",
        )
        with pytest.raises(DuplicateReviewError, match="key fingerprint"):
            submit_contribution_review(
                session,
                contribution_id=c4.id,
                reviewer_id="pseudonymous_alias_gamma",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Second vote via shared key fingerprint.",
            )


# ===========================================================================
# 5. SHA-256 Hash-Chained Audit Ledger & SQL Tamper / Deletion Detection
# ===========================================================================


def test_governance_audit_chain_detects_sql_update_tamper_and_row_deletion() -> None:
    with _make_session() as session:
        # Empty ledger is valid anchored at genesis 0*64
        empty_report = verify_governance_audit_chain(session)
        assert empty_report.is_valid is True
        assert empty_report.checked_event_count == 0
        assert empty_report.head_event_sha256 == GENESIS_AUDIT_PREV_SHA256

        _priv, pub = generate_ed25519_keypair_hex()
        register_steward_identity(
            session,
            actor_id="auditor_alpha",
            display_label="Auditor Alpha",
            ed25519_public_key_hex=pub,
        )
        c = submit_contribution(
            session,
            contribution_type=ContributionType.SOURCE_DISCOVERY,
            contributor_id="auditor_alpha",
            payload={"url": "https://www.loc.gov/item/1885-doc"},
        )
        submit_contribution_review(
            session,
            contribution_id=c.id,
            reviewer_id="independent_reviewer_beta",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Primary archival LOC item verified.",
        )
        adjudicate_contribution_quorum(session, contribution_id=c.id)

        valid_report = verify_governance_audit_chain(session)
        assert valid_report.is_valid is True
        assert valid_report.checked_event_count == 4
        assert valid_report.first_broken_sequence is None
        assert valid_report.head_event_sha256 != GENESIS_AUDIT_PREV_SHA256

        # Red-Team Attack 1: Direct SQL UPDATE tampering with event #2 metadata/actor
        orig_actor = session.scalar(
            select(GovernanceAuditEvent.actor_id).where(GovernanceAuditEvent.sequence_number == 2)
        )
        session.execute(
            text(
                "UPDATE governance_audit_events SET actor_id = 'forged_backdated_actor' "
                "WHERE sequence_number = 2"
            )
        )
        tamper_report = verify_governance_audit_chain(session)
        assert tamper_report.is_valid is False
        assert tamper_report.first_broken_sequence == 2
        assert tamper_report.violation_detail is not None
        assert "Tampered audit event" in tamper_report.violation_detail

        # Restore original actor -> chain passes verification again
        session.execute(
            text("UPDATE governance_audit_events SET actor_id = :orig WHERE sequence_number = 2"),
            {"orig": orig_actor},
        )
        assert verify_governance_audit_chain(session).is_valid is True

        # Red-Team Attack 2: Direct SQL UPDATE tampering with JSON metadata payload
        orig_meta = json.dumps(
            session.scalar(
                select(GovernanceAuditEvent.event_metadata_json).where(
                    GovernanceAuditEvent.sequence_number == 3
                )
            )
        )
        session.execute(
            text(
                "UPDATE governance_audit_events SET event_metadata_json = :forged "
                "WHERE sequence_number = 3"
            ),
            {"forged": json.dumps({"decision": "REJECT_HIDDEN"})},
        )
        meta_tamper = verify_governance_audit_chain(session)
        assert meta_tamper.is_valid is False
        assert meta_tamper.first_broken_sequence == 3

        # Restore original metadata
        session.execute(
            text(
                "UPDATE governance_audit_events SET event_metadata_json = :orig "
                "WHERE sequence_number = 3"
            ),
            {"orig": orig_meta},
        )
        assert verify_governance_audit_chain(session).is_valid is True

        # Red-Team Attack 3: Direct SQL DELETE of an interior audit event (sequence_number = 2)
        session.execute(text("DELETE FROM governance_audit_events WHERE sequence_number = 2"))
        deletion_report = verify_governance_audit_chain(session)
        assert deletion_report.is_valid is False
        assert deletion_report.first_broken_sequence == 2
        assert deletion_report.violation_detail is not None
        assert "Non-contiguous audit sequence" in deletion_report.violation_detail
