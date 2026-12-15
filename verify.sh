#!/usr/bin/env bash
# The one check that CI also runs: lint, types, a full load, tests.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && source .venv/bin/activate
ruff check src tests
mypy
# dbt packages are installed once (needs the network, like pip install); later runs need none.
[ -d dbt/dbt_packages ] || (cd dbt && dbt deps --profiles-dir .)
python -m governed_sql.pipeline
pytest -q
