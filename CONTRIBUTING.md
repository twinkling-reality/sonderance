# Contributing to Sonderance

Thank you for contributing to **Sonderance**, an open-source public-interest infrastructure for historical intelligence, archival provenance, and computational social science.

---

## 1. Architectural & Ethical Invariants

Every code, schema, adapter, and methodological contribution must uphold the invariants documented in [`docs/FOUNDATION.md`](./docs/FOUNDATION.md) and [`docs/governance/INTEGRITY_AND_SAFETY.md`](./docs/governance/INTEGRITY_AND_SAFETY.md):

1. **Ring 0 Dependency Isolation:** `src/sonderance/kernel/` must never import from `ingestion`, `discovery`, `dynamics`, `community`, `understanding`, or `api`.
2. **Zero-LLM Read-Path Permanence:** All published knowledge reads, searches, citations, archival exports, and deterministic `UnderstandingPlan` resolutions must execute with `SONDERANCE_LLM_PROVIDER=none`.
3. **Evidentiary Honesty & Anti-Fabrication:** Never fabricate archival records, citations, or victim profiles. Synthetic test fixtures must use the reserved `SYNTHETIC://` URI namespace and deterministic `00000000-5359-8...` UUIDv8 prefix so they are physically blocked in production.
4. **Source Licensing & Community Sovereignty:** Respect copyright (`RightsStatements.org` / Creative Commons), `Local Contexts` `TK`/`BC` cultural protocols, and the Tier-3 restricted-domain denylist (`src/sonderance/ingestion/security.py`). Never add scrapers targeting privacy-restricted or non-redistributable community archives.
5. **Scientific & Statistical Guardrails:** New estimators in `src/sonderance/dynamics/` must declare explicit identification assumptions, pass `validate_analytical_spec`, include sensitivity or partial-identification bounds where point identification fails, and pass deterministic unit and property-based tests.

---

## 2. Development Workflow & Pre-PR Quality Gates

Ensure **Python 3.12+** and **[`uv`](https://docs.astral.sh/uv/)** are installed, then run all verification gates locally before opening a Pull Request:

```bash
# Install environment
uv sync --dev

# 1. Static lint
uv run ruff check src tests

# 2. Static type verification
uv run mypy src tests

# 3. Database migration verification
uv run alembic upgrade head && rm -rf ./var

# 4. Unit, vertical-slice, and adversarial security test suites
uv run pytest -v

# 5. Scientific & mathematical evaluation benchmark suite
uv run sonderance-eval
```

---

## 3. Architecture Decision Records (ADRs)

Significant changes to persistence, epistemic modeling, statistical identification gates, stewardship policies, or public API contracts require a new or superseding ADR under [`docs/adr/`](./docs/adr/) documenting context, considered alternatives, empirical/theoretical evidence, tradeoffs, and explicit reversal conditions.
