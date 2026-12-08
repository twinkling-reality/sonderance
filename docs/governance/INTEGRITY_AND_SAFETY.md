# SONDERANCE — Epistemic Integrity, Human Dignity, Privacy & Adversarial Security

**Status:** Canonical Governance, Legal-Safety & Security Specification (Edition `2026.12`)  
**Scope:** Jurisdictional Scope Notice, Traceability Matrix for All 16 Mandatory Principles (`P01`–`P16`), `R3ContemporaryCaseEnvelope` Defamation & Fair-Report Firewall, Living-Person PII & Tier-3 Source Protections, COAR/DataCite Cryptographic Tombstoning, and the `STRIDE + Epistemic` Adversarial Threat Model.

> [!IMPORTANT]
> **Jurisdictional, Legal & Ethical Review Notice:** All doctrinal and regulatory analyses in this document—including Anglo-American defamation per se, the Fair Report Privilege (*Restatement (Second) of Torts* § 611), Contextual Integrity over public records, EU/UK GDPR (Articles 9, 10, 17, and 89), CCPA/CPRA, COPPA, and Indigenous cultural protocols (**CARE Principles** / **OCAP®** / **Local Contexts**)—define conservative **privacy-by-design and safety-by-design engineering invariants**. They establish mandatory technical guardrails and escalation boundaries within Sonderance's codebase and do **not** substitute for formal review by qualified legal counsel, Institutional Review Boards (IRBs), or Tribal Historic Preservation Offices (THPOs) in applicable jurisdictions.

---

## 1. Traceability Matrix: All 16 Mandatory Principles to Enforceable Code Invariants

Normative commitments written solely in policy prose erode under operational pressure. Sonderance compiles **all 16 Mandatory Ethical & Epistemic Principles** directly into database constraints, Pydantic validators, compile-time AST analyzers, and runtime verification gates:

