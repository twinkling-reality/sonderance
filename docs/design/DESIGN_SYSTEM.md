# Sonderance Unified Public & Research UI/UX Design System

## 1. Philosophy: Open-Air Editorial Craft & Companion-Led Discovery

Project Sonderance is a public historical intelligence, partial-identification econometric, and polycentric archival stewardship platform designed for **everyday readers** as well as researchers. Its ground-up v2 design language unites **open-air editorial typography**, **game-inspired progressive spatial choreography**, a **sculpted living companion guide**, a **full-bleed Natural Earth 110m 3D Globe ↔ Flat Equal-Area Atlas**, and **gallery-grade non-basic statistical & archival visual instruments**.

### Hard Anti-Slop Subtraction Rules (Enforced Across Every Screen)
1. **Zero Colored Vertical Left Accent Bars (`border-left: 2px..6px`):** Never placed on selected rows, callouts, legal lanes, or chart captions. Active states communicate via ink contrast, subtle inline markers, and 1px underline hairlines.
2. **Zero Nested Card-in-Card Walls:** Open canvas air, generous vertical rhythm, and single `1px` hairlines separate content by default. Floating planes are reserved strictly for transient overlays (`/` Ask veil, `S`/`W` sheet) and the single flat Atlas inspector island.
3. **Zero Pill-Badge Walls or Developer Jargon Above the Fold:** Everyday screens open in warm plain human English led by the companion avatar; verbose ARK/SHA/IIIF custody metadata and excessive source lists collapse cleanly behind concise source links (`+N more`) and `EvidenceDrawer`.
4. **Zero Decorative `01 / 02 / 03` Eyebrow Markers, Pulsing Status Dots, or Monospace UI Controls:** Monospace (`--font-mono`) is strictly reserved for coordinates, tabular numbers, dates, and cryptographic identifiers.

### Non-Negotiable Ring-0 Epistemic & Ethical Invariants
1. **Partial-Identification Honesty:** `ManskiBoundsChart`, `HonestDidBreakdownChart`, and Duncan–Davis ecological bounds enforce `data-forbid-central-line="true"` and render **zero** central `<path>`, `<polyline>`, `<line>`, `<circle>`, or `<linearGradient>` midpoint/trend elements.
2. **Dignity & Trauma Agency:** `R2`/`R3` trauma quotes default to `false` (`Hidden`) until explicit reader opt-in; all `21` contemporary `R3` cases enforce 4-lane legal-vs-lived separation and `P06` zero minor/living-person PII redaction.
3. **100% Zero-CDN Offline Longevity:** Zero external fonts, scripts, CSS, map tiles, or textures (`0` external HTTP/HTTPS requests). All WebGL1 shaders, Natural Earth 1:110m world coastlines, 50-state + D.C. Albers geometry, and Indigenous treaty polygons bundle cleanly offline.

---

## 2. Dual-Theme Surface & Signal Palette (`web/src/styles/tokens.css`)

Readers switch instantly between **Archival Paper** (default light) and **Deep Obsidian** (dark) via `[T]`. Every text, hairline, interactive control, overlay, and SVG mark meets or exceeds **WCAG 2.1 AA** contrast (`>= 4.5:1` text, `>= 3.0:1` graphical marks) in both themes.

