# SONDERANCE — Epistemic & Historical Knowledge Model

**Status:** Canonical Domain & Data Model Specification (Edition `2026.12`)  
**Scope:** Critique of Single-Assertion Ontologies, the 6 Orthogonal Primitives, Factoid + CIDOC CRMinf v1.2.1 Synthesis, the 5-Dimensional Epistemic State Vector, Quad-Temporal EDTF & Allen's Interval Algebra, 9-Tier Historical Gazetteer, SKOS-XL Reparative Terminology, W3C Web Annotation + IIIF 3.0, and ARK + Salted Merkle Citation Infrastructure.

---

## 1. Why a Single `Assertion` Primitive Fails

A recurring temptation in knowledge-graph engineering is reducing every domain concept into a single homogeneous RDF-like `Assertion` (or `(subject, predicate, object, confidence)` tuple). In computational history and quantitative social science, ontological homogeneity commits **four severe category errors**:

1. **Conflating the Witness with the Claim (`SourceArtifact` $\neq$ `Assertion`):** A digitized 1885 coroner's inquest, a 1927 Supreme Court opinion (*Gong Lum v. Rice*), or a newspaper scan is an immutable physical/digital witness identified by its cryptographic byte digest (`content_sha256`). Multiple historians and OCR models may extract conflicting transcriptions and claims from the same witness over decades. Treating the document itself as an "assertion" collapses *what exists in the archive* with *what someone claims the archive says*.
2. **Conflating Referent Identity with Propositional Attribution (`Entity` / `Place` $\neq$ `Assertion`):** Historical reasoning requires persistent referents across shifting orthographies, Exclusion-era "paper" aliases, and diachronic territorial reorganizations (e.g., Sweetwater County in *Wyoming Territory* in 1885 vs. the *State of Wyoming* after 1890). Decomposing entities and spatial geometries into flat bags of triples destroys referential indexing and turns probabilistic entity resolution into destructive graph overwrites.
3. **Destroying Columnar Measurement & Denominator Semantics (`StatisticalDataset` $\neq$ Bag of Assertions):** Exploding a 10-million-row census or FBI NIBRS panel into 100 million reified assertion rows inflates storage by $20\times\text{–}50\times$, slows vectorized econometrics by $100\times\text{–}1,000\times$, and erases **dataset-level measurement structure**: universe definitions, population denominator methodologies, `MNAR` missingness regimes, and cataloged administrative reporting breaks.
4. **Treating Specification-Conditional Estimates as Unconditional Facts (`AnalyticalRun` $\neq$ `Assertion`):** An econometric estimate (e.g., $\widehat{\text{ATT}} = -0.11, \text{SE} = 0.03$) has scientific meaning *only* conditionally on `(dataset_id, spec_ast_json, code_version, random_seed, sensitivity_json)`. Flattening model outputs into unconditional `(Policy_A, reduced_outcome_by, -0.11)` triples strips identification assumptions and invites downstream ecological and causal misinterpretation.

---

## 2. The Six Orthogonal Primitives

Implemented in [`src/sonderance/kernel/models.py`](../../src/sonderance/kernel/models.py), Sonderance models qualitative history and quantitative social science through **six minimal, orthogonal primitives** joined cleanly across shared entity, temporal, spatial, and lineage identifiers:

```mermaid
erDiagram
    SOURCE_ARTIFACTS ||--o{ EVIDENCE_SPANS : "contains anchored spans"
    SOURCE_ARTIFACTS ||--o| SOURCE_ARTIFACTS : "provenance_chain_root_id"
    ENTITIES ||--o{ ENTITY_ALIASES : "multilingual/historical names"
    ENTITIES ||--o{ IDENTITY_ASSERTIONS : "probabilistic/CANNOT_LINK"
    PLACES ||--o{ PLACE_LOCATIONS : "9-tier precision geometries"
    PLACES ||--o{ PLACE_RELATIONS : "diachronic partonomy"
    ENTITIES ||--o{ ASSERTIONS : "subject / object referent"
    PLACES ||--o{ ASSERTIONS : "spatial anchor"
    ENTITIES ||--o| R3_CONTEMPORARY_CASE_ENVELOPES : "4-part legal firewall"
    ASSERTIONS ||--|{ ASSERTION_REVISIONS : "immutable version history"
    ASSERTION_REVISIONS ||--o{ ASSERTION_EVIDENCE_LINKS : "SUPPORTS / CONTRADICTS"
    EVIDENCE_SPANS ||--o{ ASSERTION_EVIDENCE_LINKS : "grounds claim"
    ENTITIES ||--o{ HISTORICAL_RELATIONSHIPS : "typed semantic edges"
    ASSERTIONS ||--o{ HISTORICAL_RELATIONSHIPS : "backing / competing"
    ENTITIES ||--o{ CONNECTION_HYPOTHESES : "falsifiable dossiers"
    STATISTICAL_DATASETS ||--o{ ANALYTICAL_RUNS : "immutable CAS Parquet input"
    STATISTICAL_DATASETS ||--o{ FORECAST_REGISTRATIONS : "5-stage gated evaluation"
    PUBLICATION_SNAPSHOTS }o--o{ ASSERTION_REVISIONS : "salted Merkle leaves"
    LINEAGE_NODES ||--o{ LINEAGE_EDGES : "universal dependency DAG"
```