| ID | Mandatory Principle | Enforcing Module(s) & Exact Code Construct | Runtime / Schema Invariant | Maturity Classification |
| :- | :--- | :--- | :--- | :--- |
| **`P01`** | **Primacy of Human Dignity & Anti-Spectacle** | [`stewardship.py`](../../src/sonderance/kernel/stewardship.py) (`requires_trauma_content_gate`), [`models.py`](../../src/sonderance/kernel/models.py) (`EvidenceSpan.contains_harmful_historical_language`) | `R2`/`R3` distressing or graphic historical records block payload delivery unless `caller_acknowledged_trauma_gate=True`; victims modeled as full `Entity` referents rather than anonymous counts where attested. | `Implemented and tested` |
| **`P02`** | **Evidentiary Grounding & Zero Unsourced Fabrication** | [`models.py`](../../src/sonderance/kernel/models.py) (`AssertionEvidenceLink`), [`contracts.py`](../../src/sonderance/understanding/contracts.py) (`AnchoredTextRun`), [`compiler.py`](../../src/sonderance/understanding/compiler.py) (`KernelPlanVerifier`) | `AnchoredTextRun` rejects prose lacking verified `assertion_ids`, `evidence_span_ids`, or `metric_tokens`; `DataBindingRef` forbids inline numeric fabrication; `KernelPlanVerifier` verifies every UUID & SHA-256. | `Implemented and tested` |
| **`P03`** | **Rejection of Majoritarian Truth & Popularity Voting** | [`models.py`](../../src/sonderance/kernel/models.py) (`ContributionReview`, `uq_contrib_reviewer`) | Zero `upvote`, `downvote`, or `karma` columns exist anywhere in the schema; `R1`–`R3` promotion requires independent domain/steward `evidentiary_rationale` quorums; `R0` volume is non-fungible. | `Implemented and tested` |
| **`P04`** | **Structured Scholarly Plurality Without False Balance** | [`epistemic.py`](../../src/sonderance/kernel/epistemic.py) (`CONTESTED_MULTI_PERSPECTIVE`), [`models.py`](../../src/sonderance/kernel/models.py) (`preserve_as_plural_disagreement`, `competing_assertion_id`), [`contracts.py`](../../src/sonderance/understanding/contracts.py) (`EvidentiaryDisputeBlock`) | Unsourced fabrications/denialism fail the Evidentiary Admissibility Floor; genuine multi-source disputes coexist as parallel assertions rendered side-by-side via `EvidentiaryDisputeBlock`. | `Implemented and tested` |
| **`P05`** | **Contextual Integrity Over Raw Public Records** | [`ingestion/security.py`](../../src/sonderance/ingestion/security.py) (`TIER_3_RESTRICTED_DOMAINS`, `assert_domain_permitted`, `redact_living_person_pii`), [`epistemic.py`](../../src/sonderance/kernel/epistemic.py) (`SpatialPrecision`) | Hard-blocks scraping privacy/MOU-restricted archives (`RestrictedSourcePolicyError`); masks SSNs, phones, emails, and residential street addresses on `R3` records (`<100`-yr practical obscurity). | `Implemented and tested` |
| **`P06`** | **Living Private Individual Protection** | [`models.py`](../../src/sonderance/kernel/models.py) (`Entity.is_living_person`), [`stewardship.py`](../../src/sonderance/kernel/stewardship.py) (`evaluate_two_lattice_stewardship`) | When `is_living_private_person=True` and `"ETHICS_REVIEWER" not in caller_roles`, `evaluate_two_lattice_stewardship()` returns `allowed_for_caller=False` (`EMBARGOED_OR_SACRED`). | `Implemented and tested` |
| **`P07`** | **Quadripartite Contemporary Case Epistemology** | [`models.py`](../../src/sonderance/kernel/models.py) (`R3ContemporaryCaseEnvelope`), [`epistemic.py`](../../src/sonderance/kernel/epistemic.py) (`LegalDetermination`) | Physically separates `documented_event_summary`, `official_charges_json`, `alleged_motives_json`, and `adjudicated_findings_json` with `bias_motive_established_in_law` and `disposition_last_verified_at`. | `Implemented and tested` |
| **`P08`** | **Indigenous & Descendant Data Sovereignty (CARE / Local Contexts)** | [`models.py`](../../src/sonderance/kernel/models.py) (`copyright_status_uri`, `tk_bc_labels_json`, `CommunityStewardshipPolicy`), [`stewardship.py`](../../src/sonderance/kernel/stewardship.py) (`RESTRICTED_TK_LABELS`) | Separates copyright from cultural authority; `TK_SS`, `TK_CO`, and `TK_S` enforce `COMMUNITY_STEWARD_GATED` access and `forbid_generative_training=True`. | `Implemented and tested` |
| **`P09`** | **Polycentric Anti-Silo Stewardship & Non-Erasure** | [`stewardship.py`](../../src/sonderance/kernel/stewardship.py) (`PUBLIC_ACCOUNTABILITY_SOURCE_TYPES`, `get_joined_community_narratives`), [`models.py`](../../src/sonderance/kernel/models.py) (`CommunityNarrativeLayer`) | Lattice A caps public statutes/treaties/court opinions at `ATTRIBUTION_AND_WARNING_REQUIRED` (`public_accountability_floor_applied`); Lattice B joins parallel multi-community narratives without overwriting. | `Implemented and tested` |
| **`P10`** | **Narrator Agency & Rolling Informed Consent** | [`citations.py`](../../src/sonderance/kernel/citations.py) (`TombstoneReasonCode.CONSENT_WITHDRAWN`, `execute_assertion_tombstone`, `execute_source_tombstone`) | Consent withdrawal triggers immediate cryptographic salt shredding / `cas.shred_blob()`, transitions state to `TOMBSTONED_REDACTED`, and propagates `INVALIDATED_RETRACTED` downstream. | Tombstone & Revocation: `Implemented and tested`; Oral-History Audio Vault: `Deferred with rationale` |
| **`P11`** | **Absolute Minor & Child Protection** | [`ingestion/security.py`](../../src/sonderance/ingestion/security.py), [`stewardship.py`](../../src/sonderance/kernel/stewardship.py), [`models.py`](../../src/sonderance/kernel/models.py) (`R3ContemporaryCaseEnvelope.private_living_persons_redacted`) | Zero under-13 account/tracking collection; any living minor reference escalates immediately to `R3` quarantine with mandatory redaction across text and media. | `Implemented and tested` |
| **`P12`** | **Anti-Essentialism, Prohibited Estimands & Ecological Fallacy Ban** | [`dynamics/specs.py`](../../src/sonderance/dynamics/specs.py) (`validate_analytical_spec`, `ProhibitedEstimandError`, `EcologicalFallacyError`) | Compile-time AST rejection of individual dangerousness scoring, predictive policing (Lum & Isaac 2016), racial criminality proxies, unmediated race-as-treatment (Sen & Wasow 2016), and aggregate-to-individual motive inference (Robinson 1950). | `Implemented and tested` |
| **`P13`** | **Anti-Euphemism Transparency & Diplomatic Fidelity** | [`models.py`](../../src/sonderance/kernel/models.py) (`EvidenceSpan.exact_quote`, `SkosConcept.pref_label_en`, `labels_xl_json`) | Primary quotes remain byte-exact (`span_sha256`) while `SkosConcept` maps state euphemisms (`"relocation center"`) and archaic exonyms/slurs (`hiddenLabel`) to respectful controlled labels. | `Implemented and tested` |
| **`P14`** | **Abstention-First Forecasting & Honest Partial Identification** | [`models.py`](../../src/sonderance/kernel/models.py) (`ForecastRegistration`), [`epistemic.py`](../../src/sonderance/kernel/epistemic.py) (`Polarity`), [`contracts.py`](../../src/sonderance/understanding/contracts.py) (`forbid_central_point_line`) | Anti-Seshat `NA != 0` requires `absence_of_evidence_scope`; 5-Stage `ForecastEligibilityGate` abstains on unidentifiable series (~90% of naive queries) and enforces central-line-free Manski bounds. | `Implemented and tested` |
| **`P15`** | **Tamper-Evident Provenance, Tombstones & Anti-Contamination** | [`ids.py`](../../src/sonderance/kernel/ids.py) (`salted_envelope_commitment`, `assert_synthetic_allowed`), [`config.py`](../../src/sonderance/config.py) (`enforce_production_synthetic_ban`), [`lineage.py`](../../src/sonderance/kernel/lineage.py) | Salted RFC 6962 Merkle trees allow single-leaf crypto-shredding without breaking sibling proofs; `SONDERANCE_ENV=production` hard-bans `SYNTHETIC://` and `00000000-5359-...` fixtures. | `Implemented and tested` |
| **`P16`** | **Human-in-the-Loop Supremacy & Model Privilege Separation** | [`epistemic.py`](../../src/sonderance/kernel/epistemic.py) (`UNVERIFIED_MACHINE_CANDIDATE`), [`config.py`](../../src/sonderance/config.py) (`llm_provider="none"`), [`ingestion/security.py`](../../src/sonderance/ingestion/security.py) | Read path requires zero LLMs; machine candidates cannot claim `HISTORICAL_CONSENSUS` or `CORROBORATED_MULTI_SOURCE` and remain quarantined in `DRAFT_QUARANTINE` until human verification. | `Implemented and tested` |