| Token | Archival Paper (`[data-theme="light"]`) | Deep Obsidian (`[data-theme="dark"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#F5F4F0` | `#0B0E11` | Primary open-air canvas ground |
| `--bg-surface` | `#FCFCFA` | `#12171D` | Slide-over EvidenceDrawer & form controls |
| `--bg-subtle` | `#ECEAE3` | `#171D25` | Diplomatic quote inset & subtle washes |
| `--ink` | `#181A1C` (`>15.5:1`) | `#F0F2F5` (`>16.5:1`) | Primary lead voice & headings |
| `--grey` | `#545960` (`6.4:1`) | `#96A0AD` (`6.8:1`) | Secondary voice, captions & continuation |
| `--rule` | `rgba(24, 26, 28, 0.11)` | `rgba(240, 242, 245, 0.10)` | Single-pixel architectural hairlines |
| `--accent` | `#1E4B8E` (`7.9:1`) | `#6BC4E4` (`9.6:1`) | Single restrained editorial & cartographic accent |
| `--signal-carmine` | `#9B2628` | `#F08486` | Abstention, R2/R3 gravity, 2021 drops, LISA High-High |
| `--signal-ochre` | `#8A560F` | `#EBB663` | Contested accounts, treaty territories, partial bounds |
| `--signal-pine` | `#1A644B` | `#62CFA4` | Fresh lineage, corroborated claims, high coverage |

---

## 3. Typography & Three-Stage Companion-Led Spatial Architecture

### Typography (100% Offline, Zero Generic Inter Default)
- **Editorial Display & Narrative Serif (`--font-serif`):** `'Charter', 'Bitstream Charter', 'Iowan Old Style', 'Palatino Linotype', Georgia, serif` (weight `400`, balanced line measure `62–68ch`, `1.72` prose line-height).
- **Clean Humanist UI Sans (`--font-sans`):** `'Avenir Next', 'Helvetica Neue', 'Liberation Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`.
- **Tabular Monospace (`--font-mono`):** `'SF Mono', 'Liberation Mono', ui-monospace, Menlo, monospace` — used strictly for coordinates, dates, tabular metrics, and ARK/SHA identifiers.

### Three Connected Stages & Keyboard Ergonomics
1. **Stage 1 — Open-Air Companion Arrival (`OrientationStage.tsx`):**
   - Pure open-air canvas over a vast rising **Natural Earth 1:110m** Earth curvature with Fresnel atmospheric glow — **zero white card box, zero shadow, zero pill under the avatar**.
   - Centerpiece: sculpted living `ArchivalGuideCanvas` speaking three short everyday conversational beats (`←`/`→`), paired with a single crisp `[↵] Enter the Atlas` prompt and frosted `Principles / Methods / Sources` sheet (`Esc` to close).
2. **Stage 2 — Full-Bleed 3D Globe ↔ Flat Albers Equal-Area Atlas (`SpatialAtlasExplorer.tsx`, `AtlasFocalCard.tsx`, `worldAtlasGeometry.ts`):**
   - **100% edge-to-edge full-bleed canvas** (`>= 78%` unobstructed map/globe) built on 126 real Public-Domain Natural Earth 1:110m landmass rings (3,039 vertices) with spherical horizon limb-arc clipping (`atlasProjections.ts`), all 50 US states + D.C., 3 hatched diachronic Indigenous treaty polygons, curved geodesic lineage threads, and honest dashed uncertainty halos.
   - Smooth animated `[M]` morph between interactive draggable 3D Orthographic Globe and distortion-free Flat USGS Albers Equal-Area Conic projection framed cleanly inside the unobstructed safe zone.
   - Minimal floating companion-led HUD: top-left open-air sculpted avatar + projection/lens switches (`Stories`, `2021 Drop`, `Clusters`, `90 Cases`) with quiet inline color key, bottom-left bare thin-numeral telemetry, bottom-center camera pill, and ONE flat right-side inspector island (`Selected` | `Stories`).
3. **Stage 3 — Asymmetric Visual-First Reading Room & Workbenches (`UnderstandingReader.tsx`, `InquirySelectorPanel.tsx`, `DynamicsWorkbench.tsx`, `ChronicleExplorer.tsx`, `CommunityWorkbench.tsx`):**
   - **Left Quiet Codex Rail (`288px` sticky):** Borderless 8-facet links and hairline-separated story index (zero boxes, zero colored left stripes). Hovering any story smoothly morphs the Guide Avatar on the right with zero DOM remounts.
   - **Right Open-Air Editorial Stage (`y = 0` immediately above the fold):** Sculpted Guide Avatar beside the story title and conversational voice → slim hairline `L0–L3` depth underline bar + quiet `StalenessBanner` → Lead Takeaway → **Primary 1–2 Visual Instruments (`InquiryVisualStage`) surfaced immediately near the fold** → Supporting Context & collapsible editorial source links (`+N more`) → `L3` Verbatim Witnesses ledger.
   - Global keyboard shortcuts: `/` (`AskVeilOverlay`), `G` (Atlas toggle), `M` (Globe ↔ Flat morph), `S` (Sources & ARK lookup), `W` (Epistemic Limits & R2/R3 Gate), `T` (Paper ↔ Obsidian), `Esc` (close overlay/drawer).

---

## 4. Sculpted Living Guide Companion (`web/src/components/guide/`)

- **True Volumetric Shader (`ArchivalGuideCanvas.tsx` + `guideStates.ts`):** Offline WebGL1 (`GLSL ES 1.00`) sculpted rounded-capsule head seamlessly joined to a proportional slender neck rendered with true premultiplied transparent alpha (`gl.clearColor(0, 0, 0, 0)`), silk 3D studio lighting, delicate fine micro-rim fuzz strictly along the outer boundary, expressive glowing pure-white 3D-foreshortened eyes tracking the cursor with natural blinking, and continuous smooth morph (`u_orbMix`) into a clean luminous pearl sphere when inspecting quantitative bounds.
- **Zero DOM Remounts & Dignified Emotional Range:** Persists across hover, beat transitions, and depth changes across six calibrated moods (`calm`, `listening`, `thinking`, `solemn`, `cautious`, `verified`), with an automatic sculpted 2D Canvas fallback and `prefers-reduced-motion` support.

---

## 5. Gallery-Grade Non-Basic Visual Grammars (`web/src/components/charts/`)

All 12 specialized instruments render directly on the canvas framed solely by crisp `1px` top/bottom hairlines and plain-English two-tone `ChartReadingCue` captions (zero outer cards, zero colored left accent stripes):
- `ManskiBoundsChart.tsx` & `HonestDidBreakdownChart.tsx` (strict `forbid_central_point_line: true`)
- `AlbersSpatialMapChart.tsx` & `CountySpatialMoranPanel.tsx` (50-state + D.C. Albers ↔ Globe 3D, 3 Indigenous treaties, 62-county NYS Moran scatterplot & BH-FDR LISA)
- `DualModalityReportingChart.tsx` (live-harvested BJS NCVS vs. FBI reporting gap with **shaded 95% Taylor-linearized complex-survey confidence ribbon** & `± SE` readout + 1870–2024 Census racial-taxonomy breaks)
- `CausalEventStudyChart.tsx`, `PeltBreakOverlayChart.tsx`, `EmpiricalBayesShrinkageChart.tsx` (wired to both Clayton–Kaldor unstructured EB and Riebler 2016 BYM2 spatial-neighbor EB), `QuantileDotplotChart.tsx`
- `ProvenanceLineageDagChart.tsx` (k-shingle wire-reprint deduplication to independent root witnesses + Harvard CAP judicial citation graph), `MseCaptureRecaptureChart.tsx` (HRDAG `K=3..5` **Bayesian Model Averaging** dark-figure intervals with posterior model weights & pairwise interaction PIPs), `FuzzyTimelineChart.tsx` (4-bound EDTF intervals).
- `DynamicsWorkbench.tsx` Extended Empirical & Sensitivity Suite hairline ledger surfacing **51-state Synthetic DiD + Cinelli–Hazlett / VanderWeele–Ding E-Value / Rosenbaum Γ**, **CA DOJ 300-month Hawkes reporting-shock falsification**, and **CA+NY 120-county Duncan–Davis ecological bounds**.
- `QuadripartiteR3FirewallCard.tsx` (clean 2×2 hairline 4-lane legal ledger with `P06` minor redaction) & `EpistemicAbstentionCard.tsx` (open-air hairline refusal notice).

---

## 6. Performance, Code Splitting & Verification Gates

- Heavy spatial (`SpatialAtlasExplorer`), quantitative (`DynamicsWorkbench`), chronicle (`ChronicleExplorer`), and stewardship (`CommunityWorkbench`) views remain lazily code-split via `React.lazy()` and Rollup `manualChunks` (`albers-cartography`, `spatial-atlas`, `charts-quantitative`, `react-vendor`).
- All backend (`make contracts-check`, `make lint`, `make typecheck`, `make eval`), frontend (`npm run typecheck`, `npm run lint`, `npm run test`, `npm run build`), full-stack Playwright E2E + WCAG 2.1 AA (`make e2e` — 0 violations across Light & Obsidian + offline `file://` Pet-Rock Test 5 + 0 external requests + 0 console errors), and compiled IIFE visual QA checks pass cleanly.
