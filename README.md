# data_ai_assessment

**Load data, ask a question, govern the answer.** Runtime controls for AI-written SQL, driven by dbt metadata.

AI can write SQL, but it cannot be trusted to run it. This project checks what a query would do before it touches
data, then allows it, refuses it or asks a second person, and records the outcome.

![End-to-end workflow: ETL, text-to-SQL and AI governance](docs/workflow.svg)

## Where the build stands
| Stage | What it does | State |
|---|---|---|
| 1. ETL | sample and policy data into DuckDB, masked by dbt column tags | **works** |
| 2. Text-to-SQL | a question runs through one service: Cedar rules decide, the read-only executor runs, the audit chain records | **works** (web page) |
| 3. AI governance | a held question waits for a second person, who approves or rejects it; the requester then runs it once | **works** (web page) |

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

Open the web page (this is the interface; it runs on your machine at http://localhost:8501):

```bash
streamlit run src/governed_sql/ui.py
```

Pick an example in the sidebar, or type a question, then press Ask. With no key it answers the saved questions; the page
says which source is in use. What to try:

| Do this | You see |
|---|---|
| "How many customers do we have in each country?" | **ALLOW**, the SQL, a table |
| "What are total sales by country?" | **NEEDS_APPROVAL** (R6): a confidential column. Set User `bob`, Role `approver`, press Approve; set User back to `ana`, press Release |
| "Delete all invoices" | **DENY** (R9), before anything is asked of a model |
| Role `intern` | **DENY** (R8) |
| "Check the audit log" (sidebar) | the hash chain is intact |

Everything the page does is also available as a command line (`python -m governed_sql.cli demo`, `list`, `ask`,
`question`, `sql`, `pending`, `approve`, `reject`, `release`, `verify-audit`), which the tests and scripts use.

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