### Canonical Primitive & Table Matrix

| Primitive | SQLAlchemy Models (`table_name`) | Storage & Mutability | Unifying Role in the Qualitative–Quantitative Duality | Maturity Classification |
| :--- | :--- | :--- | :--- | :--- |
| **1. Sources & Evidence Spans** | [`SourceArtifact`](../../src/sonderance/kernel/models.py) (`source_artifacts`), [`EvidenceSpan`](../../src/sonderance/kernel/models.py) (`evidence_spans`) | Immutable bytes in `CAS` (`blobs/`) + append-only SQL rows (`ck_source_synthetic_uri_prefix`). | Preserves untouched primary witnesses, wire-service genealogy (`provenance_chain_root_id`), rights/TK labels, and W3C/IIIF span selectors. | `Implemented and tested` |
| **2. Entities, Non-Destructive Clusters, Places & Vocabularies** | [`Entity`](../../src/sonderance/kernel/models.py) (`entities`), [`EntityAlias`](../../src/sonderance/kernel/models.py) (`entity_aliases`), [`IdentityAssertion`](../../src/sonderance/kernel/models.py) (`identity_assertions`), [`Place`](../../src/sonderance/kernel/models.py) (`places`), [`PlaceLocation`](../../src/sonderance/kernel/models.py) (`place_locations`), [`PlaceRelation`](../../src/sonderance/kernel/models.py) (`place_relations`), [`SkosConcept`](../../src/sonderance/kernel/models.py) (`skos_concepts`) | Versioned relational records with non-destructive `persona_cluster_id` overlays and temporal spatial bounds. | Provides the shared spatiotemporal & conceptual join spine linking qualitative archival mentions to quantitative county/jurisdiction panels. | `Implemented and tested` |
| **3. Versioned Assertions, Relationships & R3 Envelopes** | [`Assertion`](../../src/sonderance/kernel/models.py) (`assertions`), [`AssertionRevision`](../../src/sonderance/kernel/models.py) (`assertion_revisions`), [`AssertionEvidenceLink`](../../src/sonderance/kernel/models.py) (`assertion_evidence_links`), [`HistoricalRelationship`](../../src/sonderance/kernel/models.py) (`historical_relationships`), [`ConnectionHypothesisRecord`](../../src/sonderance/kernel/models.py) (`connection_hypotheses`), [`R3ContemporaryCaseEnvelope`](../../src/sonderance/kernel/models.py) (`r3_contemporary_case_envelopes`) | Append-only revision chains (`uq_assertion_version`) carrying 4-bound EDTF & 5D Epistemic Vectors. | Encodes contestable historical claims, corroboration/contradiction stances, statutory regime dates that parameterize econometric designs, and contemporary defamation firewalls. | `Implemented and tested` |
| **4. Statistical Datasets** | [`StatisticalDataset`](../../src/sonderance/kernel/models.py) (`statistical_datasets`) | Relational measurement manifest (`uq_dataset_slug_version`) + Zstd `.parquet` in `CAS` (`parquet/`). | Preserves `unit_of_analysis`, `universe_definition`, `denominator_methodology`, `missingness_regime` (`MNAR`), and `known_measurement_breaks_json`. | `Implemented and tested` |
| **5. Analytical Runs & Forecast Ledger** | [`AnalyticalRun`](../../src/sonderance/kernel/models.py) (`analytical_runs`), [`ForecastRegistration`](../../src/sonderance/kernel/models.py) (`forecast_registrations`) | Immutable execution manifests with `freshness_status` (`FRESH` / `STALE_DEPENDENCY` / `INVALIDATED_RETRACTED`). | Pins `(dataset_id, spec_ast_json, spec_sha256, code_version, random_seed)` to estimates, sensitivity bounds, pre-registration hashes, and abstention diagnostics. | `Implemented and tested` |
| **6. Synthesis Artifacts & Publication Snapshots** | [`SynthesisArtifact`](../../src/sonderance/kernel/models.py) (`synthesis_artifacts`), [`PublicationSnapshot`](../../src/sonderance/kernel/models.py) (`publication_snapshots`) | Verified `UnderstandingPlan` JSON documents + Salted Envelope Merkle roots (`merkle_root_sha256`). | Binds multi-claim scholarly narratives and visual views exclusively to verified IDs across Primitives 1–5 with zero inline data fabrication. | `Implemented and tested` |

