# ADR-004: Quad-Temporal ISO 8601-2 EDTF Algebra & Uncertainty-Graded Historical Geography

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/edtf.py`, `src/sonderance/kernel/epistemic.py` (`SpatialPrecision`), `src/sonderance/kernel/models.py` (`Place`, `PlaceLocation`, `PlaceRelation`, `AssertionRevision`, `SourceArtifact`)

---

## 1. Context

Standard transactional databases assume every event has a single exact ISO timestamp (`2026-05-14T12:00:00Z`) and a single modern WGS84 `(lat, lon)` coordinate pair. In multi-century historical and socio-legal scholarship, both assumptions actively falsify data:

1. **Artificial Date Imputation & Retrospective Data Leakage:** Primary sources routinely specify reduced-precision, approximate, uncertain, or set-bounded dates (*"circa May 1921"*, *"one month between Feb 1942 and Sept 1945"*, *"in the 1880s"*). Auditing existing historical violence databases revealed widespread forced imputation (e.g., coercing unknown months to `January 1` and unknown days to the `15th`), manufacturing fake seasonal spikes. Furthermore, standard 2-axis SQL:2011 bitemporality conflates *when an event occurred*, *when a witness testified decades later*, *when a court vacated a conviction*, and *when a row entered our database*—causing severe lookahead leakage in historical backtests.
2. **False Spatial Precision & Shifting Polities:** Geocoding `"somewhere in Sweetwater County, Wyoming Territory (1885)"` to a modern municipal street-corner pin creates false building-level precision, erases territorial-to-statehood transitions (Wyoming admitted 1890) and overlapping Shoshone/Bannock/Arapaho lands, and violates contextual privacy when applied to `<100`-year residential incidents.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Standard SQL `DATE` / `TIMESTAMPTZ` + Imputation Flag** | Store a single `DATE` column (defaulting unknown month/day to `01-01`) plus a boolean `date_is_approximate`. | Destroys interval width, cannot distinguish a continuous 3-year camp duration (`1942-02/1945-09`) from a single event occurring at an unknown point inside that window (`[1942-02..1945-09]`), and biases temporal statistics. |
| **A2. PostgreSQL-Only `tstzrange` (2-Bound Interval)** | Represent every fuzzy date using a 2-endpoint range `[lower, upper]`. | A 2-bound interval `[1942-02-01, 1945-09-30]` **still conflates** continuous duration with single-point uncertainty over `[1942-02..1945-09]` (which requires 4 bounds so `max_start` vs. `min_end` separates guaranteed duration from point uncertainty), and breaks SQLite dialect parity. |
| **A3. Flat `(latitude, longitude)` Columns on `Entity` / `Assertion`** | Attach point coordinates directly to events and places. | Cannot represent unlocated attested toponyms (`geometry = NULL`), vanished settlements, diachronic territorial partonomy, or spatial precision halos. |

---

## 3. Decision

### 3.1 Quad-Temporal Modeling & 4-Bound EDTF Compiler (`src/sonderance/kernel/edtf.py`)

1. **Four Orthogonal Temporal Axes:**
   - **$T_1$ (Historical / Valid Time):** Stored on `AssertionRevision` (`valid_edtf` + 4 integer proleptic Gregorian day-ordinal columns: `valid_min_start`, `valid_max_start`, `valid_min_end`, `valid_max_end`, plus `valid_precision` and `valid_set_semantics`).
   - **$T_2$ (Source / Reporting Time):** Stored on `SourceArtifact` (`reported_edtf`, `reported_min_ord`, `reported_max_ord`).
   - **$T_3$ (System Transaction Time):** Immutable UTC clock `ingested_at` across all append-only records.
   - **$T_4$ (Epistemic Revision Time):** `AssertionRevision.epistemic_effective_edtf` recording when a legal verdict, vacatur, reparation, or historiographical revision took effect.
2. **Native ISO 8601-2:2019 (LoC EDTF Levels 0–2) Compilation (`parse_edtf`):**
   - Deterministically compiles exact dates (`1885-09-02`), uncertainty/approximation qualifiers (`?`, `~`, `%`), unspecified digits (`188X`, `1921-05-XX`), open/unknown intervals (`1942-02/`, `1942-02/..`), continuous intervals (`1942-02/1945-09` $\implies \texttt{max\_start} < \texttt{min\_end}$, positive `guaranteed_core_days()`), and Level 2 set expressions (`[1942-02..1945-09]` $\implies \texttt{max\_start} > \texttt{min\_end}$, `SetSemantics.ONE_OF_SET`) into `FuzzyTemporalBounds`.
3. **Generalized Modal Allen's Interval Algebra (`evaluate_allen_relations`):**
   - Evaluates all 13 Allen (1983) topological relations (`before`, `after`, `meets`, `met_by`, `overlaps`, `during`, `contains`, `equals`, etc.) across two modalities: **`DEFINITE`** (holds for every valid realization inside the 4-bound envelope) and **`POSSIBLE`** (holds for at least one valid realization), using integer-ordinal range indexes portable identically across SQLite and PostgreSQL.

### 3.2 Tripartite Historical Gazetteer & 9-Tier `SpatialPrecision` (`models.py`, `epistemic.py`)

Following the **Pleiades** and **World Historical Gazetteer (Linked Places Format v1.3)** pattern:
1. **`Place`** models the conceptual historical place (`canonical_name`, `feature_class`, `attested_names_json` preserving endonyms vs. colonial exonyms).
2. **`PlaceLocation`** stores temporally scoped (`valid_edtf`) coordinates/GeoJSON geometries paired with a mandatory 9-tier **`SpatialPrecision`** enum and `uncertainty_radius_meters`:
   - `EXACT_PARCEL_OR_STRUCTURE`, `STREET_SEGMENT_OR_INTERSECTION`, `NEIGHBORHOOD_WARD_OR_CAMP_SECTOR`, `SETTLEMENT_OR_MUNICIPALITY_CENTROID`, `COUNTY_OR_ADMIN_DISTRICT_POLYGON`, `HISTORICAL_POLITY_OR_TERRITORY`, `ROUTE_OR_CORRIDOR_BUFFER`, `UNLOCATED_ATTESTED_TOPONYM` (`lat/lon = None`), and `LOCATION_UNKNOWN`.
3. **`PlaceRelation`** models diachronic partonomy and territorial overlap (`PART_OF`, `OVERLAPS_INDIGENOUS_TERRITORY`) with EDTF validity bounds.

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:** Allen (*CACM*, 1983) formalized the 13 interval relations; Library of Congress / ISO 8601-2:2019 standardized EDTF Levels 0–2; Grossner & Mostern (*World Historical Gazetteer / Linked Places*) and *Pleiades* established tripartite place/name/location separation; Schroeder (2007), Eckert et al. (2020), and Ferrara, Testa, & Zhou (2024) proved historical U.S. county boundary shifts induce severe denominator artifacts unless harmonized in equal-area projections (`EPSG:5070`).
- **Verified Empirical Observations:** Eliminates the `Jan 1` / `15th` imputation artifact verified in *Monroe & Florence Work Today*'s `mwt_date_txt` field while supporting zero-lookahead forecast backtest cutoffs ($\max T_2, T_4 \le t_{\text{cut}}$).
- **Open Research Frontiers:** Probabilistic temporal density priors over fuzzy EDTF intervals (e.g., uniform vs. seasonal hazard weighting inside `188X`) when aggregating sub-annual point processes.

---

## 5. Tradeoffs & Consequences

- **Positive:** 100% lossless preservation of archival temporal and spatial uncertainty; zero dialect lock-in (pure 32-bit integer proleptic ordinals index identically in SQLite B-trees and PostgreSQL); built-in privacy coarsening for $<100$-year `R3` records via `SETTLEMENT_OR_MUNICIPALITY_CENTROID`.
- **Negative / Accepted Costs:** Proleptic Gregorian ordinals in `edtf.py` currently target Common Era dates (`0001-01-01` to `9999-12-31`, plus `NEG_INF_ORDINAL` / `POS_INF_ORDINAL` sentinels), requiring extension if pre-1 CE archaeological periods are ever added; frontend map renderers must support uncertainty halos and `NULL`-geometry toponym lists rather than naive pin clusters.

---

## 6. Explicit Reversal Conditions

1. **Pre-1 CE / Non-Gregorian Calendar Expansion:** If Sonderance expands beyond modern/early-modern history into pre-1 CE antiquity or requires native Julian-to-Gregorian dual-switchover arithmetic prior to 1582/1752, `edtf.py` ordinal conversion (`_to_ordinal`) will be widened from `datetime.date.toordinal()` to signed astronomical Julian Day Numbers (`JDN`).
2. **Sub-Day Event Cascades:** If high-frequency hourly chronolocation (e.g., minute-by-minute reconstruction of an urban riot or court-filing sequence) requires sub-day Allen algebra, the 4-bound integers will widen from day ordinals to `BIGINT` UTC epoch seconds while preserving exact 4-bound semantics.
