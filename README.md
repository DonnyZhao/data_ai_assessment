# data_ai_assessment

**Load data, ask a question, govern the answer.** Runtime controls for AI-written SQL, driven by dbt metadata.

AI can write SQL, but it cannot be trusted to run it. This project checks what a query would do before it touches
data, then allows it, refuses it or asks a second person, and records the outcome.

## Where the build stands
| Stage | What it does | State |
|---|---|---|
| 1. Load | sample and policy data into DuckDB, masked by dbt column tags | **works** |
| 2. Ask | a saved AI-written query answers a question | not built |
| 3. Govern | rules, approval, audit log | not built |

## Run it
Needs Python 3.11 or later (3.12 used here) and `make`. No key or account. `make setup` downloads pinned packages.

```bash
make setup
```

```bash
make build
```

```bash
make verify
```

| Command | Does |
|---|---|
| `make setup` | creates `.venv` and installs packages |
| `make build` | loads the data and publishes the masked-only database in `var/` |
| `make verify` | lint, type check, build and tests; CI runs the same |

See the masked data after a build:

```bash
.venv/bin/python -c "import duckdb; print(duckdb.connect('var/serving.duckdb', read_only=True).sql('select customer_id, first_name, country from masked.customer limit 3'))"
```

## If something fails
| Symptom | Fix |
|---|---|
| setup says Python 3.11 or later is needed | `make setup PYTHON=python3.12` |
| build fails with `Untagged column` or `Missing or invalid tag` | tag the column in `dbt/models/masked/schema.yml`; this is the control working |

## Find your way
| Read | To learn |
|---|---|
| [docs/](docs/README.md) | what was asked, the spec and the plan |
| [evidence/](evidence/README.md) | architecture, decisions, how AI was used |
| [dbt/](dbt/README.md) | the data and how it is loaded and masked |
| [src/governed_sql/](src/governed_sql/README.md) | the code |
| [tests/](tests/README.md) | what is proven |

Sample data attribution: [NOTICE.md](NOTICE.md).
