# PYTHON-AgUiAdapter — single quality gate (CLAUDE.md: "a task is done only
# when the quality gate is green").
#
#   make check      full gate: format-check -> lint -> type-check -> test -> coverage -> smoke
#   make test       run the test suite (unit + contracts + integration; live tests skipped)
#   make coverage   enforce the 90% threshold on domain/schemas/observability/config
#   make format     apply ruff format and fix lint
#   make smoke      import the app factory (build smoke)
#
# The coverage target is the "set in one place" 90% rule. It reads the
# .coverage file produced by `make test` (pytest addopts already run --cov).

UV  ?= uv
COVERAGE_INCLUDE := src/ag_ui_adapter/domain/*,src/ag_ui_adapter/schemas/*,src/ag_ui_adapter/observability/*,src/ag_ui_adapter/config.py

.DEFAULT_GOAL := check

.PHONY: check format-check lint typecheck test coverage format smoke

check: format-check lint typecheck test coverage smoke
	@echo "quality gate: green"

format-check:
	$(UV) run ruff format --check .

lint:
	$(UV) run ruff check .

typecheck:
	$(UV) run mypy .

test:
	$(UV) run pytest -q

# `test` is a prerequisite so .coverage exists even under `make -j`.
coverage: test
	$(UV) run coverage report --fail-under=90 --include="$(COVERAGE_INCLUDE)"

format:
	$(UV) run ruff format .
	$(UV) run ruff check . --fix

smoke:
	$(UV) run python -c "from ag_ui_adapter.bootstrap import create_app; create_app(); print('app factory OK')"
