# ADR-003: Six Orthogonal Domain Primitives & Five-Dimensional Epistemic State Vector

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/models.py`, `src/sonderance/kernel/epistemic.py`, `src/sonderance/kernel/lineage.py`

---

## 1. Context

Two symmetrical modeling errors plague historical and social-scientific platforms:

1. **The "Everything-Is-An-Assertion" Ontological Collapse:** Attempting to represent primary archival documents, historical persons/places, multi-million-row statistical panels, specification-conditional econometric regressions, and multi-claim narrative syntheses using a single uniform `Assertion` triple primitive commits severe category errors—conflating brute archival witnesses with interpretive claims, erasing dataset-level denominator/missingness rules, and stripping causal identification assumptions from regression coefficients.
2. **The Scalar `confidence: 0.85` Fallacy:** Conversely, attaching a single floating-point confidence number $\in [0, 1]$ to historical claims collapses at least five incommensurable dimensions: *(i)* whether a text *affirms*, *explicitly negates*, or exhibits *documented archival silence* (`NA` vs. `0`); *(ii)* what a hostile 1885 newspaper *claimed* versus what historians *conclude*; *(iii)* legal/procedural outcomes (such as a complicit grand jury returning `NO_BILL` or a hate-crime statute not yet existing) versus factual reality; *(iv)* 35 newspapers reprinting one Associated Press wire story versus 3 independent eyewitnesses; and *(v)* OCR/LLM extraction calibration versus historiographical consensus.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Single Universal `Assertion` / RDF Triple Primitive** | Model sources, entities, census cells, and regression outputs uniformly as `(subject, predicate, object, confidence)` rows. | Explodes 40M-row statistical tables by 20x–50x; severs econometric estimates from their covariate/DAG specifications; conflates primary witness custody with extracted claims. |
| **A2. Full 80-Class / 160-Property Native CIDOC-CRM Schema** | Instantiate every CIDOC-CRM (`E5_Event`, `E13_Attribute_Assignment`, `E52_Time-Span`, etc.) class as separate relational tables. | Induces "ontology paralysis" and 10-way SQL join complexity for routine queries while obscuring tabular econometric workflows. |
| **A3. Flat Single-Truth Domain Tables (`events`, `victims`)** | Traditional relational tables storing one canonical casualty count, motive, and date per historical incident. | Forces curators to overwrite competing primary witnesses into a single "winner" row, destroying historiographical dissent (verified failure mode in tabular lynching inventories). |
| **A4. Scalar Bayesian/Heuristic `confidence_score` Float** | Rank and filter claims using a single `[0.0, 1.0]` float. | Violates Kolmogorov independence under wire-service reprints, conflates `NA` with `0` (the Seshat *Nature* 2021 retraction bug), and falsifies legal vs. historical truth divergence. |

---

## 3. Decision

### 3.1 Six Orthogonal Canonical Primitives (`src/sonderance/kernel/models.py`)

Sonderance partitions domain reality into **six orthogonal primitives**, unified downstream by the **Universal Provenance & Lineage DAG** (`LineageNode`, `LineageEdge`):

1. **Primitive 1 — `SourceArtifact` & `EvidenceSpan` (Witness Custody):** Immutable witness bytes (`content_sha256` in CAS), genealogical reprint parent pointer (`provenance_chain_root_id`), orthogonal rights/protocol tags (`copyright_status_uri`, `tk_bc_labels_json`), and W3C Web Annotation / IIIF 3.0 sub-document selectors (`exact_quote`, `prefix_context`, `suffix_context`, `char_start`, `char_end`, `iiif_canvas_uri`, `iiif_xywh`). Zero truth claims reside here.
2. **Primitive 2 — `Entity`, `EntityAlias`, `IdentityAssertion`, `Place` & `SkosConcept` (Referents & Vocabularies):** Non-destructive entity referents (supporting `ATTESTED_UNNAMED` victims, `persona_cluster_id` views, Fellegi-Sunter `IdentityAssertion` weights + `CANNOT_LINK` homonym separation, diachronic `Place`/`PlaceLocation`/`PlaceRelation` geography, and SKOS-XL reparative terminology).
3. **Primitive 3 — `Assertion`, `AssertionRevision`, `HistoricalRelationship`, `ConnectionHypothesisRecord` & `R3ContemporaryCaseEnvelope` (Contested Propositional Knowledge):** Stable proposition roots (`Assertion`) linked to append-only `AssertionRevision` states carrying Quad-Temporal bounds, `AssertionEvidenceLink` stances (`SUPPORTS`, `CONTRADICTS`, `QUALIFIES_SCOPE`, `REPORTS_ALLEGATION_ONLY`, `DISPUTES_AUTHENTICITY`), typed relationships, falsifiable hypotheses, and the 4-part contemporary legal firewall.
4. **Primitive 4 — `StatisticalDataset` (Columnar Measurement Frames):** Versioned quantitative panels backed by immutable CAS Parquet files (`parquet_sha256`) declaring `unit_of_analysis`, `universe_definition`, `denominator_methodology`, `source_modality`, `missingness_regime` (default `"MNAR"`), and `known_measurement_breaks_json`.
5. **Primitive 5 — `AnalyticalRun` & `ForecastRegistration` (Specification-Conditional Computations):** Immutable computational executions pinning `dataset_id`, `epistemic_rung` (`AnalyticalEpistemicRung`), `spec_ast_json` (`spec_sha256`), `code_version`, `random_seed`, `estimates_json`, `uncertainty_json`, `sensitivity_json`, and DAG `freshness_status`.
6. **Primitive 6 — `SynthesisArtifact` & `PublicationSnapshot` (Grounded Syntheses & Editions):** Persisted `UnderstandingPlan` views and RFC 6962 Salted-Envelope Merkle snapshots referencing Primitives 1–5 exclusively by cryptographic ID/ARK.

### 3.2 Five-Dimensional `EpistemicStateVector` (`src/sonderance/kernel/epistemic.py`)

Every `AssertionRevision` validates a frozen `EpistemicStateVector` separating:
1. **`ComprehensionMode`** (`SOURCE_INTENDED_MEANING` [CRMinf `I13`] vs. `EVALUATED_HISTORICAL_ASSERTION` [CRMinf `I2`] vs. `CANDIDATE_HYPOTHESIS`);
2. **`Polarity`** (`AFFIRMED`, `EXPLICITLY_NEGATED`, `DOCUMENTED_ABSENCE_OF_EVIDENCE`, `OPEN_OR_UNDETERMINED`);
3. **`EvidentiaryStatus`** (11-state historiographical taxonomy from `PRIMARY_CONTEMPORANEOUS` and `CORROBORATED_MULTI_SOURCE` to `CONTESTED_MULTI_PERSPECTIVE`, `REFUTED_BY_EVIDENCE`, and quarantined `KNOWN_DISINFORMATION_OR_FABRICATION`);
4. **`LegalDetermination`** (`proceeding_type`, `outcome` including `NOT_STATUTORILY_AVAILABLE` and `NO_BILL_RETURNED`, `burden_of_proof`, `divergence_note`);
5. **`CorroborationProfile` & Isolated `ExtractionCalibration`** (`supporting_evidence_span_count` vs. `independent_provenance_chain_count` computed via `count_independent_provenance_chains`, strictly isolated from `ocr_legibility_score` and `span_entailment_prob`).

Hard model validators in `EpistemicStateVector.enforce_epistemic_invariants` reject: *(i)* `DOCUMENTED_ABSENCE_OF_EVIDENCE` without `absence_of_evidence_scope`, *(ii)* `CORROBORATED_MULTI_SOURCE` when `independent_provenance_chain_count < 2`, and *(iii)* `UNVERIFIED_MACHINE_CANDIDATE` claiming `HISTORICAL_CONSENSUS` or `CORROBORATED_MULTI_SOURCE`.

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:** Grounded directly in KCL's Factoid model (Bradley & Short 2005; Bradley & Pasin 2015), **CIDOC CRMinf v1.2.1** (April 2026) and **CRMsci v3.2** (May 2026), Nanopublication tripartite provenance separation (Groth et al. 2010), Stoler's (2009) reading along the archival grain, and **Beheim et al. (*Nature*, 2021)** demonstrating how recoding 61% missing observations (`NA`) to `0` forced the retraction of Whitehouse et al.'s Seshat study.
- **Verified Empirical Observations:** Resolves the exact structural limitations audited in *Monroe & Florence Work Today* (flat-row overwriting of multi-source discrepancies) and *American Stories* (syndicated wire-reprint inflation across regional newspapers).
- **Open Research Frontiers:** Automating syndicated wire-dispatch genealogy clustering across cross-lingual translations (e.g., English AP dispatches translated into Spanish, Chinese, or Yiddish press).

---

## 5. Tradeoffs & Consequences

- **Positive:** Eliminates category errors between qualitative historiography and quantitative econometrics while bridging them cleanly via shared `Entity`/`Place` crosswalks and `LineageEdge`s; makes `NA -> 0` corruption and wire-echo false corroboration type-errors at write time.
- **Negative / Accepted Costs:** Higher ingestion schema discipline compared to untyped key-value or single-float confidence tables; client consumers must render structured epistemic badges rather than sorting naively by `WHERE confidence > 0.8`.

---

## 6. Explicit Reversal Conditions

1. **Primitive Boundary Extension:** A 7th canonical primitive may be introduced **only if** a new domain artifact class (e.g., executable formal legal statute state-machines) cannot be losslessly represented within Primitives 1–6 without violating Third Normal Form or breaking `LineageNode` invalidation semantics.
2. **Epistemic Vector Extension:** Additional sub-dimensions may be added to `EpistemicStateVector` via backward-compatible Pydantic defaults if domain evaluation in `Sonderance-Eval` identifies an epistemic ambiguity not captured by the current 5 orthogonal dimensions, **never** by reverting to a scalar confidence float.
