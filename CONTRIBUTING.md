# Contributing to Sonderance

Thank you for contributing to **Sonderance**, an open-source public-interest infrastructure for historical intelligence, archival provenance, and computational social science.

---

## 1. Architectural & Ethical Invariants

Every code, schema, adapter, UI component, and methodological contribution must uphold the invariants documented in [`docs/FOUNDATION.md`](./docs/FOUNDATION.md) and [`docs/governance/INTEGRITY_AND_SAFETY.md`](./docs/governance/INTEGRITY_AND_SAFETY.md):

1. **Ring 0 Dependency Isolation:** `src/sonderance/kernel/` must never import from `ingestion`, `discovery`, `dynamics`, `community`, `understanding`, `api`, or `worker`.
2. **Zero-LLM Read-Path Permanence:** All published knowledge reads, searches, citations, archival exports, and deterministic `UnderstandingPlan` resolutions must execute with `SONDERANCE_LLM_PROVIDER=none`.
3. **Evidentiary Honesty & Anti-Fabrication:** Never fabricate archival records, citations, inline chart arrays, or victim profiles. Synthetic test fixtures must use the reserved `SYNTHETIC://` URI namespace and deterministic `00000000-5359-8...` UUIDv8 prefix so they are physically blocked in production.
4. **Source Licensing & Community Sovereignty:** Respect copyright (`RightsStatements.org` / Creative Commons), `Local Contexts` `TK`/`BC` cultural protocols, and the Tier-3 restricted-domain denylist (`src/sonderance/ingestion/security.py`). Never add scrapers targeting privacy-restricted or non-redistributable community archives or raw trial-level dockets exposing private living individuals.
5. **Scientific, Visual & Statistical Guardrails:** New estimators in `src/sonderance/dynamics/` must declare explicit identification assumptions, pass `validate_analytical_spec`, include sensitivity or partial-identification bounds where point identification fails (`forbid_central_point_line = True` for Manski / *HonestDiD* intervals), and pass deterministic unit and property-based tests.

---

## 2. Commit Message & History Standard

Sonderance maintains a linear, bisectable Git history (`extensions.objectformat=sha256`) conforming to **Conventional Commits 1.0.0** paired with structured scholarly/systems commit bodies:

```text
<type>(<scope>): <imperative summary in <= 72 characters>

<Paragraph 1 — Motivation & Problem Context: explain why this change is
needed, what historical, statistical, or architectural requirement it
addresses, wrapped at 72 characters.>

<Paragraph 2 — Design & Invariants: summarize key architectural choices,
contract boundaries, and safety/epistemic invariants preserved.>

Refs: ADR-002, ADR-008
```

- **Allowed `<type>` prefixes:** `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `build`, `ci`, `chore`.
- **Canonical `<scope>` tokens:** `kernel`, `worker`, `ingestion`, `multimodal`, `dynamics`, `discovery`, `community`, `understanding`, `archival`, `api`, `contracts`, `web`, `eval`, `e2e`, `ops`, `ci`, `docs`.
- **Granularity & Bisectability:** Group changes into **one logical capability per commit** (neither monolithic multi-subsystem dumps nor broken micro-commits). Every commit on `main` must compile cleanly without forward references to modules introduced in later commits.
- **Public Repository Hygiene:** Never include internal scratch notes, local machine paths, credentials, or ephemeral session metadata in commit messages or tracked files.

---

## 3. Development Workflow & Pre-PR Quality Gates

Ensure **Python 3.12+**, **[`uv`](https://docs.astral.sh/uv/)**, and **Node.js 22+** are installed, then run the full-stack verification gates locally before opening a Pull Request:

```bash
# Install Python and frontend dependencies
make install

# 1. Python static lint & strict type verification
uv run ruff check src tests migrations
uv run mypy src tests

# 2. OpenAPI 3.1, UnderstandingPlan v1 JSON Schema & TypeScript SDK parity
uv run sonderance-contracts --check

# 3. Database migration verification (SQLite WAL; set SONDERANCE_DATABASE_URL for PostgreSQL 16+)
uv run alembic upgrade head && rm -rf ./var

# 4. Unit, PostgreSQL parity, vertical-slice, and adversarial security test suites
uv run pytest -v

# 5. Scientific & mathematical evaluation benchmark suite
uv run sonderance-eval

# 6. Frontend lint, strict TypeScript build, Vitest invariants, and Playwright E2E + WCAG 2.1 AA
cd web && npm run lint && npm run typecheck && npx vitest run && npm run build && npx playwright test
```

---

## 4. Architecture Decision Records (ADRs)

Significant changes to persistence, epistemic modeling, statistical identification gates, stewardship policies, or public API contracts require a new or superseding ADR under [`docs/adr/`](./docs/adr/) documenting context, considered alternatives, empirical/theoretical evidence, tradeoffs, and explicit reversal conditions.
