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
Needs Python 3.11 or later (3.12 used here). No key or account. Run from the repository root.

```bash
python3.12 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

Install the dbt packages once (this needs the network, as `pip install` does; the load itself needs none):

```bash
cd dbt && dbt deps && cd ..
```

It installs `dbt_utils` 1.4.2, `dbt_expectations` 0.10.10 and `dbt_date` 0.21.0 (see `dbt/package-lock.yml`). With no
network, copy `dbt/dbt_packages/` from a machine that has it.

Load the data and publish the marts-only database:

```bash
python -m governed_sql.pipeline
```

Run every check, as CI does:

```bash
./verify.sh
```

To run the load one dbt step at a time, from the `dbt/` folder:

```bash
cd dbt && dbt seed && dbt run && dbt test && cd ..
```

See the masked data after a build:

```bash
python -c "import duckdb; print(duckdb.connect('var/serving.duckdb', read_only=True).sql('select customer_id, first_name_masked, country from marts.dim_customer limit 3'))"
```

## Settings
Nothing is required. To change a setting or choose an AI provider, copy `.env.example` to `.env.local`, edit it and run
`chmod 600 .env.local`. Git ignores that file, so keys stay private. A real environment variable overrides it.

## If something fails
| Symptom | Fix |
|---|---|
| install fails to find packages | the `python3` in use is too old; create the venv with `python3.12` |
| build fails with `Untagged column` or `Missing or invalid tag` | tag the column in `dbt/models/marts/schema.yml`; this is the control working |

## Find your way
| Read | To learn |
|---|---|
| [docs/](docs/README.md) | what was asked, the spec and the plan |
| [evidence/](evidence/README.md) | architecture, decisions, how AI was used |
| [dbt/](dbt/README.md) | the data and how it is loaded and masked |
| [src/governed_sql/](src/governed_sql/README.md) | the code |
| [tests/](tests/README.md) | what is proven |

Sample data attribution: [NOTICE.md](NOTICE.md).
