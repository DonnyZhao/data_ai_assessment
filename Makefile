PY := .venv/bin
export PYTHONPATH := src
PYTHON ?= $(shell command -v python3.12 || command -v python3)

.PHONY: setup load-seed load-models load-test build lint test verify

setup:
	$(PYTHON) -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or later is needed; try: make setup PYTHON=python3.12")'
	$(PYTHON) -m venv .venv
	$(PY)/pip install -q -r requirements.txt

DBT := GOVSQL_BUILD_DB=$(CURDIR)/var/build.duckdb $(PY)/dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt --target-path $(CURDIR)/var/dbt-target --log-path $(CURDIR)/var/dbt-logs

# The whole load, then publish. The steps below rerun one part; only `build` changes what queries see.
build:
	$(PY)/python -m governed_sql.pipeline

load-seed:
	@mkdir -p var
	$(DBT) seed $(DBT_ARGS)

load-models:
	$(DBT) run $(DBT_ARGS)

load-test:
	$(DBT) test $(DBT_ARGS)

lint:
	$(PY)/ruff check src tests
	$(PY)/mypy

test:
	$(PY)/pytest -q

verify: lint build test
