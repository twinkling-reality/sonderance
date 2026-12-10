# Sonderance Unified Public & Research UI/UX Design System

## 1. Philosophy: Calm Epistemic Precision for Everyday Readers & Researchers

Project Sonderance is a public historical intelligence, partial-identification econometric, and polycentric archival stewardship platform. Its unified design architecture synthesizes **serene editorial typography**, **game-like progressive spatial progression**, a **living Archival Guide companion**, an **interactive 3D Globe ↔ Flat Equal-Area Spatial Explorer**, and **non-basic statistical & archival visual grammars** — rejecting BI dashboard clutter, multi-column KPI card grids, bold marketing headlines, developer-console SHA/UUID noise above the fold, and false visual certainty.

Every visual and architectural decision serves four non-negotiable principles:
1. **Epistemic Honesty First (Ring-0 Invariants):** Partial-identification bounds (`ManskiBoundsChart`, `HonestDidBreakdownChart`) enforce `data-forbid-central-line="true"` and render **zero** central point lines, polylines, midpoint circles, or trend paths. Historical locations render 9-tier uncertainty halos and diachronic treaty polygons rather than misleading street-level pushpins. Contemporary `R3` cases enforce a quadripartite legal-vs-lived-harm firewall separating documented events, charging tracks under presumption of innocence, attributed motives, and statutory findings, with `P06` minor/living-person redaction.
2. **Progressive Spatial & Depth Disclosure:** Readers move fluidly across three calm spatial stages — **Stage 1 Orientation** → **Stage 2 Interactive Globe ↔ Flat Atlas** → **Stage 3 Reading & Analysis Stage** — while URL deep-links (`?view=&inquiry=&depth=&entity=&ark=&theme=`) jump directly into any workspace or dossier with full browser Back/Forward `popstate` sync. On the Reading Stage, every inquiry summons at most `1–2` matched visual instruments and steps monotonically through `L0 Summary → L1 Historical Context → L2 Scholarly Audit → L3 Raw Witnesses`.
3. **Plain-Language Accessibility Without Dumbing Down:** Every non-basic visual instrument carries an editorial two-tone `ChartReadingCue` explaining what the eye should look for in plain human terms, paired with the living `ArchivalGuideCanvas` companion reacting continuously to reading context, computational mode, and emotional gravity.
4. **100% Zero-CDN Offline Longevity:** Zero external fonts, scripts, CSS, map tiles, or remote textures (`0` external HTTP/HTTPS requests). All WebGL1 shaders, WGS-84 world coastlines, 50-state + D.C. USGS Albers Equal-Area polygons, Indigenous treaty polygons, and SVG visual grammars bundle offline and mirror into the 30-year static Pet-Rock archival exporter (`static_viewer.py`).

---

## 2. Dual-Theme Surface & Signal Palette (`web/src/styles/tokens.css`)

Readers switch seamlessly between **Daylight Paper** (default) and **Obsidian** via the `[T]` toggle (or pressing `T` outside form controls). Every text, badge, keycap, glass overlay, hairline rule, and SVG data mark meets or exceeds **WCAG 2.1 AA** contrast (`>= 4.5:1` text, `>= 3.0:1` UI/graphical marks) in both themes.

