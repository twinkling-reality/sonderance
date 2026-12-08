# SONDERANCE — Collective Intelligence, Research Prioritization & Polycentric Stewardship

**Status:** Canonical Governance & Collaborative Epistemology Specification (Edition `2026.12`)  
**Scope:** Lessons from Distributed Epistemic Systems, All 19 Contribution Types (`CT-01`–`CT-19`), Monotonic Risk Tiers (`R0`–`R3`), Independent Quorum State Machine, Plural Scholarly Disagreement Preservation, Falsifiable Connection Discovery, `EPIG` + Burt Structural-Hole Task Prioritization, and the Asymmetric Two-Lattice Polycentric Stewardship Engine.

---

## 1. Design Foundations: Why Popularity Voting & Single-Buffer Wikis Fail

Historical and socio-legal platforms fail when they import governance mechanics from social media or general-purpose wikis:

1. **Breakdown of Majoritarian Voting & The Croatian Wikipedia Warning:** Condorcet's Jury Theorem fails catastrophically when voter errors are correlated by widespread textbook myths or coordinated nationalist/revisionist brigades. As documented in the Wikimedia Foundation's 2021 *Croatian Wikipedia Disinformation Assessment*, a small clique of locally elected administrators captured governance on `hr.wikipedia` (2011–2020), banning dissenting historians and rebranding the WWII Jasenovac extermination camp as a *"labor camp."* Furthermore, numerical minority communities (e.g., Five Tribes Freedmen, Punjabi–Mexican descendants, regional Indigenous nations) are drowned out in any upvote or karma marketplace.
2. **Single-Buffer Narrative Flattening & Print-Centric Bias:** Single-article text buffers force premature consensus or awkward "weasel-word" compromises while `WP:RS`-style rules privilege colonial/state print bureaucracies over community oral histories and vernacular ethnic newspapers.
3. **Bounding Probabilistic Crowd Models (`Dawid-Skene` / `GLAD`):** Zooniverse's Bayesian worker-confusion models excel on **`R0` perceptual micro-tasks** (diplomatic OCR line verification, table cell bounding boxes) where an objective visual ground truth exists on the scan, but encode dominant-culture bias if misapplied to `R1`–`R3` historical interpretation, dialect translation, or cultural sensitivity.

Sonderance therefore enforces **zero popularity voting (`P03`)**, **non-fungible capability tiers** (`R0` transcription volume never grants `R1`–`R3` review authority), **spectral reviewer independence**, **bitemporal plural claim storage**, and **Asymmetric Two-Lattice Polycentric Stewardship**.

---

## 2. Monotonic Risk Tiers (`R0`–`R3`)

Defined in [`RiskTier`](../../src/sonderance/kernel/epistemic.py) (`src/sonderance/kernel/epistemic.py`) and persisted across [`SourceArtifact`](../../src/sonderance/kernel/models.py), [`Entity`](../../src/sonderance/kernel/models.py), [`Assertion`](../../src/sonderance/kernel/models.py), and [`ContributionRecord`](../../src/sonderance/kernel/models.py), every incoming contribution $c$ is assigned an effective risk tier via a **monotonic maximum operator**:

$$R_{\text{eff}}(c) = \max\Big(R_{\text{base}}(\text{type}(c)),\; \max_{e \in \text{entities}(c)} R(e),\; \max_{s \in \text{sources}(c)} R(s),\; R_{\text{security\_scan}}(c)\Big)$$