---

## 2. `R3ContemporaryCaseEnvelope`: Defamation Per Se & Fair-Report Firewall

Documenting contemporary hate-crime allegations or active civil-rights proceedings carries acute legal and ethical hazards:

- **Defamation Per Se & Private-Figure Negligence (*Gertz*, 1974):** Falsely imputing a serious criminal offense is defamatory *per se*; for living private individuals, liability attaches on mere negligence rather than actual malice.
- **Boundaries of the Fair Report Privilege (*Restatement (Second) of Torts* § 611):** Shields only *accurate, complete, or fair abridgments of official governmental/judicial proceedings*—stripped whenever a platform conflates an arrest with guilt, editorializes an uncharged bias motive as established fact, or leaves a stale arrest online after charges are dismissed or expunged.

Implemented in [`R3ContemporaryCaseEnvelope`](../../src/sonderance/kernel/models.py) (`r3_contemporary_case_envelopes`), Sonderance enforces a **four-compartment epistemic firewall** on every `R3` contemporary event entity:

1. **`documented_event_summary`:** Neutral description of the observable physical/institutional occurrence anchored to primary sources.
2. **`official_charges_json`:** Structured record of official charging instruments, counts, jurisdiction, and procedural status (`LegalProceedingType` / `LegalOutcome`).
3. **`alleged_motives_json`:** Explicitly attributed motive claims (`REPORTS_ALLEGATION_ONLY`), strictly separated from judicial findings (`bias_motive_established_in_law: bool = False` until formally adjudicated).
4. **`adjudicated_findings_json`:** Populated *only* upon formal verdict, commission finding, or settlement, paired with `private_living_persons_redacted: bool = True` and `disposition_last_verified_at` to trigger automatic staleness re-verification on pending dockets.

---

## 3. Living-Person PII, Contextual Integrity & Tier-3 Archive Boundaries

Following Helen Nissenbaum's **Contextual Integrity** and the U.S. Supreme Court's recognition of **"practical obscurity"** (*DOJ v. Reporters Committee*, 1989), legal availability in a local courthouse does not justify global full-text indexing of living private citizens:

