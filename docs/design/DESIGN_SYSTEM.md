# Sonderance `v19` Progressive UI/UX Design System

## 1. Philosophy: Calm Epistemic Precision

Sonderance is a public historical intelligence, partial-identification econometric, and polycentric archival stewardship platform. Its `v19` interface rejects BI dashboard clutter, card grids, bold marketing headlines, and false visual certainty in favor of a serene, typographically disciplined reading stage where evidence, uncertainty, and primary witnesses unfold progressively on demand.

Every visual decision serves three non-negotiable principles:
1. **Epistemic Honesty First:** Partial-identification bounds (`Manski`, `HonestDiD`) never render a central point line or midpoint trend (`forbid_central_point_line: true`). Historical locations render 9-tier uncertainty halos rather than false exact pins. Active contemporary legal cases enforce a quadripartite firewall (`R3`) separating documented events, charging instruments under presumption of innocence, attributed motives, and adjudicated findings.
2. **Progressive Visual Discipline:** Never dump 5–6 charts onto a single inquiry view. Each inquiry summons only the 1–2 visual instruments matched to its epistemic modality below the spoken synthesis, stepping monotonically through `L0 Summary → L1 Context → L2 Methods → L3 Primary Witness`.
3. **100% Offline Longevity:** Zero external CDN dependencies (no Google Fonts, no external JS/CSS/map tiles). All typography, WebGL1 shaders, Albers 50-state + D.C. cartography, and SVG visual grammars operate completely offline.

---

## 2. Dual-Theme Surface & Signal Palette

Users toggle seamlessly between **Daylight Porcelain** (default) and **Deep Obsidian** using the `[T]` theme toggle (or pressing `T` outside form controls). Every text, badge, rule, and SVG data mark meets or exceeds **WCAG 2.1 AA** contrast (`>= 4.5:1` for text, `>= 3.0:1` for non-text graphics) in both themes.