| `RiskTier` Enum | Domain Scope | Permitted AI Assistance | Mandatory Promotion & Publication Gate |
| :--- | :--- | :--- | :--- |
| **`R0_PUBLIC_ARCHIVAL`** | Public-domain (>100 yr) diplomatic OCR corrections, bibliographic normalization, explicit printed dates, public town geocoding. | OCR/layout pre-fill, deterministic EDTF/ARK validation, `ArchivalSecurityScan`. | Triplicate perceptual agreement / `GLAD` posterior $\ge 0.97$ or `1` accredited archivist/librarian review + clean PII/injection scan. |
| **`R1_HISTORICAL_INTERPRETATION`** | Deceased historical entity linkage, vernacular/archaic translation, multi-source historical assertions, `ConnectionHypothesisRecord`s, `AnalyticalSpec` runs. | Span-entailment verification, candidate retrieval, static `validate_analytical_spec` linting. **Zero autonomous merge.** | **Independent Evidentiary Quorum:** $\ge 2$ spectrally independent domain reviewers (historians, archivists, quantitative scholars) verifying primary `EvidenceSpan` anchors + conflict-of-interest declarations. |
| **`R2_SENSITIVE_TRAUMA_OR_CULTURAL`** | Indigenous `TK`/`BC` cultural heritage, graphic racial-terror/lynching media, oral histories, activist archives (DocNow), sensitive family trauma. | **Restricted:** Zero external generative training; local quarantined safety/PII checks only. | **Dual Evidentiary + Stewardship Gate:** `R1` evidentiary verification **AND** authorized **Community Stewardship** clearance (`evaluate_two_lattice_stewardship`) + opt-in trauma content gate (`require_trauma_content_gate`). |
| **`R3_LIVING_PERSON_OR_ACTIVE_LEGAL`** | Contemporary hate/civil-rights cases, any record naming or identifying a living private person or minor, active legal dockets, takedown/redaction petitions. | **Quarantined Triage Only:** Immediate `living_pii_detected` auto-escalation (`inspect_and_sanitize_archival_text`) into private hold. | **Forensic & Legal-Safety Gate:** Zero public crowd queue exposure; mandatory [`R3ContemporaryCaseEnvelope`](../../src/sonderance/kernel/models.py) 4-part separation + living private PII redaction + **2-of-3 Senior Forensic/Ethics Steward** sign-off. |

---

## 3. All 19 Structured Contribution Types (`CT-01` through `CT-19`)

Persisted in [`ContributionRecord`](../../src/sonderance/kernel/models.py) (`contribution_records`), Sonderance replaces unstructured wiki edits with **19 typed contribution schemas** spanning six domains (`Maturity: Contract/schema established` across all 19 types; core validation, quorum routing, and Kernel incorporation `Implemented and tested` in `sonderance.community` & `sonderance.kernel`):