- **Automated `R3` PII Scrubbing (`src/sonderance/ingestion/security.py`):** [`detect_living_person_pii()`](../../src/sonderance/ingestion/security.py) and [`redact_living_person_pii()`](../../src/sonderance/ingestion/security.py) detect and replace `SSN` (`[REDACTED_SSN]`), `PHONE` (`[REDACTED_PHONE]`), `EMAIL` (`[REDACTED_EMAIL]`), and street-number `STREET_ADDRESS` (`[REDACTED_ADDRESS]`) patterns across `R3_LIVING_PERSON_OR_ACTIVE_LEGAL` records while leaving >100-year `R0`–`R2` historical street names and archival call numbers intact.
- **Tier-3 Restricted Domain Denylist (`TIER_3_RESTRICTED_DOMAINS`):** [`assert_domain_permitted()`](../../src/sonderance/ingestion/security.py) hard-blocks automated fetching or microdata scraping from privacy-, consent-, MOU-, and copyright-protected partner ecosystems (`stopaapihate.org`, `eji.org`, `mappingviolence.com`, `densho.org`, `monroeworktoday.org`, `crrjarchive.org`), raising `RestrictedSourcePolicyError` and requiring representation via bibliographic citation metadata unless a formal institutional data-sharing agreement is executed.

---

## 4. COAR / DataCite Cryptographic Tombstoning

Implemented in [`src/sonderance/kernel/citations.py`](../../src/sonderance/kernel/citations.py), Sonderance reconciles **GDPR Articles 17 & 89(1)**, survivor consent withdrawal, and **CARE `TK_SS`** cultural takedowns with permanent scholarly citation integrity:

```mermaid
sequenceDiagram
    participant Steward as Ethics / Privacy Steward
    participant Cite as citations.py (execute_assertion_tombstone / execute_source_tombstone)
    participant CAS as ContentAddressedStore (cas.py)
    participant DAG as Lineage Engine (lineage.py)
    participant Verifier as External Snapshot Auditor

    Steward->>Cite: Execute Tombstone (TombstoneReasonCode.CONSENT_WITHDRAWN)
    Cite->>Cite: Shred Assertion.record_salt_hex = None & Redact summary_statement
    Cite->>CAS: cas.shred_blob(content_sha256) [Overwrite 0x00 bytes + unlink]
    Cite->>DAG: propagate_stale_dependency(new_status="INVALIDATED_RETRACTED")
    DAG-->>Cite: Downstream AnalyticalRuns & Syntheses flagged INVALIDATED_RETRACTED
    Verifier->>Cite: GET /api/v1/citations/{tombstoned_ark}
    Cite-->>Verifier: COAR ActivityStreams Tombstone (Zero PII leaked; no broken 404)
    Verifier->>Cite: verify_merkle_inclusion() on remaining published assertions
    Cite-->>Verifier: VALID against immutable PublicationSnapshot.merkle_root_sha256!
```

Standardized [`TombstoneReasonCode`](../../src/sonderance/kernel/citations.py) values (`CONSENT_WITHDRAWN`, `LIVING_PERSON_PRIVACY_REDACTION`, `CULTURAL_PROTOCOL_RESTRICTION`, `PROVEN_FABRICATION_OR_DISINFORMATION`, `LEGAL_COMPLIANCE_REMOVAL`) ensure transparent auditability while synchronous eviction from `fts_knowledge_index` and embedding caches eliminates `Vec2Text` vector-inversion leaks.

---

## 5. `STRIDE + Epistemic` Adversarial Threat Model

Sonderance extends classical `STRIDE` security modeling with **Epistemic Corruption (`E`)**—defending against adversaries who attempt to hijack AI extractors, launder circular disinformation, capture review governance, or exfiltrate sensitive records through computational queries.

