# Sonderance Archival Monograph Reader & Workbench (`web/`)

Open-source React 19 + TypeScript + Vite editorial web client for **Sonderance**, consuming OpenAPI 3.1 and `UnderstandingPlan` v1 types generated deterministically from the Ring 0/1 Python backend ([`src/generated/contracts.ts`](./src/generated/contracts.ts)).

## Architectural & Visual Invariants

- **Contract-Synchronized Types:** Never hand-edit [`src/generated/contracts.ts`](./src/generated/contracts.ts); regenerate from the backend schemas via `uv run sonderance-contracts` (enforced in CI via `uv run sonderance-contracts --check`).
- **Four Monograph Sections:**
  1. **`UnderstandingPlan` v1 Reader:** Monotonic 4-tier progressive disclosure (`summary` through `raw_evidence`), server-interpolated metric tokens, `EpistemicAbstentionCard`, and Universal Lineage DAG `StalenessBanner`.
  2. **Honest Quantitative & Uncertainty Grammar:** `ManskiBoundsChart` (`forbid_central_point_line = true`, zero central point or trend line), Kay (2016) discrete `QuantileDotplotChart`, Clayton-Kaldor `EmpiricalBayesShrinkageChart`, Callaway-Sant'Anna `CausalEventStudyChart`, and 4-Gate `PeltBreakOverlayChart`.
  3. **Chronicle, Gazetteer & Provenance Subgraph:** Proleptic Gregorian 4-bound EDTF timeline, 9-tier `SpatialPrecision` gazetteer, cycle-safe 1–4 hop provenance subgraph, competing interpretations triptych, and falsifiable `ConnectionHypothesis` dossiers ($\ge 3$ structural divergences).
  4. **Stewardship & Collective Intelligence Workbench:** Opt-in `R2`/`R3` trauma content gates, quadripartite `LegalScopeBanner` firewalls, `EPIG`-prioritized open research tasks, 19-type structured contribution & independent quorum review UI, and Salted RFC 6962 Merkle snapshot verification.
- **Primary-Source Split-Screen Evidence Drawer:** One-click inspection of `SourceArtifact` custody digests, verbatim `EvidenceSpan` character selectors, IIIF 3.0 `xywh` scan regions, 5D epistemic state vectors, and copyable BibTeX / CSL-JSON / APA / JSON-LD / ARK citation receipts.

## Commands

```bash
npm install
npm run dev          # Start local Vite dev server on http://127.0.0.1:5173 (proxies /api to :8000)
npm run lint         # ESLint verification
npm run typecheck    # TypeScript strict project-reference verification (tsc -b --noEmit)
npm test             # Vitest visual-invariant unit suite
npm run build        # Production bundle -> dist/
npm run test:e2e     # Full-stack + WCAG 2.1 AA axe-core + offline file:// Playwright E2E suite
```

See [`../docs/architecture/FRONTEND_INTEGRATION.md`](../docs/architecture/FRONTEND_INTEGRATION.md) and [`../docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md) for full integration details.