| Code | Contribution Type | Domain | Base Tier (Escalatable) | Required Evidentiary Payload & Kernel Target | Quorum & Verification Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`CT-01`** | Primary Archival Document / Scan Ingestion | Archival Ingress | `R0` $\to$ `R3` | Institutional URI / IIIF manifest, SHA-256 digest, call number, `copyright_status_uri`, `reported_edtf` $\to$ `SourceArtifact` + `CAS`. | `assert_domain_permitted` + `ArchivalSecurityScan` + `1`–`2` Archivist custody reviews. |
| **`CT-02`** | Diplomatic Transcription & OCR Correction | Archival Ingress | `R0` | `exact_quote`, `prefix_context`, `suffix_context`, `char_start`, `char_end`, `iiif_xywh` $\to$ `EvidenceSpan`. | $\ge 3$ independent transcribers (`GLAD` $\ge 0.97$) or `1` paleographer review on uncertain spans. |
| **`CT-03`** | Multilingual Translation & Idiomatic Glossing | Archival Ingress | `R1` | Target `EvidenceSpan`, BCP-47 language, literal + idiomatic `translation_en`, lexical notes. | $\ge 2$ bilingual reviewers fluent in period language/script (e.g., Taishanese, *kyūjitai*, Gurmukhi, Spanish, Yiddish). |
| **`CT-04`** | Bibliographic & Provenance Normalization | Archival Ingress | `R0` | Holding archive, fonds/box/folder, `provenance_chain_root_id` wire-root link $\to$ `SourceArtifact`. | Deterministic ARK/URI validation + `2` contributors or `1` librarian review. |
| **`CT-05`** | Historical Geocoding & Spatial Precision | Structuring | `R0`/`R1` (`R2` sacred) | `Place`, GeoJSON geometry, `SpatialPrecision` (9-tier), `uncertainty_radius_meters`, `valid_edtf` $\to$ `PlaceLocation`. | Sacred-site & `<100`-yr residential street coarsening guard + `R1` historical GIS review. |
| **`CT-06`** | Temporal EDTF Normalization & Chronolocation | Structuring | `R0`/`R1` | Verbatim date phrase, ISO 8601-2:2019 EDTF string $\to$ `parse_edtf()` 4-bound ordinals. | Deterministic `parse_edtf` check + `R0` consensus (printed) or `R1` review (inferred). |
| **`CT-07`** | Entity Extraction & Probabilistic Record Linkage | Structuring | `R1` (`R3` living) | Candidate `Entity` pair, `Fellegi-Sunter` weight/posterior, `MATCHED` or `CANNOT_LINK` $\to$ `IdentityAssertion`. | Living-person `<100`-yr birth-cohort check (`R3` hold); $\ge 2$ `R1` prosopographical reviewers; non-destructive `persona_cluster_id`. |
| **`CT-08`** | Historical Assertion & Event Extraction | Structuring | `R1` (`R2`/`R3`) | Subject/predicate/object, `valid_edtf`, 5D `EpistemicStateVector`, $\ge 1$ `AssertionEvidenceLink` $\to$ `AssertionRevision`. | Verbatim span slice check + `EpistemicStateVector` invariants + $\ge 2$ independent `R1` reviewers. |
| **`CT-09`** | Source Genealogy & Corroboration Linking | Evidentiary | `R1` | `AssertionEvidenceLink` stance (`SUPPORTS`, `CONTRADICTS`, `QUALIFIES_SCOPE`) + wire-reprint root check. | Automated `count_independent_provenance_chains` + temporal-precedence anti-citogenesis check + `R1` review. |
| **`CT-10`** | Anti-Euphemism & Reparative Terminology Note | Interpretive | `R1`/`R2` | `SkosConcept` `pref_label_en`, `scope_note`, `labels_xl_json` lexical role mapping without altering `exact_quote`. | `R1` historian + `R2` Community Steward review (Densho / reparative description alignment). |
| **`CT-11`** | Plural Historiographical Interpretation | Interpretive | `R1`/`R2` | Parallel `AssertionRevision` (`CONTESTED_MULTI_PERSPECTIVE`) or `SynthesisArtifact` citing verified primary spans. | Hard Evidentiary Admissibility Floor + $\ge 2$ independent `R1` scholars; stored side-by-side without overwriting. |
| **`CT-12`** | Oral History Testimony & Narrator Deposit | Community & Oral | `R2` (`R3` 3rd-party) | Master audio/transcript hash, narrator rolling-consent metadata, embargo/compute permissions. | Mandatory narrator transcript sign-off + `R3` living third-party PII scrub + `R2` steward clearance. |
| **`CT-13`** | Community Narrative & Stewardship Policy | Community & Oral | `R2` | `CommunityNarrativeLayer` or `CommunityStewardshipPolicy` (`access_level`, Local Contexts `TK`/`BC` labels). | Verified Community Stewardship Council quorum (`Lattice B` write-slot; never general crowd vote). |
| **`CT-14`** | Contemporary Hate / Civil-Rights Case Record | Contemporary Forensic | **`R3`** | `R3ContemporaryCaseEnvelope` (`documented_event_summary`, `official_charges_json`, `alleged_motives_json`, `adjudicated_findings_json`). | Private `R3` intake $\to$ forensic custody verification $\to$ living private PII scrub $\to$ **2-of-3 Senior `R3` Stewards**. |
| **`CT-15`** | Declarative Statistical / Causal Research Spec | Quantitative | `R1`/`R2` | Zero-`exec()` `AnalyticalSpec` AST (`dataset_id`, `method_config`, `institutional_mechanism`, sensitivity suite) $\to$ `AnalyticalRun`. | `validate_analytical_spec` static gate + Two-Lattice compute ACL + deterministic execution + `R1` quantitative peer review. |
| **`CT-16`** | Contradiction & Counter-Evidence Report | Audit & Critique | `R1`–`R3` | Target `Assertion` or `IdentityAssertion` + refuting `EvidenceSpan` $\to$ `HistoricalRelationship` (`GENUINE_FACTUAL_CONTRADICTION`) or split. | Reviewed by an independent panel **disjoint** from original approvers; preserves plural dispute or supersedes erroneous version. |
| **`CT-17`** | Econometric & Methodological Critique | Audit & Critique | `R1` | Target `AnalyticalRun` ARK + alternative `AnalyticalSpec` AST (omitted confounder, denominator break, placebo failure). | Deterministic execution of alternative AST + `R1` methodology review; linked permanently to target run. |
| **`CT-18`** | Privacy Redaction, Consent & Tombstone Petition | Safety & Redress | **`R3` (Urgent)** | Target ARK, `TombstoneReasonCode` (`CONSENT_WITHDRAWN`, `LIVING_PERSON_PRIVACY_REDACTION`, `CULTURAL_PROTOCOL_RESTRICTION`, etc.). | Immediate provisional masking on prima facie living PII / minor / consent withdrawal $\to$ `execute_assertion_tombstone` / `execute_source_tombstone`. |
| **`CT-19`** | Evidentiary & Stewardship Governance Appeal | Governance | `R1`–`R3` | Prior `ContributionRecord` ARK, procedural or primary-source error documentation, conflict-of-interest disclosure. | Cross-community / multi-institutional Appeals Panel with zero overlap with first-instance reviewers. |