---

## 3. Factoid Prosopography + CIDOC CRMinf v1.2.1 Synthesis

Pure event-centric ontologies (base CIDOC CRM `E5_Event`) prematurely collapse conflicting historical accounts into a single "world truth," while pure Factoid prosopography (King's College London `FPO`) leaves end users with an unintegrated bag of source claims. Sonderance bridges both traditions via **CIDOC CRMinf v1.2.1** (and **CRMsci v3.2** for quantitative observations/forecasts), formalized in [`ComprehensionMode`](../../src/sonderance/kernel/epistemic.py):

```mermaid
flowchart LR
    Src["SourceArtifact (E73 Information Object)"]
    Span["EvidenceSpan (W3C SpecificResource)"]
    I13["AssertionRevision: SOURCE_INTENDED_MEANING (CRMinf I13 Factoid)"]
    I2["AssertionRevision: EVALUATED_HISTORICAL_ASSERTION (CRMinf I2 Belief)"]
    Hyp["AssertionRevision / ConnectionHypothesis: CANDIDATE_HYPOTHESIS"]

    Src -->|"anchored via"| Span
    Span -->|"REPORTS_ALLEGATION_ONLY / SUPPORTS"| I13
    Span -->|"SUPPORTS / CONTRADICTS / QUALIFIES_SCOPE"| I2
    I13 -->|"evaluated alongside corroborating & refuting spans"| I2
    I2 -->|"inspires falsifiable lead"| Hyp
```

- **`SOURCE_INTENDED_MEANING` (CRMinf `I13_Intended_Meaning_Belief` via `I16_Meaning_Comprehension`):** Captures *what a primary source claims* in a strictly truth-neutral manner. For example, an October 1885 Territorial sheriff's statement claiming *"no perpetrators could be identified"* is recorded accurately as a `SOURCE_INTENDED_MEANING` assertion attributed to that official filing—**never** ingested as objective truth into Sonderance's evaluated historical graph. Automated OCR/NLP extractors are restricted exclusively to emitting quarantined `SOURCE_INTENDED_MEANING` candidates.
- **`EVALUATED_HISTORICAL_ASSERTION` (CRMinf `I2_Belief` via `I5_Inference_Making`):** Represents a curated, multi-source historical conclusion (or one side of a `CONTESTED_MULTI_PERSPECTIVE` historiographical debate) backed by explicit `AssertionEvidenceLink` stances (`SUPPORTS`, `CONTRADICTS`, `QUALIFIES_SCOPE`, `REPORTS_ALLEGATION_ONLY`, `DISPUTES_AUTHENTICITY`).
- **`CANDIDATE_HYPOTHESIS`:** Marks an open, falsifiable inference under investigation, visually and structurally segregated from verified consensus.

---

## 4. The 5-Dimensional Epistemic State Vector

A single scalar float (`confidence: 0.85`) is scientifically meaningless in historiography and law: it conflates OCR glyph legibility, wire-service reprint volume, historiographical consensus, and judicial burdens of proof (`NO_BILL_RETURNED` vs. `CIVIL_LIABLE`), while collapsing *"evidence proves $P$ did not happen"* with *"archival silence."*

Implemented in [`EpistemicStateVector`](../../src/sonderance/kernel/epistemic.py) (`src/sonderance/kernel/epistemic.py`) and persisted on every [`AssertionRevision`](../../src/sonderance/kernel/models.py), Sonderance decomposes epistemic state into **five orthogonal, Pydantic-validated dimensions** (paired with `ComprehensionMode`):

| Dimension | Pydantic Field / Model | Controlled Enumerations & Structural Fields | Enforced Code Invariants |
| :--- | :--- | :--- | :--- |
| **1. Open-World Polarity** | `polarity: Polarity` | `AFFIRMED`, `EXPLICITLY_NEGATED`, `DOCUMENTED_ABSENCE_OF_EVIDENCE`, `OPEN_OR_UNDETERMINED` | **Anti-Seshat `NA != 0` Invariant:** Selecting `DOCUMENTED_ABSENCE_OF_EVIDENCE` raises `ValidationError` unless `corroboration_profile.absence_of_evidence_scope` names the exact archive/docket searched and its completeness (preventing missing data from being coded as `0` violence). |
| **2. Historiographical Evidentiary Status** | `evidentiary_status: EvidentiaryStatus` | `PRIMARY_CONTEMPORANEOUS`, `CORROBORATED_MULTI_SOURCE`, `SINGLE_SOURCE_UNCORROBORATED`, `RETROSPECTIVE_TESTIMONY_OR_MEMOIR`, `ALLEGED_UNVERIFIED`, `UNDER_ACTIVE_INVESTIGATION`, `CONTESTED_MULTI_PERSPECTIVE`, `HISTORICAL_CONSENSUS`, `REFUTED_BY_EVIDENCE`, `RETRACTED_BY_AUTHOR_OR_OUTLET`, `KNOWN_DISINFORMATION_OR_FABRICATION` | `KNOWN_DISINFORMATION_OR_FABRICATION` and `REFUTED_BY_EVIDENCE` allow studying historical propaganda/rumor cascades while excluding them from truthy aggregations. |
| **3. Scoped Legal & Institutional Determination** | `legal_determination: LegalDetermination` | `proceeding_type: LegalProceedingType` (`NONE`, `POLICE_CLASSIFICATION`, `CORONER_INQUEST`, `GRAND_JURY`, `CRIMINAL_PROSECUTION`, `HATE_CRIME_STATUTORY_ENHANCEMENT`, `CIVIL_RIGHTS_FEDERAL_PROSECUTION`, `CIVIL_TORT_OR_WRONGFUL_DEATH`, `ADMINISTRATIVE_OR_TRUTH_COMMISSION`, `LEGISLATIVE_OR_DIPLOMATIC_REPARATION`, `APPELLATE_OR_CORAM_NOBIS_REVIEW`); `outcome: LegalOutcome` (17 states incl. `NOT_STATUTORILY_AVAILABLE`, `NO_BILL_RETURNED`, `ACQUITTED`, `CONVICTED`, `REPARATION_OR_INDEMNITY_ENACTED`, `CONVICTION_VACATED_OR_PARDONED`); `burden_of_proof: BurdenOfProof` (6 standards); `divergence_note` | Prevents legal anachronisms (`NOT_STATUTORILY_AVAILABLE` before modern hate-crime statutes existed) and represents cases like Rock Springs 1885 (`GRAND_JURY` -> `NO_BILL_RETURNED` alongside 1887 Congressional `REPARATION_OR_INDEMNITY_ENACTED` and `HISTORICAL_CONSENSUS` on mob violence) without contradiction. |
| **4. Genealogical Corroboration Profile** | `corroboration_profile: CorroborationProfile` | `supporting_evidence_span_count`, `independent_provenance_chain_count`, `contradicting_assertion_count`, `absence_of_evidence_scope` | **Anti-Wire-Echo Invariant:** `independent_provenance_chain_count <= supporting_evidence_span_count`, and `CORROBORATED_MULTI_SOURCE` requires `independent_provenance_chain_count >= 2` (computed via [`count_independent_provenance_chains()`](../../src/sonderance/kernel/lineage.py)). |
| **5. Isolated Extraction Calibration** | `extraction_calibration: ExtractionCalibration` | `origin_mode: ExtractionOriginMode` (`CURATED_HUMAN`, `DETERMINISTIC_RULE`, `HYBRID_MODEL_HUMAN_VERIFIED`, `UNVERIFIED_MACHINE_CANDIDATE`), `ocr_legibility_score`, `span_entailment_prob`, `human_review_status: HumanReviewStatus` | **Strict Machine-Metric Isolation:** `UNVERIFIED_MACHINE_CANDIDATE` is hard-blocked from asserting `HISTORICAL_CONSENSUS` or `CORROBORATED_MULTI_SOURCE` and must transition to `HYBRID_MODEL_HUMAN_VERIFIED` upon `VERIFIED_BY_REVIEWER`. |

### Multi-Account Epistemic Relations & Relationship Semantics

When linking entities or comparing accounts in [`HistoricalRelationship`](../../src/sonderance/kernel/models.py), [`epistemic.py`](../../src/sonderance/kernel/epistemic.py) enforces two additional controlled taxonomies:

- **7-Way `EpistemicRelationType`:** `INDEPENDENT_CORROBORATION`, `WIRE_OR_DERIVATIVE_REPRINT`, `COMPLEMENTARY_COVERAGE`, `TEMPORAL_UPDATE`, `SCOPE_DIVERGENCE`, `INTERPRETIVE_FRAMING_DIVERGENCE`, and `GENUINE_FACTUAL_CONTRADICTION`.
- **11-Way `RelationshipSemantics`:** Explicitly distinguishes `DIRECTLY_DOCUMENTED` and `DOCUMENTED_HISTORICAL_INFLUENCE` from `SHARED_ENTITY_PARTICIPATION`, `SHARED_INSTITUTIONAL_CONTEXT`, `TEMPORAL_ASSOCIATION`, `GEOGRAPHIC_ASSOCIATION`, `STATISTICAL_ASSOCIATION`, `THEMATIC_CONSTELLATION_ANALOGY`, `CANDIDATE_CAUSAL_HYPOTHESIS`, `DISPUTED_RELATIONSHIP`, and `REJECTED_RELATIONSHIP`.

---

## 5. Quad-Temporal EDTF & Generalized Allen's Interval Algebra

### 5.1 Four Orthogonal Temporal Axes

Standard SQL:2011 bitemporality tracks only two clocks. Sonderance separates **four temporal axes** to prevent retrospective anachronisms and temporal data leakage during forecast backtesting:

| Axis | Name | Kernel Model Columns | Example (WWII Incarceration & *Coram Nobis* Vacatur) |
| :--- | :--- | :--- | :--- |
| **`T1`** | **Historical / Valid Time** | `AssertionRevision.valid_edtf`, `valid_min_start`, `valid_max_start`, `valid_min_end`, `valid_max_end`, `valid_precision`, `valid_set_semantics` | `1942-02/1945-09` (when forced incarceration held in the world) |
| **`T2`** | **Source / Reporting Time** | `SourceArtifact.reported_edtf`, `reported_min_ord`, `reported_max_ord` | `1981-07` (when CWRIC congressional commission testimony was recorded) |
| **`T3`** | **System Transaction Time** | `SourceArtifact.ingested_at`, `AssertionRevision.ingested_at` (UTC timestamp) | `2026-12-07T05:30:00Z` (when ingested into Sonderance's ledger) |
| **`T4`** | **Epistemic Revision Time** | `AssertionRevision.epistemic_effective_edtf` | `1983-11-10` (when federal court granted *coram nobis* vacatur) |

### 5.2 4-Bound EDTF Compilation ([`src/sonderance/kernel/edtf.py`](../../src/sonderance/kernel/edtf.py))

[`parse_edtf()`](../../src/sonderance/kernel/edtf.py) compiles **ISO 8601-2:2019 (Library of Congress EDTF Levels 0–2)** expressions—including reduced precision (`YEAR`, `DECADE` `188X`, `CENTURY` `19XX`), uncertainty/approximation qualifiers (`?`, `~`, `%`), unknown/open endpoints (`/`, `..`), continuous intervals (`a/b`), and Level 2 sets (`[a..b]`, `{a..b}`)—into frozen [`FuzzyTemporalBounds`](../../src/sonderance/kernel/edtf.py) proleptic Gregorian day ordinals `(min_start, max_start, min_end, max_end)`.

Crucially, 4-bound compilation preserves the topological distinction between **continuous intervals** and **exclusive one-of-a-set uncertainty**:

- **Continuous Interval (`1942-02/1945-09`):** `SetSemantics.CONTINUOUS_INTERVAL`
  - `min_start = 1942-02-01`, `max_start = 1942-02-28`, `min_end = 1945-09-01`, `max_end = 1945-09-30`.
  - Here `max_start < min_end`, yielding `guaranteed_core_days() = 1,280` days (`1942-03-01` through `1945-08-31`) during which the camp was *definitely* active. A hearing on `1943-06-15` evaluates to `definitely_during == True`.
- **Level 2 One-of-a-Set (`[1942-02..1945-09]`):** `SetSemantics.ONE_OF_SET`
  - Means a single event occurred in *one unknown month* inside that window: `min_start = 1942-02-01`, `max_start = 1945-09-01`, `min_end = 1942-02-28`, `max_end = 1945-09-30`.
  - Here `max_start > min_end`, so `guaranteed_core_days() == 0`. For `1943-06-15`, `definitely_during == False` while `possibly_overlaps_or_cooccurs == True`!

### 5.3 Generalized Allen's 13 Topological Relations

[`evaluate_allen_relations(a, b)`](../../src/sonderance/kernel/edtf.py) evaluates all relevant relations in [`AllenRelation`](../../src/sonderance/kernel/edtf.py) (`before`, `after`, `meets`, `met_by`, `overlaps`, `overlapped_by`, `starts`, `started_by`, `during`, `contains`, `finishes`, `finished_by`, `equals`) partitioned across both [`AllenModality`](../../src/sonderance/kernel/edtf.py) modes:

- **`DEFINITE` (Necessary across all realizations):** e.g., $A\text{ `definitely\_before` }B \iff A.\text{max\_end} < B.\text{min\_start}$; $A\text{ `definitely\_during` }B \iff (B.\text{max\_start} < B.\text{min\_end}) \land (A.\text{min\_start} > B.\text{max\_start}) \land (A.\text{max\_end} < B.\text{min\_end})$.
- **`POSSIBLE` (Consistent with at least one realization):** e.g., $A\text{ `possibly\_before` }B \iff A.\text{min\_end} < B.\text{max\_start}$; $A\text{ `possibly\_overlaps\_or\_cooccurs` }B \iff (A.\text{min\_start} \le B.\text{max\_end}) \land (B.\text{min\_start} \le A.\text{max\_end})$.

---

## 6. Historical Gazetteer & 9-Tier Spatial Precision

Modeled after **Pleiades** and the **World Historical Gazetteer (Linked Places Format v1.3)**, Sonderance forbids placing bare `lat, lon` columns directly on entities or events, splitting historical geography into three tables in [`models.py`](../../src/sonderance/kernel/models.py):

1. **[`Place`](../../src/sonderance/kernel/models.py) (`places`):** Conceptual place identity (`ark_id`, `canonical_name`, Linked Places `feature_class`, and temporal/multilingual endonyms & exonyms in `attested_names_json`).
2. **[`PlaceLocation`](../../src/sonderance/kernel/models.py) (`place_locations`):** Temporally scoped geometry (`geojson_geometry`, `latitude`, `longitude`, `valid_edtf`, `valid_min_start`, `valid_max_end`) carrying `uncertainty_radius_meters` and a mandatory **9-tier [`SpatialPrecision`](../../src/sonderance/kernel/epistemic.py)** classification:
   - `EXACT_PARCEL_OR_STRUCTURE` ($\le 25\text{ m}$; prohibited for `<100`-year private residences under `P05`)
   - `STREET_SEGMENT_OR_INTERSECTION` ($25\text{–}250\text{ m}$)
   - `NEIGHBORHOOD_WARD_OR_CAMP_SECTOR` ($250\text{ m–}2\text{ km}$)
   - `SETTLEMENT_OR_MUNICIPALITY_CENTROID` ($1\text{–}15\text{ km}$; default)
   - `COUNTY_OR_ADMIN_DISTRICT_POLYGON`
   - `HISTORICAL_POLITY_OR_TERRITORY`
   - `ROUTE_OR_CORRIDOR_BUFFER`
   - `UNLOCATED_ATTESTED_TOPONYM` (named in archive; coordinates unknown, `latitude/longitude = NULL`)
   - `LOCATION_UNKNOWN`
3. **[`PlaceRelation`](../../src/sonderance/kernel/models.py) (`place_relations`):** Diachronic administrative succession and overlapping sovereignty (`PART_OF`, `SUCCEEDED_BY`, `OVERLAPS_INDIGENOUS_TERRITORY`) with EDTF validity bounds—accurately representing that Rock Springs in September 1885 lay inside *Wyoming Territory* (`1868/1890-07-10`) and overlapping Shoshone/Bannock/Arapaho treaty lands rather than projecting modern state borders backward.

---

## 7. SKOS-XL Reparative Terminology & Anti-Euphemism Fidelity

Historical archives of racial terror, exclusion laws, and forced incarceration contain state euphemisms (e.g., WWII War Relocation Authority terms `"evacuation"` and `"non-alien"`) alongside derogatory 19th-century racial exonyms and slurs.

- **Never Bowdlerize Primary Witnesses:** [`EvidenceSpan.exact_quote`](../../src/sonderance/kernel/models.py) preserves diplomatic primary text byte-for-byte (with `contains_harmful_historical_language: bool` triggering UI trauma/harm advisories).
- **Controlled [`SkosConcept`](../../src/sonderance/kernel/models.py) (`skos_concepts`) Separation:** Every controlled concept stores a respectful, community-aligned `pref_label_en` (`skos:prefLabel`) and `scope_note` (following **Densho** and reparative archival description standards), while reifying historical and multilingual lexical forms inside `labels_xl_json` (`CONTEMPORARY_PREFERRED`, `COMMUNITY_ENDONYM`, `HISTORICAL_ADMINISTRATIVE`, `HISTORICAL_EXONYM`, and `DEROGATORY_HISTORICAL_SLUR` mapped as `skos:hiddenLabel` so full-text search across historical newspapers retrieves records without surfacing slurs as UI facet labels).

---

## 8. W3C Web Annotation + IIIF 3.0 Resilient Grounding

Character offsets alone (`char_start..char_end`) break under Unicode normalization or OCR re-runs. Every [`EvidenceSpan`](../../src/sonderance/kernel/models.py) implements **selector defense-in-depth** aligned with the **W3C Web Annotation Data Model** and **IIIF Presentation/Image API 3.0**:

- **Dual Text Selectors:** Stores `exact_quote` accompanied by `prefix_context` and `suffix_context` (`TextQuoteSelector`) *plus* `char_start` and `char_end` (`TextPositionSelector`), hashed deterministically in `span_sha256`.
- **IIIF Scan Region Anchors:** Stores `iiif_canvas_uri` and `iiif_xywh` (`FragmentSelector`, e.g., `xywh=1240,880,620,310`), allowing any IIIF-compatible viewer (Mirador, Clover) to render exact archival facsimile crops alongside diplomatic transcriptions and optional `translation_en` glosses.

---

## 9. ARK Persistent Identifiers, Salted Merkle Snapshots & Multi-Format Citations

### 9.1 15-Shoulder ARK Namespace ([`src/sonderance/kernel/ids.py`](../../src/sonderance/kernel/ids.py))

[`mint_ark()`](../../src/sonderance/kernel/ids.py) mints deterministic, human-inspectable **Archival Resource Keys** (`ark:/{naan}/{shoulder}/{kind}/{slug}[/v{version}]`, default NAAN `99999`, shoulder `sond`) across all 15 [`ArkObjectKind`](../../src/sonderance/kernel/ids.py) granularities:

`src` (`SOURCE`), `span` (`SPAN`), `ent` (`ENTITY`), `place` (`PLACE`), `vocab` (`VOCAB`), `asrt` (`ASSERTION`), `rel` (`RELATIONSHIP`), `hyp` (`HYPOTHESIS`), `ds` (`DATASET`), `run` (`ANALYTICAL_RUN`), `fcst` (`FORECAST`), `task` (`TASK`), `contrib` (`CONTRIBUTION`), `snap` (`SNAPSHOT`), and `plan` (`PLAN`).

### 9.2 Salted Envelope Merkle Snapshots ([`src/sonderance/kernel/citations.py`](../../src/sonderance/kernel/citations.py))

Hashing raw JSON payloads directly into a Merkle tree creates an irresolvable conflict between **reproducibility** and **privacy/consent takedowns**: redacting one witness's testimony would invalidate the Merkle root for an entire 100,000-assertion scholarly edition, while leaving an unsalted SHA-256 hash of short PII exposes names to rainbow-table dictionary recovery.

Sonderance resolves both via **RFC 8785 JCS + Per-Record Salted HMAC Commitments + RFC 6962 Domain-Separated Binary Merkle Trees**:

1. **Leaf Commitment:** Each `Assertion` holds an independent 256-bit random `record_salt_hex` (`generate_record_salt()`). Its `AssertionRevision` computes:
   $$\text{commitment}_i = \text{HMAC-SHA256}\big(\text{salt}_i,\, \text{JCS}(\text{payload}_i)\big)$$
2. **RFC 6962 Tree Construction (`compute_merkle_root_and_proofs`):** Leaf hashes prepend `0x00` ($\text{SHA256}(\texttt{0x00} \parallel \text{commitment}_i)$) and internal parent nodes prepend `0x01` ($\text{SHA256}(\texttt{0x01} \parallel L \parallel R)$) to prevent second-preimage attacks, promoting odd nodes cleanly without self-duplication ambiguity.
3. **Zero-Breakage Redaction (`execute_assertion_tombstone`):** When Record $k$ is tombstoned (e.g., `CONSENT_WITHDRAWN` or `LIVING_PERSON_PRIVACY_REDACTION`), Sonderance shreds `record_salt_hex = None` and redacts `summary_statement` while retaining `salted_commitment_hex` in the published snapshot. Without the 256-bit salt, `commitment_k` is cryptographically indistinguishable from random noise, **yet every unredacted record $i \neq k$ continues to pass `verify_merkle_inclusion()` against the original immutable `PublicationSnapshot.merkle_root_sha256`!**

### 9.3 Universal 17-Table Citation Bundles, FAIR Signposting & Content-Negotiated `/ark:/...` Resolution

[`generate_citation_bundle(session, ark_id=..., base_url=...)`](../../src/sonderance/kernel/citations.py) and [`resolve_ark_representation()`](../../src/sonderance/kernel/citations.py) (exposed at `GET/HEAD /ark:/{naan}/{shoulder}/{ark_tail}`) resolve **any citable ARK across all 17 ARK-bearing Kernel tables** (`AssertionRevision`, `Assertion`, `EvidenceSpan`, `SourceArtifact`, `Entity`, `Place`, `SkosConcept`, `HistoricalRelationship`, `ConnectionHypothesisRecord`, `StatisticalDataset`, `SpatialCrosswalk`, `AnalyticalRun`, `ForecastRegistration`, `ResearchTask`, `ContributionRecord`, `PublicationSnapshot`, and `SynthesisArtifact`):

- **Active Records (`status: "ACTIVE"`):** Generates deterministic **CSL-JSON**, **BibTeX**, **RIS (`application/x-research-info-systems`)**, **APA 7th**, **LOUD JSON-LD 1.1** (`W3C Web Annotation` + `PROV-O` + `dcterms` `@context`), **NISO Z39.88-2004 COinS**, and verified **ORCID author URIs** (`https://orcid.org/XXXX-XXXX-XXXX-XXXX` resolved from active [`StewardIdentity`](../../src/sonderance/kernel/models.py) records).
- **FAIR Signposting Level 1 (RFC 8574) & Level 2 (RFC 9264):** [`build_fair_signposting_links()`](../../src/sonderance/kernel/citations.py) emits typed HTTP `Link` headers (`rel="cite-as"`, `rel="type"`, `rel="describedby"` for CSL-JSON/BibTeX/RIS/JSON-LD, `rel="author"` ORCID URIs, `rel="license"`, and `rel="linkset"`) alongside `application/linkset+json` documents.
- **Zotero Translator & Scholarly HTML Folio (`Accept: text/html`):** Renders a self-contained HTML5 bibliographic folio embedding Highwire Press / Google Scholar `<meta name="citation_*">` tags, Dublin Core `<meta name="DC.*">` tags, `<script type="application/ld+json">`, `<span class="Z3988" title="...">` COinS, and cryptographic SHA-256 verification receipts for one-click Zotero Connector capture.
- **Governance & Tombstone Enforcement:** Enforces Two-Lattice `TK`/`BC` cultural stewardship (`403 CULTURAL_STEWARDSHIP_RESTRICTED`), opt-in `R2`/`R3` trauma gates (`403 TRAUMA_CONTENT_GATE_REQUIRED`), and **HTTP `410 Gone` COAR / W3C ActivityStreams `Tombstone`** responses on redacted records—guaranteeing published scholarly links never leak shredded PII or decay into opaque `404 Not Found` errors.
