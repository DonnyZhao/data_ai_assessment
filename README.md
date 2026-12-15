# data_ai_assessment

**Load data, ask a question, govern the answer.** Runtime controls for AI-written SQL, driven by dbt metadata.

AI can write SQL, but it cannot be trusted to run it. This project checks what a query would do before it touches
data, then allows it, refuses it or asks a second person, and records the outcome.

## Where the build stands
| Stage | What it does | State |
|---|---|---|
| 1. Load | sample and policy data into DuckDB, masked by dbt column tags | **works** |
| 2. Ask | a saved question runs through one service: Cedar rules decide, the read-only executor runs, the audit chain records | **works** (`demo`) |
| 3. Govern | a held question can be approved by a second person | not built |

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

Try it: one question answered, one held for a person, one refused, and the audit chain checked:

```bash
python -m governed_sql.cli demo
```

```bash
python -m governed_sql.cli verify-audit
```

Other commands: `list` shows the saved questions, `ask <id>` runs one, `sql "<SQL>"` runs any text through the same rules.

Optional, a browser page to ask questions (needs `pip install -r requirements-ui.txt`; the core path does not):

```bash
streamlit run src/governed_sql/ui.py
```

It shows the decision, the rule and control, the SQL, and the rows. It is a thin layer over the same service.

Run every check, as CI does (`./verify.sh fast` skips the 28 slow tests that rebuild a broken copy of the dbt project):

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