---

## 4. Reviewer Independence, Quorum State Machine & Plural Disagreement

### 4.1 Adjudication Lifecycle (`ContributionRecord` & `ContributionReview`)

```mermaid
stateDiagram-v2
    [*] --> SUBMITTED: Contributor submits CT-01..CT-19 (COI declared)
    SUBMITTED --> QUARANTINED_R3: Living PII / Active Legal / Injection Flag
    SUBMITTED --> IN_REVIEW: Routed to Independent Domain / Steward Reviewers
    QUARANTINED_R3 --> IN_REVIEW: Senior R3 Forensic & Ethics Triage

    IN_REVIEW --> CHANGES_REQUESTED: REQUEST_CHANGES rationale
    CHANGES_REQUESTED --> IN_REVIEW: Revised payload resubmitted

    IN_REVIEW --> REJECTED_INADMISSIBLE: Fails Evidentiary Floor (Fabrication / Denialism)
    IN_REVIEW --> INCORPORATED_PUBLISHED: Independent Quorum APPROVE
    IN_REVIEW --> INCORPORATED_PLURAL_DISPUTE: Valid Counter-Evidence (preserve_as_plural_disagreement=True)

    REJECTED_INADMISSIBLE --> IN_REVIEW: CT-19 Disjoint Appeals Panel
```

Implemented over [`ContributionRecord`](../../src/sonderance/kernel/models.py), [`ContributionReview`](../../src/sonderance/kernel/models.py), [`StewardIdentity`](../../src/sonderance/kernel/models.py), and [`GovernanceAuditEvent`](../../src/sonderance/kernel/models.py) ([`src/sonderance/community/attestation.py`](../../src/sonderance/community/attestation.py)), adjudication enforces five anti-capture and non-repudiation invariants:

1. **Self-Review, Duplicate-Vote & Sybil Sockpuppet Prohibition:** `ContributionReview` enforces `uq_contrib_reviewer` (`UNIQUE(contribution_id, reviewer_id)`), blocks exact `reviewer_id == contributor_id`, and resolves underlying [`StewardIdentity`](../../src/sonderance/kernel/models.py) principals (`_resolve_actor_principals()`) to block Sybil aliases that share a verified **ISO/IEC 7064 MOD 11-2 ORCID iD** or **Ed25519 public-key SHA-256 fingerprint** with the contributor (`SelfReviewForbiddenError`) or an earlier reviewer (`DuplicateReviewError`), while requiring explicit `conflict_of_interest_declaration` and `evidentiary_rationale` on every decision.
2. **Cryptographic Ed25519 Steward Attestation & Immutable SHA-256 Audit Chain:** Contributors, reviewers, and adjudicators register 32-byte Ed25519 public keys and optional OAuth/Public-API verified ORCID iDs (`ORCID_VERIFIED`, `PSEUDONYMOUS_STEWARD_KEY`, `INSTITUTIONAL_ROLE`). Governance mutations accept domain-separated RFC 8785 JCS signed [`StewardAttestationEnvelope`](../../src/sonderance/community/attestation.py)s (`SONDERANCE_STEWARD_ATTESTATION_V1`, mandatory when `SONDERANCE_REQUIRE_STEWARD_ATTESTATION=true`) enforcing clock-skew bounds, key-revocation checks, and historical nonce-replay rejection, and append every event to a contiguous SHA-256 hash-chained `GovernanceAuditEvent` ledger verified against row tampering or deletion via [`verify_governance_audit_chain()`](../../src/sonderance/community/attestation.py).
3. **Spectral Reviewer Independence (Anti-Clique Rule):** For `R1`–`R3` quorums, reviewers must carry matching `reviewer_expertise_tags_json` and originate from distinct institutional/community affiliations (`contributor_affiliation`) without excessive co-voting clique concentration—defeating `hr.wikipedia`-style faction capture.
4. **Brigade Velocity Circuit-Breaker (`BRIGADE_SHIELD_MODE`):** Sudden spikes in uncredentialed `CT-16` filings on an atrocity entity queue submissions in rate-limited quarantine without degrading immutable public read views or exhausting volunteer reviewers.
5. **Structured Scholarly Plurality Without False Balance:**
   - **Stage 1 (Evidentiary Admissibility Floor):** Unsourced assertions, fabricated quotes, and atrocity denialism fail primary span verification and transition to `REJECTED_INADMISSIBLE`.
   - **Stage 2 (Parallel Co-Existence):** When competing interpretations *both* ground their claims in authentic primary `EvidenceSpan`s (`preserve_as_plural_disagreement = True`), Sonderance never overwrites the existing `Assertion`; it links both assertions via [`HistoricalRelationship`](../../src/sonderance/kernel/models.py) (`competing_assertion_id`, `EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE` or `GENUINE_FACTUAL_CONTRADICTION`) and surfaces both side-by-side via `EvidentiaryDisputeBlock`.