| Threat Class | Concrete Attack Vector | Enforced Architectural Countermeasure |
| :--- | :--- | :--- |
| **S — Spoofing** | Sybil sockpuppet review rings; fraudulent `CT-18` takedowns impersonating narrators; synthetic test fixtures masquerading as real archives. | ISO/IEC 7064 MOD 11-2 ORCID validation & OAuth verification (`OrcidOAuthVerifier`); Ed25519 public-key & shared-ORCID Sybil principal resolution (`_resolve_actor_principals()`); domain-separated Ed25519 `StewardAttestationEnvelope` signatures with nonce-replay & clock-skew protection; `SYNTHETIC://` + `00000000-5359-...` canary guards (`SyntheticLeakageError`). |
| **T — Tampering** | Bit-rot or silent post-ingestion alteration of archival scans, Parquet panels, governance audit logs, or published assertion snapshots. | Read-time SHA-256 verification in `ContentAddressedStore` (`ContentIntegrityError`); RFC 8785 JCS digests; contiguous SHA-256 hash-chained `GovernanceAuditEvent` ledger (`verify_governance_audit_chain()`); RFC 6962 `0x00`/`0x01` domain-separated Merkle trees. |
| **R — Repudiation** | Unattributed edits, silent deletion of disputed claims, or unlogged downstream invalidations. | Append-only `AssertionRevision` chains (`created_by`, `reviewed_by`, `change_rationale`); Ed25519 signature & nonce receipts persisted in `governance_audit_events`; structured `stale_reason_json` audit payloads in `lineage_nodes`. |
| **I — Information Disclosure** | Indirect prompt-injection Markdown image exfiltration; living private PII exposure to external LLM APIs; low-order-bit coefficient steganography in regressions. | CaMeL/BIPIA sanitization (`inspect_and_sanitize_archival_text`); zero-PII grounded catalog context (`build_grounded_catalog_context()`) sending zero raw `R3`/gated text to HTTP planners; `CSP: default-src 'none'; img-src 'self'`; `evaluate_two_lattice_stewardship()` pre-query filtering; zero-`exec()` declarative AST. |
| **D — Denial of Service** | Coordinated brigading floods on contested atrocity records; unbounded bootstrap/join complexity bombs in analytical specs; outbound archive hammering. | `BRIGADE_SHIELD_MODE` quarantine; bounded `bootstrap_iterations <= 5000` & `max_verified_hops <= 4` in Pydantic schemas; rate-limited archival adapters (`loc_max_rpm=15`, `wikidata_max_rpm=30`). |
| **E1 — Elevation of Privilege** | Arbitrary code execution via `exec()`/`eval()`/`pickle`/unsafe YAML tags; prompt-injected LLM promoting unverified claims to `PUBLISHED`. | Total ban on `exec()`/`eval()`/`pickle` & strict `yaml.safe_load` in `batch_manifests.py`; `UNVERIFIED_MACHINE_CANDIDATE` blocked from `HISTORICAL_CONSENSUS` / `CORROBORATED_MULTI_SOURCE` (`epistemic.py`); `KernelPlanVerifier` zero-trust check over `VerifiedHttpUnderstandingPlanner`. |
| **E2 — Epistemic Corruption** | **Wire-service echo chambers**, **citogenesis** loops, **AI-generated sepia deepfake documents**, and `hr.wikipedia`-style ideological capture. | `count_independent_provenance_chains()` walking `provenance_chain_root_id`; temporal-precedence anti-citogenesis rule; institutional TLS/IIIF custody vs. quarantined orphan scans (noting C2PA "analog hole" limits); spectral reviewer independence + plural `EvidentiaryDisputeBlock` preservation. |

### CaMeL / BIPIA Indirect Prompt-Injection Defense Pipeline

```mermaid
flowchart LR
    In["Untrusted Archival OCR / Crowd Text"] --> Decode["1. _decode_plane14_tag_payload + Strip Zero-Width & BiDi Controls"]
    Decode --> Scan["2. inspect_and_sanitize_archival_text (6 BIPIA/CaMeL Pattern Families + PII Scan)"]
    Scan -->|"Injection / Living PII Detected"| Quar["Quarantine Hold (DRAFT_QUARANTINE / R3 Escalation) — Raw CAS Bytes Untouched"]
    Scan -->|"Clean Surface"| QLLM["3. Tool-Zero Quarantined Extractor (Single-Doc Context, Zero DB/Net Access)"]
    QLLM --> Ver["4. Deterministic Verbatim EvidenceSpan Verifier + KernelPlanVerifier"]
```

Implemented in [`inspect_and_sanitize_archival_text()`](../../src/sonderance/ingestion/security.py), Sonderance decodes hidden Plane-14 Unicode Tag ASCII payloads (`U+E0020`–`U+E007E`) and strips zero-width/BiDi control characters *before* scanning across six adversarial injection families (`ignore_previous_instructions`, `disregard_system_directives`, `system_prompt_header`, `chatml_or_role_delimiter`, `execute_sql_or_command`, `exfiltration_or_tool_hijack`)—defeating split-token obfuscation while never mutating the diplomatic original bytes stored in `CAS`.
