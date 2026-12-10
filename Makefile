.PHONY: install lint typecheck test eval migrate run worker dev contracts contracts-check \
        web-install web-lint web-typecheck web-test web-build e2e export backup ops-smoke verify clean

install:
	uv sync --dev
	cd web && npm install

lint:
	uv run ruff check src tests migrations

typecheck:
	uv run mypy src tests

test:
	uv run pytest

eval:
	uv run sonderance-eval

migrate:
	uv run alembic upgrade head

run:
	uv run sonderance-api --seed-curated --seed-bundled-manifests --host 127.0.0.1 --port 8000

worker:
	uv run sonderance-worker

dev:
	bash ./scripts/dev.sh

contracts:
	uv run python -m sonderance.api.contract_export

contracts-check:
	uv run python -m sonderance.api.contract_export --check

web-install:
	cd web && npm install

web-lint:
	cd web && npm run lint

web-typecheck:
	cd web && npx tsc -b --noEmit

web-test:
	cd web && npx vitest run

web-build:
	cd web && npm run build

e2e:
	cd web && npx playwright test

export:
	uv run sonderance-export --output-dir ./artifacts_out/edition-2026-12 --edition-tag 2026.12

backup:
	uv run sonderance-backup create --output-dir ./artifacts_out/backup-$$(date -u +%Y%m%dT%H%M%SZ)

ops-smoke:
	bash ./scripts/ops_smoke.sh

verify: lint typecheck contracts-check test eval web-lint web-typecheck web-test web-build e2e

clean:
	rm -rf ./var ./artifacts_out .pytest_cache .mypy_cache .ruff_cache web/dist web/playwright-report web/test-results