| Token | Daylight Porcelain (`[data-theme="light"]`) | Deep Obsidian (`[data-theme="dark"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--bg` | `#F3F1EC` | `#0A0E12` | Primary stage background |
| `--bg-elevated` | `#FAF8F4` | `#11161C` | Elevated figure & drawer surfaces |
| `--bg-subtle` | `#EAE6DE` | `#161D25` | Quiet structural fills & controls |
| `--ink` | `#161A1E` | `#EDEAE3` | Primary speaking lead ink (`.tone-ink`) |
| `--grey` | `#545B62` | `#9CA4AC` | Secondary speaking continuation ink (`.tone-grey`) |
| `--rule` | `rgba(22, 26, 30, 0.14)` | `rgba(237, 234, 227, 0.16)` | Architectural hairlines |
| `--rule-strong` | `rgba(22, 26, 30, 0.34)` | `rgba(237, 234, 227, 0.34)` | Axis baselines & drawer boundaries |
| `--signal-oxblood` | `#8B261D` | `#F08074` | Abstention, R2/R3 alerts, measurement breaks, LISA High-High |
| `--signal-prussian` | `#194A6B` | `#77B7E5` | Verified intervals, citations, LISA Low-Low, primary series |
| `--signal-amber` | `#7A4B08` | `#E5B25D` | Contested accounts, staleness, denominator/FIPS guards |
| `--signal-sage` | `#1E5A3E` | `#6CC69A` | Fresh lineage, corroborated claims, audited NCVS frames |
| `--signal-violet` | `#5B3B8C` | `#B89CE8` | Treaty polygons, cross-community coalition links |

---

## 3. Two-Tone Thin Speaking Typography (`font-weight: 300`)

Sonderance speaks in a calm, light-weight voice rather than shouting in heavy sans-serif headers:
- **Primary Voice (`.speaking-voice`):** `font-weight: 300`, generous line-height (`1.45`–`1.68`), max prose measure `68ch`.
  - `.tone-ink`: Lead clause or primary synthesis statement rendered in `--ink`.
  - `.tone-grey`: Analytical continuation, contextual scope, or epistemic caveat rendered in `--grey`.
- **Forbidden Anti-Patterns:**
  - Never use fat `font-weight: 600` or `700` display headlines.
  - Never add all-caps eyebrow kickers (`text-transform: uppercase` kicker banners above every block).
  - Never assemble `·` middle-dot metadata chains in mastheads or headers.
  - Never inject unrequested global search boxes or multi-column BI KPI card grids.
- **Offline Font Stack:**
  - Editorial Serif: `'Iowan Old Style', 'Palatino Linotype', 'Book Antiqua', Georgia, serif`
  - UI Sans: `'Inter', -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', system-ui, sans-serif`
  - Tabular Mono: `'SFMono-Regular', 'JetBrains Mono', ui-monospace, Menlo, Consolas, monospace` (`font-variant-numeric: tabular-nums lining-nums`)

---

## 4. Feathered Dual-Mode WebGL1 `8x8` Bayer `SentinelCanvas`

The `SentinelCanvas` component provides a quiet, meditative visual anchor on the Inquiry stage:
- **Shader Discipline:** Pure WebGL1 (`GLSL ES 1.00`) fragment shader evaluating an exact `8x8` Bayer ordered-dithering threshold matrix, with automatic graceful 2D canvas fallback in environments without WebGL hardware acceleration.
- **Dual Modes:**
  - `mode="human"`: Archival human-witness presence framed inside a continuous 360-degree radial feathered vignette fading softly to transparent stage background — activated for human-witness historical and contemporary `R3` cases (*Jacky Jie Cai Liang 2026*, *Vincent Chin 1982*, *Tulsa 1921*, *Elaine 1919*, *Rock Springs 1885*, *LA 1871*, *EO 9066 / Topaz*, etc.).
  - `mode="sphere"`: Quiet geometric harmonic sphere for quantitative, partial-identification, causal, spatial, and forecast-abstention inquiries.
- **Zero DOM Remounts on Hover:** Hovering or focusing any question in the 8-facet progressive case selector updates only the target mode uniform (`u_modeMix`) smoothly in place — never unmounting, remounting, or shifting the stage DOM.

---

## 5. Eight-Facet Progressive Case Selector & Modality-Matched Visual Grammar

All 32+ multi-community backend entities and quantitative panels are reachable through calm, plain-human-language questions grouped across 8 facets:
`All`, `Cross-Community`, `Asian American`, `Black`, `Indigenous`, `Latino`, `Faith & Coalitions`, `Quantitative`.

Selecting a question compiles a live `/api/v1/understand` plan and progressively discloses **only the 1–2 visual instruments matched to its epistemic modality**:

| Modality / Case Type | Summoned Visual Instrument(s) |
| :--- | :--- |
| Contemporary `R3` / Statutory Divergence (*Jacky Liang 2026*, *Vincent Chin 1982*) | `QuadripartiteR3FirewallCard` + `FuzzyTimelineChart` or `ProvenanceLineageDagChart` |
| Spatial Gazetteer / Treaty / Aggregate LISA | `AlbersSpatialMapChart` (50-state + D.C. Albers Equal-Area: Historical Halos & Treaty Polygons OR Cliff-Ord Moran's `I` / BH-FDR LISA & 2021 NIBRS Coverage) |
| Staggered Policy Causal DiD | `CausalEventStudyChart` + `HonestDidBreakdownChart` (central-line-free Rambachan-Roth `M̄*` fan) |
| Reporting Gap & Census Regimes | `DualModalityReportingChart` (FBI UCR/NIBRS vs. BJS NCVS ~30x gap + 1870–2024 Census racial-taxonomy breaks) |
| Provenance / Multi-List Massacres | `ProvenanceLineageDagChart` (wire-reprint collapse to root chain) + `MseCaptureRecaptureChart` (HRDAG K=3 dark-figure intervals) |
| Forecast Abstention / Partial-ID | `EpistemicAbstentionCard` + `ManskiBoundsChart` (`forbid_central_point_line: true`, interactive `γ` slider) |
| Corpus Stratification & Selection Bias | `CaseStratificationObservatory` (Shannon scale/salience evenness, lethal vs. non-lethal coverage balance, missingness regimes, interactive 2-/3-channel HRDAG MSE capture-recapture, and filterable 90-case profile directory with clickable ARKs) |

Every claim badge, chart mark, map halo, case profile ARK, and DAG edge is clickable and keyboard-accessible (`Enter` / `Space`) to summon the split-screen `EvidenceDrawer` via persistent ARK IDs.

---

## 6. Ring-0 Ethical & Epistemic Visual Guardrails

- **No Central Point Line in Partial Identification:** Both `ManskiBoundsChart` and `HonestDidBreakdownChart` set `data-forbid-central-line="true"` and strictly omit central `<path>`, `<polyline>`, `<circle>`, or midpoint lines inside partial-identification regions.
- **Rolling-Agency `R2`/`R3` Trauma Gate:** Defaults to `false` (gated). Verbatim distressing witness quotes are never shown until explicit user opt-in.
- **`P06` Minor & Living-Person Redaction:** Active `R3` cases display explicit `P06` redaction badges and presumption-of-innocence notices across every charge track.
- **Compile-Time Prohibited Estimand & Ecological Fallacy Enforcement:** Backend Ring-0 rejects predictive policing, individual risk scoring, and sub-municipal LISA targeting at compile time and surfaces structured diagnostics.

---

## 7. Progressive Workbenches, URL Deep-Linking & Code-Split Architecture

To keep the landing inquiry stage calm while exposing the full research, regional econometric, and stewardship infrastructure on demand, workbenches are lazily code-split via `React.lazy()` and synchronized to shareable URL parameters (`web/src/utils/urlSync.ts`) with full browser Back/Forward `popstate` support (`?view=understanding|dynamics|explorer|community&inquiry=...&depth=...&entity=...&ark=...`):

1. **Case Stratification & Anti-Headline-Bias Observatory (`CaseStratificationObservatory.tsx`):** Mounted inside `ChronicleExplorer.tsx` and accessible as a matched `Quantitative` inquiry (`inq-corpus-stratification-audit`). Displays a calm summary table strip (zero BI KPI card grids), toggleable horizontal distribution SVGs across 6 scale strata, missingness/salience/harm regimes, interactive 2-/3-channel capture-list checkboxes calling `GET /api/v1/cases/stratification?mse_channels=...` live, and a collapsible filterable/paginated directory of all 90 stratified `CaseClassificationProfile` records with clickable Profile and Event ARK links into `EvidenceDrawer`.
2. **Full 11-Manifest Regional Dataset & Run Switcher (`DynamicsWorkbench.tsx` + `CountySpatialMoranPanel.tsx`):** Clean `<select>` switchers on the Manski Bounds, PELT Longitudinal, Spatial Moran/LISA, and Empirical Bayes panels seamlessly switch between National FBI/NCVS panels and regional datasets (NYC NYPD Five-Borough `2019`–`2026` Q3, NYS DCJS 62-County `2010`–`2024`, and Multi-Region Municipal Bias Panels `2016`–`2026`), automatically hydrating Parquet rows, matching dataset-bound runs/abstained forecasts, rendering the 62-county Moran scatterplot (`z_i` vs. `W z_i`) + BH-FDR LISA table, and enforcing within-regime municipal comparability and `2026` right-truncation exclusions without label collisions or blank charts.
3. **17-Case `R3` Firewall Browser (`R3FirewallBrowser.tsx`):** Mounted inside `CommunityWorkbench.tsx`, providing calm filtering by bias-motive legal status, jurisdiction, or keyword with pagination (`6` cases/page) across all 17 `R3ContemporaryCaseEnvelope` firewalls and rendering the active quadripartite `LegalScopeBanner` on selection.
4. **Role-Gated Steward Operations, Key Lifecycle & Multimodal ALTO-IIIF Quarantine (`StewardGovernancePanels.tsx` + `MultimodalQuarantinePanel.tsx`):** Uses progressive `<details>` disclosure gated cleanly by authenticated RBAC role (`PUBLIC_READER` read-only notices vs. `STEWARD` vs. `ADMIN` controls) for bundled manifest execution (with dry-run toggle), full-catalog refresh, 9-handler `DurableJob` enqueue, Ed25519 steward key registration/revocation, Community TK/BC stewardship policy authoring, and ALTO-XML/IIIF multimodal extraction showing `xywh` SVG bounding overlays, `ocr_legibility_score` calibration warnings, and CaMeL prompt-injection quarantine notices.

---

## 8. Offline 30-Year "Pet Rock" `v19` Static Viewer Parity

`src/sonderance/understanding/static_viewer.py` compiles the exact `v19` Daylight Porcelain (`#F3F1EC`) / Deep Obsidian (`#0A0E12`) palette and zero-CDN inline SVG visual grammars into every exported Archival Edition (`index.html` + `viewer/edition_data.js`), including:
- `r3-quadripartite-firewall` (`P06` redaction & statutory split)
- `provenance-lineage-dag` (wire-echo collapse)
- `manski-bounds` & `honest-did` (strict `data-forbid-central-line="true"`, zero central paths/polylines/lines/circles)
- `dual-modality-gap` & `census-taxonomy-breaks`
- `albers-spatial-map` (50 states + D.C. + 3 Indigenous treaty polygons)
- `mse-capture-recapture` & `corpus-stratification` (Shannon scale/salience evenness, HHI, non-lethal/lethal coverage balance, missingness regimes, and 3-channel HRDAG MSE dark-figure summary)