| Token | Daylight Paper (`[data-theme="light"]`) | Obsidian (`[data-theme="dark"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--bg` | `#F2EFEA` | `#0B1012` | Primary stage canvas |
| `--bg-elevated` | `#FAF8F4` | `#12181C` | Elevated figures, focal cards & drawer surfaces |
| `--bg-subtle` | `#E8E4DC` | `#182026` | Quiet control surfaces & keycaps |
| `--ink` | `#171B1E` | `#EDEAE3` | Primary speaking lead ink (`.tone-ink`) |
| `--grey` | `#525A61` | `#9CA6AE` | Secondary speaking continuation ink (`.tone-grey`) |
| `--rule` | `rgba(23, 27, 30, 0.14)` | `rgba(237, 234, 227, 0.16)` | Hairline architectural ledgers |
| `--rule-strong` | `rgba(23, 27, 30, 0.34)` | `rgba(237, 234, 227, 0.34)` | Axis baselines & drawer edges |
| `--signal-oxblood` | `#8B261D` | `#F08074` | Abstention, R2/R3 gravity, NIBRS coverage breaks, LISA High-High |
| `--signal-prussian` | `#194A6B` | `#77B7E5` | Verified intervals, ARK citations, LISA Low-Low, primary empirical tracks |
| `--signal-amber` | `#7A4B08` | `#E5B25D` | Contested accounts, staleness warnings, CT-2022 FIPS guards |
| `--signal-sage` | `#1E5A3E` | `#6CC69A` | Fresh lineage, corroborated claims, audited BJS NCVS survey tracks |
| `--signal-violet` | `#5B3B8C` | `#B89CE8` | Diachronic Indigenous treaty polygons, cross-community coalition lineages |
| `--signal-terracotta` | `#9E3E22` | `#E59676` | Archival inquiry halos & luminous globe lineage arcs |
| `--glass-bg` | `rgba(248, 245, 240, 0.86)` | `rgba(14, 20, 24, 0.84)` | Frosted floating focal cards, ask veil & custody overlays |

---

## 3. Clean Editorial Typography & Progressive Spatial Chrome

### Two-Tone Thin Speaking Voice
- **Speaking Lead (`.speaking-voice`):** `font-weight: 300`, generous line-height (`1.45–1.68`), max prose measure `68ch`.
  - `.tone-ink`: Lead claim or opening editorial statement in `--ink`.
  - `.tone-grey`: Analytical scope, caveat, or plain-language continuation in `--grey`.
- **Anti-Patterns Strictly Avoided:** No bold `600`/`700` marketing headers, no BI KPI card grids, no stacked uppercase kicker clutter, and no raw SHA/UUID console strips above the fold when lineage is `FRESH` (`StalenessBanner` renders a serene single-line verification strip when `FRESH`, expanding into a prominent warning banner only on `STALE_DEPENDENCY`).
- **Zero-CDN Offline Font Stack:**
  - Editorial Serif: `'Iowan Old Style', 'Palatino Linotype', 'Book Antiqua', Georgia, serif`
  - UI Sans: `'Inter', -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', system-ui, sans-serif`
  - Tabular Mono: `'SFMono-Regular', 'JetBrains Mono', ui-monospace, Menlo, Consolas, monospace` (`tabular-nums lining-nums`)

### Game-Like Spatial Progression & Keyboard-First Ergonomics (`web/src/components/chrome/`)
1. **Stage 1 — Orientation (`OrientationStage.tsx`):** Full-viewport calm opening featuring a rising luminous SVG globe horizon, the living `ArchivalGuideCanvas`, three auto-paced/keyboard-stepped (`←`/`→`) two-tone editorial beats, frosted `Principles / Methodology / Architecture / Custody` reference sheets, and standalone squircle `↵ Explore Spatial Atlas & Archive` CTA alongside direct workbench shortcuts.
2. **Stage 2 — Interactive Globe 3D ↔ Flat Equal-Area Atlas (`SpatialAtlasExplorer.tsx`):** Seamless visual discovery workspace where everyday readers explore where histories, treaties, reporting shocks, and `R3` cases occur and connect before opening deep dossiers.
3. **Stage 3 — Serene Reading & Workbenches (`UnderstandingReader.tsx`, `DynamicsWorkbench.tsx`, `ChronicleExplorer.tsx`, `CommunityWorkbench.tsx`):** Quiet frosted masthead with slash breadcrumb (`Sonderance / Spatial Atlas / Inquiry`), standalone squircle keycap prompts, and quiet bottom-right `ContextualKeyLegend`:
   - **`/` (`AskVeilOverlay.tsx`):** Bottom-rising frosted ask & live `/api/v1/search` veil with curated suggestions and custom query compilation.
   - **`G`:** Instant toggle between Reading Stage and Stage 2 Interactive Globe ↔ Flat Atlas.
   - **`M` (in Atlas):** Smooth animated morph between Orthographic 3D Globe and Flat USGS Albers Equal-Area Conic projection.
   - **`S` & `W` (`CustodyLimitsOverlay.tsx`):** Dual-tab frosted overlay for Direct ARK lookup + stewardship context headers (`S`) and Ring-0 Epistemic Limits + `R2`/`R3` Trauma Gate controls (`W`).
   - **`T`:** Instant Daylight Paper ↔ Obsidian theme toggle.
   - **`Esc`:** Closes any active veil, frosted sheet, or split-screen `EvidenceDrawer`.

---

## 4. Living Archival Guide Companion (`web/src/components/guide/`)

Designed specifically for general non-specialist readers navigating complex archival records, legal firewalls, and statistical uncertainty:
- **Archival Mineral Luminescence (`ArchivalGuideCanvas.tsx` + `guideStates.ts`):** Pure offline WebGL1 (`GLSL ES 1.00`) painterly mesh-gradient + fine archival stipple humanoid bust with two self-illuminated white eyes that gently track pointer position, blink naturally, and dissolve smoothly (`u_orbMix`) into a luminous harmonic thinking orb when computing or displaying quantitative bounds. Automatic high-craft 2D Canvas fallback handles non-WebGL environments, and `prefers-reduced-motion` pauses continuous animation gracefully.
- **Zero DOM Remounts:** Mounted persistently inside `GuideCompanionDock.tsx` (and `OrientationStage.tsx`); hovering inquiries, switching disclosure depth (`L0–L3`), or compiling queries interpolates shader uniforms smoothly in place without unmounting or shifting layout.
- **Epistemic & Emotional Gravity:** Adapts across six calm states (`calm`, `listening`, `thinking`, `solemn`, `cautious`, `verified`), shifting automatically to a quiet muted slate-bronze palette on `R2`/`R3` trauma-gated archives and active contemporary homicide dossiers (such as *Jie Cai "Jacky" Liang 2026* or *1885 Rock Springs*) — dignified and human, never cartoonish or flippant.
- **Backward-Compatible Bridge:** `web/src/components/canvas/SentinelCanvas.tsx` re-exports `ArchivalGuideCanvas` cleanly as `SentinelCanvas`, preserving `data-testid="sentinel-canvas"` and `data-sentinel-mode="human" | "sphere"`.

---

## 5. Connected 3D Globe ↔ Flat Equal-Area Spatial Explorer (`web/src/components/atlas/`)

Bridges global spatial intuition with strict cartographic & epistemic rigor, bundled 100% offline:
- **Zero-CDN Geometry (`worldAtlasGeometry.ts`, `usAlbersStates.ts`, `inquiryGeoIndex.ts`):** Bundles simplified WGS-84 world continents, all 50 US states + D.C. Albers Equal-Area polygons, 3 diachronic Indigenous treaty polygons (`1848`, `1866`, `1868`), geographic uncertainty anchors for all 34 curated inquiries, and 12 verified cross-community & constitutional lineage arcs.
- **Orthographic 3D Globe ↔ USGS Albers Equal-Area Morph (`atlasProjections.ts`):** Smoothly interpolates every landmass, state boundary, treaty polygon, lineage arc, and 9-tier uncertainty halo between an interactive draggable/zoomable 3D sphere (with warm/cool Fresnel atmospheric rim glow) and a distortion-free Flat Equal-Area Conic analytical projection (`[M]` or segmented toggle). Also embedded inline inside `AlbersSpatialMapChart.tsx`.
- **Four Analytical Lenses:**
  1. `Archive & Treaties` (9-tier uncertainty halos, 3 Indigenous treaties, cross-community lineage arcs)
  2. `2021 NIBRS Shock` (state-level 2021 FBI NIBRS reporting coverage + CT-2022 FIPS crosswalk guard)
  3. `Moran's I / LISA` (Cliff–Ord BH-FDR spatial autocorrelation clusters)
  4. `90-Case Spread` (anti-headline-bias corpus stratification density across states)
- **Frosted Focal Inspector (`AtlasFocalCard.tsx`) & Borderless Telemetry HUD:** Clicking any inquiry halo, state polygon, treaty territory, or gazetteer halo populates a translucent glass inspector card with connected lineages, metrics, clickable ARK provenance into `EvidenceDrawer`, and a direct `↵ Open Verified Dossier` jump into Stage 3.

---

## 6. Elevated Non-Basic Statistical & Archival Visual Grammars (`web/src/components/charts/`)

All 12 specialized visual instruments pair high-craft editorial SVG typography, crisp hairline axes, interactive hover states, and clickable ARK provenance with a unified plain-language `ChartReadingCue.tsx`:

| Visual Instrument | Epistemic Role & Ring-0 Guardrails |
| :--- | :--- |
| `ManskiBoundsChart.tsx` | Partial-identification sensitivity intervals with interactive `γ` slider; **strict `data-forbid-central-line="true"`**, zero central `<path>/<polyline>/<line>/<circle>/<linearGradient>` elements. |
| `HonestDidBreakdownChart.tsx` | Rambachan–Roth `M̄*` sensitivity breakdown fan; **strict `data-forbid-central-line="true"`**, zero central line/point marks. |
| `AlbersSpatialMapChart.tsx` & `CountySpatialMoranPanel.tsx` | 50-state + D.C. Equal-Area map with inline `Flat Albers ↔ Globe 3D` switcher, 3 Indigenous treaties, 9-tier halos, plus 62-county NYS Moran scatterplot (`z_i` vs `W z_i`) & BH-FDR LISA ledger. |
| `DualModalityReportingChart.tsx` | BJS NCVS household survey vs. FBI police log (~30–35× reporting gap) paired with 1870–2024 Census racial-taxonomy break strip. |
| `CausalEventStudyChart.tsx` | Callaway–Sant’Anna staggered DiD dynamic event study with pre-trend balance band. |
| `PeltBreakOverlayChart.tsx` | 4-Gate PELT structural break attribution separating 2021 SRS-to-NIBRS `MEASUREMENT_COVERAGE_BREAK` from societal shifts. |
| `EmpiricalBayesShrinkageChart.tsx` | Clayton–Kaldor Empirical Bayes small-area shrinkage barbell plot contrasting raw vs. pooled rates. |
| `QuantileDotplotChart.tsx` | Kay (2016) discrete frequency quantile dotplot (`20` / `50` dots) for calibrated everyday probability comprehension. |
| `ProvenanceLineageDagChart.tsx` | Directed wire-reprint echo collapse tracing syndicated reprints back to independent root archival witnesses. |
| `MseCaptureRecaptureChart.tsx` | HRDAG `K=3` multi-list log-linear dark-figure capture-recapture interval chart. |
| `FuzzyTimelineChart.tsx` | ISO 8601-2:2019 4-bound proleptic Gregorian EDTF intervals separating guaranteed core durations from archival uncertainty ramps. |

---

## 7. Progressive Workbenches, Code Splitting & Offline Parity

Heavy spatial modules and secondary research workbenches remain cleanly modularized and lazily code-split via `React.lazy()` + Vite Rollup `manualChunks` (`react-vendor`, `spatial-atlas`, `albers-cartography`, `charts-quantitative`):
1. **Case Stratification & Anti-Headline-Bias Observatory (`CaseStratificationObservatory.tsx`):** Shannon evenness `J`, HHI, interactive 2-/3-channel HRDAG MSE capture-recapture, and 90-case filterable profile directory.
2. **11-Manifest Regional Quantitative Workbench (`DynamicsWorkbench.tsx` + `CrosswalksAndScoringPanels.tsx`):** National FBI/NCVS, NYC NYPD 5-Borough, NYS DCJS 62-County, and Multi-Region Municipal panels + CT-2022 mass-conserving crosswalk + proper forecast scoring ledger.
3. **17-Case `R3` Firewall Browser & Polycentric Stewardship (`CommunityWorkbench.tsx`, `R3FirewallBrowser.tsx`, `StewardGovernancePanels.tsx`, `MultimodalQuarantinePanel.tsx`):** RBAC-gated ORCID/dev sessions, Ed25519 cryptographic audit-chain verification, 11 manifests & 9-handler durable jobs, TK/BC community stewardship notices, and ALTO-IIIF CaMeL prompt-injection quarantine.
4. **30-Year Offline "Pet Rock" Static Viewer (`src/sonderance/understanding/static_viewer.py`):** Compiles the full Daylight Paper / Obsidian palette, zero-CDN SVG visual grammars, quadripartite `R3` firewall, and browser SubtleCrypto SHA-256 + RFC 6962 Merkle verifier into standalone `file://` archival editions.
