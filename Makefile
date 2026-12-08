.PHONY: install lint typecheck test eval migrate run clean

install:
	uv sync --dev

lint:
	uv run ruff check src tests

typecheck:
	uv run mypy src tests

test:
	uv run pytest

eval:
	uv run sonderance-eval

migrate:
	uv run alembic upgrade head

run:
	uv run sonderance-api --seed-curated --host 127.0.0.1 --port 8000

clean:
	rm -rf ./var ./artifacts_out .pytest_cache .mypy_cache .ruff_cache
