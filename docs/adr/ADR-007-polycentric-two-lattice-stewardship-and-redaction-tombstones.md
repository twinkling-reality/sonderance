# ADR-007: Polycentric Two-Lattice Stewardship & Salted-Envelope Redaction Tombstones

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/stewardship.py`, `src/sonderance/kernel/citations.py`, `src/sonderance/kernel/ids.py`, `src/sonderance/kernel/cas.py`, `src/sonderance/kernel/models.py`

---

## 1. Context

A 30-year cross-community historical infrastructure must simultaneously solve two deep governance and cryptographic tensions that existing platforms fail to reconcile:

1. **Overlapping Communities vs. Monolithic Silos:** Indigenous data sovereignty (**CARE Principles**, **OCAP®**, **Local Contexts `TK`/`BC` Labels**, **Mukurtu Cultural Protocols**) requires enforceable community authority over culturally sensitive, sacred, and traumatic records. However, real historical archives routinely span intersecting communities—Black–Chinese Mississippi Delta families and ledgers, Afro-Indigenous Five Tribes Freedmen treaties and rolls, Punjabi–Mexican California households, and Black–Jewish civil-rights coalitions. Modeling stewardship as a single exclusive `owner_community_id` foreign key either severs shared histories into demographic silos or grants a single bureaucratic gatekeeper unilateral power to erase a co-subject community's voice or hide public civil-rights treaties.
2. **Permanent Scholarly Citation & Merkle Verification vs. Ethical/Legal Right to Redact:** Scholars require immutable, cryptographically verifiable snapshots (`PublicationSnapshot`) and persistent ARKs/DOIs that never rot into `404 Not Found`. Yet living private individuals (`Gertz` defamation/privacy protection, GDPR Art. 17 & Art. 89), oral-history narrators exercising rolling consent withdrawal, and communities identifying leaked sacred (`TK SS`) materials have an inalienable right to permanent redaction. In a naive Merkle tree over `SHA-256(payload)`, deleting *one* record both invalidates the published Merkle root for the remaining 99,999 records and leaves short PII payloads vulnerable to rainbow-table hash brute-forcing.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Unconditional Open-Access Dogma (Zero Protocol Gating)** | Treat all ingested records as permanently unrestricted CC0/public text. | Violates CARE Principles, OCAP®, oral-history narrator rolling consent, GDPR Art. 17/89, and Nissenbaum's contextual integrity over living private persons. |
| **A2. Single-Owner Exclusive Community Silos** | Assign each entity/source a single `steward_community_id` with unrestricted edit/delete veto over all narratives and public legal records. | Enables erasure of overlapping histories (e.g., reproducing Dawes Commission exclusion of Freedmen or erasing bi-ethnic family histories) and permits pretextual hiding of public statutes/court rulings. |
| **A3. Unsalted `SHA-256(JCS(payload))` Merkle Trees + Hard SQL `DELETE`** | Hash raw canonical JSON directly into snapshot Merkle leaves; run `DELETE FROM assertions` on takedown. | Hard deletion causes `404` citation rot and breaks snapshot Merkle root verification globally; unsalted payload hashes leak low-entropy names/dates under dictionary attacks. |

---

## 3. Decision

### 3.1 Asymmetric Two-Lattice Polycentric Stewardship (`src/sonderance/kernel/stewardship.py`)

Every `SourceArtifact`, `Entity`, and `Assertion` binds to a non-exclusive list of overlapping `stewardship_communities_json` plus `tk_bc_labels_json`. Authority is split across two orthogonal mathematical lattices evaluated by `evaluate_two_lattice_stewardship`:

1. **Lattice A — Protective Harm, Privacy & Cultural Protocol Meet ($\sqcap$, Most-Protective Wins):**
   - Evaluates monotonic `AccessRestrictionRank`: `PUBLIC_OPEN (0)` $<$ `ATTRIBUTION_AND_WARNING_REQUIRED (1)` $<$ `COMMUNITY_STEWARD_GATED (2)` $<$ `EMBARGOED_OR_SACRED (3)`.
   - Living private individuals (`is_living_private_person=True`) immediately resolve to `EMBARGOED_OR_SACRED` for non-`ETHICS_REVIEWER` callers.
   - Across overlapping `CommunityStewardshipPolicy` records and Local Contexts labels (`RESTRICTED_TK_LABELS`: `TK_SS`, `TK_CO`, `TK_S`; `SENSITIVE_TK_LABELS`: `TK_CS`, `BC_CV`), effective access rank takes the protective **maximum**, composing `requires_trauma_content_gate` and `forbid_generative_training` disjunctively.
   - **`PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` Guardrail:** Public state accountability instruments (`PUBLIC_ACCOUNTABILITY_SOURCE_TYPES = {"STATUTE", "TREATY", "COURT_OPINION", "FEDERAL_REGISTER", "CONGRESSIONAL_RECORD"}`) are bounded above at `ATTRIBUTION_AND_WARNING_REQUIRED`, preventing any gatekeeper from pretextually hiding treaties, statutes, or published appellate rulings.
2. **Lattice B — Attribution & Parallel Interpretive Voice Join ($\sqcup$, Non-Erasure Wins):**
   - Aggregates `combined_attribution_notices` across *all* participating steward communities and returns all parallel `CommunityNarrativeLayer` records side-by-side (`get_joined_community_narratives`) without allowing any single community to overwrite or suppress another's attributed narrative.

### 3.2 Redactable Salted-Envelope RFC 6962 Merkle Snapshots & COAR Tombstones (`ids.py`, `citations.py`, `cas.py`)

1. **Per-Record Salted Envelope Commitments:**
   - Every `Assertion` receives a cryptographically random 256-bit `record_salt_hex` (`generate_record_salt`). Its `AssertionRevision` commits `salted_commitment_hex = HMAC-SHA256(record_salt_hex, JCS(payload))` (`salted_envelope_commitment` over RFC 8785 canonical JSON).
   - `PublicationSnapshot` constructs an **RFC 6962 domain-separated binary Merkle tree** (`0x00` leaf prefix, `0x01` internal node prefix in `compute_merkle_root_and_proofs`) over `salted_commitment_hex` values. Active records verify inclusion via `(record_salt_hex, canonical_payload, merkle_proof)` (`verify_merkle_inclusion`).
2. **Cryptographic Shredding & Dignified COAR Tombstones:**
   - Upon lawful or ethical redaction (`TombstoneReasonCode`: `CONSENT_WITHDRAWN`, `LIVING_PERSON_PRIVACY_REDACTION`, `CULTURAL_PROTOCOL_RESTRICTION`, `PROVEN_FABRICATION_OR_DISINFORMATION`, `LEGAL_COMPLIANCE_REMOVAL`), `execute_assertion_tombstone` permanently shreds `record_salt_hex = None` and `object_value_json = None`, replaces revision summaries with standardized tombstone notices, transitions `publication_state` to `TOMBSTONED_REDACTED`, and propagates `INVALIDATED_RETRACTED` down `LineageEdge`s (`execute_source_tombstone` zeroes and unlinks raw bytes via `cas.shred_blob`).
   - Without the shredded 256-bit salt, `salted_commitment_hex` in previously published snapshots is indistinguishable from random bytes (immune to rainbow-table PII recovery), **yet every unredacted sibling record in the snapshot continues to verify against the original unaltered `merkle_root_sha256`**.
   - `generate_citation_bundle` never drops a published ARK to `404`; tombstoned ARKs resolve permanently to a **W3C ActivityStreams / COAR Tombstone JSON-LD** payload explaining the withdrawal reason code and timestamp.

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:** Operationalizes Ostrom (*AER*, 2010) polycentric governance; Carroll et al. (*Data Science Journal*, 2020) CARE Principles; Anderson & Hudson Local Contexts `TK`/`BC` architecture; Christen (*American Archivist*, 2011; *D-Lib*, 2017) Mukurtu multi-tribal parallel narratives; Loewen (1971), Miles (2005), Saunt (2005), Leonard (1992), and Edgcomb (1993) on intersecting U.S. community histories; Nissenbaum (2010) contextual integrity; RFC 8785 (JCS), RFC 6962 (Certificate Transparency Merkle domain separation), NIST SP 800-88 Cryptographic Erase, and COAR/DataCite Tombstone Best Practices.
- **Verified Empirical Observations:** Avoids both Croatian Wikipedia's (`hr.wikipedia`, WMF 2021) majoritarian capture/erasure and the broken-link reference rot documented across digital humanities by Coble & Karlin (*DHQ*, 2023).
- **Open Research Frontiers:** Federated Hold-Your-Own-Key (`HYOK`) remote KMS delegation allowing sovereign Tribal Historic Preservation Offices (THPOs) to revoke `SubjectDEK` decryption leases externally without round-tripping through Sonderance operators.

---

## 5. Tradeoffs & Consequences

- **Positive:** Protects Indigenous/descendant sovereignty and living-person privacy while mathematically preventing both cross-community historical erasure and post-takedown Merkle snapshot corruption.
- **Negative / Accepted Costs:** Storing 256-bit per-record salts and RFC 6962 inclusion proof arrays adds ~500–900 bytes per snapshotted assertion leaf; redacted leaves propagate `INVALIDATED_RETRACTED` to dependent `AnalyticalRun`s, requiring re-execution on updated dataset versions.

---

## 6. Explicit Reversal Conditions

1. **External HSM / Envelope Vault Separation at Scale:** In single-node Ring 0 deployments, `record_salt_hex` resides on `assertions` and is nulled + `VACUUM`/WAL-cycled upon tombstoning. Before ingesting any live `R3` contemporary private-person intake or `R2` restricted oral-history audio vault in multi-user production, `record_salt_hex` and per-subject `AES-256-GCM-SIV` DEKs **must** move into an isolated KMS/Vault store with a $\le 7$-day rolling backup TTL so cold DB backups become cryptographically unrecoverable within 7 days.