---

## 5. Falsifiable Connection Discovery & `EPIG` Task Prioritization

### 5.1 Defeating GraphRAG Apophenia (`ConnectionHypothesisRecord`)

Cosine similarity (`cos_sim = 0.84`) between modern text embeddings of an 1885 riot and a 2021 ordinance measures surface vocabulary overlap, not historical causation. Sonderance demotes dense/lexical recall strictly to internal candidate nomination (`sonderance.discovery`); no connection dossier can be persisted in [`ConnectionHypothesisRecord`](../../src/sonderance/kernel/models.py) (`connection_hypotheses`) unless it specifies:

- One of **5 formal `connection_class` types:** `INSTITUTIONAL_OR_LEGAL_LINEAGE`, `ACTOR_OR_CAPITAL_CONTINUITY`, `SPATIAL_BOUNDARY_PERSISTENCE`, `SHARED_CAUSAL_MECHANISM_HYPOTHESIS`, or `COMPARATIVE_HISTORICAL_ANALOGY`;
- **Mandatory Counter-Bias Checks:** $\ge 3$ explicit institutional/historical differences in `structural_divergences_json`, an automated base-rate/counter-example audit in `negative_control_summary_json`, and concrete `falsification_criteria`.

### 5.2 Information-Gain (`EPIG` + Burt's Structural Holes) Research Task Ranking (`ResearchTask`)

Standard active learning (`BALD`) wastes historian effort on high-entropy out-of-distribution noise (e.g., torn newspaper soap ads). Sonderance ranks open archival and analytical gaps in [`ResearchTask`](../../src/sonderance/kernel/models.py) (`research_tasks`) by combining **Expected Predictive Information Gain (`EPIG`, Bickford Smith et al. 2023)** over active downstream questions/hypotheses $q_* \sim p_*$ with **Ronald Burt's Network Structural Hole Bridge Bonus** ($\text{StructuralHoleBridge}(t)$, rewarding tasks that connect isolated vernacular-language or under-documented community subgraphs to municipal/legal records):

$$\text{Priority}(t) = \frac{\text{EPIG}(t; p_*) \cdot \big(1 + \beta\,\text{StructuralHoleBridge}(t)\big) \cdot \text{DownstreamHypothesisImpact}(t)}{\text{EstimatedEffortMinutes}(t)^\gamma}$$

**Hard Ethical Invariants on Task Ranking:**
1. **Ranks Epistemic Bottlenecks, Never Human Worth:** Because elite officials already have low-entropy records, `EPIG` + structural-hole bridging naturally directs curatorial effort toward under-documented working-class, immigrant, Freedmen, and Indigenous records.
2. **Equal Valuation of Refutation:** Proving `CANNOT_LINK` between two homonyms reduces predictive entropy just as strongly as confirming a match, eliminating confirmation bias.

---

## 6. Asymmetric Two-Lattice Polycentric Stewardship Engine

### 6.1 Why Demographic Silos Fail Inter-Communal History

Partitioning records into single-owner silos (`owner_community_id = X`) violates historical reality across overlapping histories—such as **Black–Chinese Mississippi Delta** communities (*Gong Lum v. Rice*, 1927), **Afro-Indigenous Five Tribes Freedmen** (1866 Treaties & Dawes Roll separations), **Punjabi–Mexican California** families (Alien Land Law & bi-ethnic households), and **Black–Jewish civil rights solidarity** (Rosenwald schools, refugee scholars at HBCUs, Freedom Summer).

