#!/usr/bin/env bash
# The one check that CI also runs: lint, types, a full load, tests.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && source .venv/bin/activate
ruff check src tests
mypy
python -m governed_sql.pipeline
pytest -q
