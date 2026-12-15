PY := .venv/bin
export PYTHONPATH := src
PYTHON ?= $(shell command -v python3.12 || command -v python3)

.PHONY: setup build lint test verify

setup:
	$(PYTHON) -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or later is needed; try: make setup PYTHON=python3.12")'
	$(PYTHON) -m venv .venv
	$(PY)/pip install -q -r requirements.txt

build:
	$(PY)/python -m governed_sql.pipeline

lint:
	$(PY)/ruff check src tests
	$(PY)/mypy

test:
	$(PY)/pytest -q

verify: lint build test
