# One command runs exactly what CI runs: `make check`.
# CI calls the same targets one per job, so a green `make check` means a green PR.

UV  ?= uv
RUN := $(UV) run --locked

.PHONY: check sync lint format types noai secrets hygiene audit workflows test coverage pages fixtures mutation health

check: sync lint types noai secrets hygiene workflows audit test coverage

sync:
	$(UV) sync --locked

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format:
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

types:
	$(RUN) mypy --strict src/equity ci

noai:
	$(RUN) python ci/check_no_ai.py

secrets:
	$(RUN) python ci/secrets_scan.py

hygiene:
	$(RUN) python ci/check_repo_hygiene.py

workflows:
	$(RUN) actionlint

audit:
	$(RUN) python ci/audit_deps.py

# On every core (pytest-xdist); PYTEST_WORKERS=0 runs the tests one after another.
PYTEST_WORKERS ?= auto
test:
	$(RUN) pytest -n $(PYTEST_WORKERS) --dist worksteal --cov=equity --cov-branch --cov-report=term-missing:skip-covered --cov-report=json:coverage.json

coverage:
	$(RUN) python ci/check_coverage.py coverage.json ci/coverage_floors.toml

# docs/coverage*.md, docs/gaps.md, docs/categories.md: built, never committed.
pages:
	$(RUN) python -m equity.coverage_pages

fixtures:
	$(RUN) python tests/fixtures/build_synthetic.py

# Nightly only (not PR gates).
mutation:
	$(RUN) mutmut run

health:
	$(RUN) python -m equity.adapters.health