Operationalizing **CARE Principles**, **OCAP®**, **Mukurtu Cultural Protocols**, **Densho**, **DocNow**, and **Local Contexts Traditional Knowledge (`TK`) / Biocultural (`BC`) Labels**, [`src/sonderance/kernel/stewardship.py`](../../src/sonderance/kernel/stewardship.py) binds every source, entity, and assertion to a *set* of `stewardship_communities_json` and evaluates two asymmetric mathematical lattices:

```mermaid
flowchart TD
    Call["Caller Request (communities, roles, ack_trauma_gate)"] --> PII{"is_living_private_person & !ETHICS_REVIEWER?"}
    PII -->|"Yes"| DenyPII["DENY: EMBARGOED_OR_SACRED (Living Private PII Protected)"]
    PII -->|"No"| LatA["Lattice A (Protective Meet): Max AccessRestrictionRank across CommunityStewardshipPolicies & TK/BC Labels"]
    LatA --> Floor{"source_type in PUBLIC_ACCOUNTABILITY_SOURCE_TYPES?"}
    Floor -->|"Yes (STATUTE, TREATY, COURT_OPINION, FEDERAL_REGISTER, CONGRESSIONAL_RECORD)"| Cap["Apply PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR (Cap rank <= ATTRIBUTION_AND_WARNING_REQUIRED)"]
    Floor -->|"No (Cultural / Oral / Family / Community Asset)"| CheckAccess{"Evaluate Resolved Rank & Trauma Content Gate"}
    Cap --> CheckAccess
    CheckAccess -->|"Blocked"| DenyProt["DENY Raw Payload + Return TK/BC Protocol & Attribution Notice"]
    CheckAccess -->|"Permitted"| LatB["Lattice B (Interpretive Join): Union of combined_attribution_notices + All Parallel CommunityNarrativeLayers"]
```

### 6.2 Lattice A (Protective Meet $\sqcap$) & `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR`

In [`evaluate_two_lattice_stewardship()`](../../src/sonderance/kernel/stewardship.py), raw material access, trauma content gates, and generative-AI training exclusions compose **conjunctively** (most-protective rule wins across [`AccessRestrictionRank`](../../src/sonderance/kernel/stewardship.py)):

$$\text{PUBLIC\_OPEN (0)} < \text{ATTRIBUTION\_AND\_WARNING\_REQUIRED (1)} < \text{COMMUNITY\_STEWARD\_GATED (2)} < \text{EMBARGOED\_OR\_SACRED (3)}$$

- **Active Local Contexts Enforcement:** Attaching `RESTRICTED_TK_LABELS` (`TK_SS` Secret/Sacred, `TK_CO` Community Use Only, `TK_S` Seasonal) automatically elevates the asset to at least `COMMUNITY_STEWARD_GATED` and sets `forbid_generative_training = True`; `SENSITIVE_TK_LABELS` (`TK_CS`, `BC_CV`) enforce `ATTRIBUTION_AND_WARNING_REQUIRED`, `requires_trauma_content_gate = True`, and `forbid_generative_training = True`.
- **Anti-Censorship Accountability Floor:** To ensure no actor can pretextually attach a restrictive cultural lock to hide public civil-rights statutes, treaties (e.g., the 1866 Treaties guaranteeing Freedmen citizenship), or court rulings, any `SourceArtifact` with `source_type` in `PUBLIC_ACCOUNTABILITY_SOURCE_TYPES` (`STATUTE`, `TREATY`, `COURT_OPINION`, `FEDERAL_REGISTER`, `CONGRESSIONAL_RECORD`) has its restriction rank capped at `ATTRIBUTION_AND_WARNING_REQUIRED` (`public_accountability_floor_applied = True`), while still preserving living-person PII protection.

### 6.3 Lattice B (Attribution & Interpretive Join $\sqcup$)

Implemented via `StewardshipDecision.combined_attribution_notices` and [`get_joined_community_narratives()`](../../src/sonderance/kernel/stewardship.py) over [`CommunityNarrativeLayer`](../../src/sonderance/kernel/models.py) (`community_narrative_layers`), contextual framing composes **additively**:

- Every participating community in `stewardship_communities_json` contributes its `required_attribution_notice` to the unified attribution header and holds an independent, non-overwriting write-slot for its `CommunityNarrativeLayer` (anchored to `citing_assertion_ids_json`).
- No single community gatekeeper can delete, mute, or overwrite a co-stewarding community's narrative layer on shared inter-communal history.
