# Snowflake: the same load and the same service on a second target (phase 6, branch `snowflake`)

Built after the three-hour window, on a separate branch, so `main` is exactly what was submitted. Run on a Linux server that
holds the owner's Snowflake login (key-pair, from the environment). No account name, user or key is in this repository: the
`snowflake` target in `dbt/profiles.yml` reads `SNOWFLAKE_*` variables.

## What was run
```
dbt seed --profile governed_sql --target snowflake     PASS=7   ERROR=0
dbt run  --profile governed_sql --target snowflake     PASS=12  ERROR=0
dbt test --profile governed_sql --target snowflake     PASS=110 ERROR=0
```
The first `dbt run` failed (6 of 12 models) and the tests with it. Cause: Snowflake reports column names in upper case and the
column tags are lower case, so the masking macro found "untagged" columns. One line (compare names in lower case) fixed it; DuckDB
is unaffected. The failure is recorded in `agentic-workflow.md`.

## What it created (in the owner's database, five new schemas, nothing else touched)
| Schema | Objects |
|---|---|
| `GOVSQL_RAW` | 5 tables from the seeds |
| `GOVSQL_POLICY` | 2 tables: the control catalogue and the rule-to-control mapping |
| `GOVSQL_STAGING` | 5 views |
| `GOVSQL_INTERMEDIATE` | 1 view |
| `GOVSQL_MARTS` | 6 views (the masked models) |

Every schema is prefixed `GOVSQL_` by `macros/schema_name.sql` on this target, so the project can only write to schemas it owns.
The existing schemas in that database were listed before and after and are unchanged.

## It matches DuckDB
| Check | DuckDB | Snowflake |
|---|---|---|
| customers / invoices | 59 / 412 | 59 / 412 |
| USA invoices | 91 | 91 |
| email column | 64-character hash | 64-character hash |
| first name column | `***` | `***` |
| data tests | 110 pass | 110 pass |

## What changed in the code (5 files)
| File | Change |
|---|---|
| `dbt/profiles.yml` | a `snowflake` target from environment variables |
| `macros/schema_name.sql` | `GOVSQL_` prefix on Snowflake only |
| `macros/masked_select.sql` | `sha2(x, 256)` instead of `sha256(x)` on Snowflake; names compared in lower case |
| `models/intermediate/int_invoice_customer.sql` | `to_char(date, 'YYYY-MM')` instead of `strftime` on Snowflake |
| `tests/generic/expectations.sql` | `regexp_like` instead of `regexp_matches` on Snowflake |

## The service reads from Snowflake too (steps 6.3 and 6.4)
Set `GOVSQL_WAREHOUSE=snowflake` (with the `SNOWFLAKE_*` variables in the environment, never in a file here) and the same Streamlit
page, CLI, rules, approvals and audit log answer from Snowflake instead of the local file. Nothing else changes.

**The SQL is not the same text on both warehouses, so the design keeps the rules on logical names:**
1. The model is told the dialect (`Snowflake`) and the plain table names (no schema).
2. The SQL is parsed **as Snowflake** and checked against the same catalogue (`marts.<table>`). Snowflake upper-cases names; the
   checker lower-cases them for the comparison, so `DIM_CUSTOMER` and `dim_customer` are one table.
3. Cedar decides on logical names only. One rule set serves both warehouses.
4. **Only after the decision**, `executor.to_warehouse_sql` renames `marts.x` to the real schema `GOVSQL_MARTS.x`. This step checks
   again: one query, and every table must be in `marts` (no catalog, no other schema), or it refuses. So a rule gap cannot reach
   `GOVSQL_RAW` or any other schema in the database.
5. The Snowflake session has a statement timeout, a query tag and a row limit. Column names come back lower case.

One rule list change: `to_char` (Snowflake's date formatter) joined the function allowlist, as `time_to_str` did for DuckDB.

### Evidence (run on the Linux server, against the real warehouse)
- `tests/test_warehouse.py`: **31 passed**, of which 5 are live Snowflake tests (they skip where there is no login, so CI is unchanged).
  Live: a count by country returns `USA 13, Canada 8, ...`; email and first name come back masked; a held query is never run;
  `delete from fct_invoice` is refused by R1 and the executor refuses it too; the row limit applies.
- Saved questions through the service on Snowflake: customers by country and invoices by month `ALLOW`; sales by country and
  customer emails `NEEDS_APPROVAL`; the raw table `DENY` R2; "Remove all invoices" `DENY` R9.
- Approval flow: `bob` (approver) approved the held sales query, `ana` released it, it ran on Snowflake
  (`USA 523.06, Canada 303.96, France 195.10`, the same as DuckDB). The audit chain verified intact (11 records).
- The Streamlit page loads with `GOVSQL_WAREHOUSE=snowflake` and raises no exception (Streamlit's test runner). It was not driven in a browser on Snowflake.

## Not done (so, not claimed)
- **The pipeline load still builds the masked marts in DuckDB** (`var/serving.duckdb`) and the column catalogue (`bundle.json`) comes
  from that build; Snowflake holds the same tables built by `dbt --target snowflake`. Both are built from the same models, but nothing
  checks that the two catalogues stay identical. The audit log and approvals are still SQLite.
- **No read-only role on Snowflake.** The session uses the owner's existing service role, which can write. The defence is the rules plus
  the second check in `to_warehouse_sql`. A role that can only select from `GOVSQL_MARTS` is the right fix (step 6.3 as written).
- **A live model (OpenAI) was not run against Snowflake**; the saved-answer path was.
- **Masking is the same macro, not Snowflake masking policies** (6.2), and there are no row access policies (6.5).
- `./verify.sh` still runs on DuckDB; only the 5 live tests in `tests/test_warehouse.py` touch Snowflake, and only on the server.
- No CI job for it (6.6); it needs secrets that must not be on the default job.
- Created objects are views and seeded tables owned by the owner's service role. A narrower role is advisable.

## Run it again
```bash
# the service on Snowflake (the SNOWFLAKE_* variables set; unset DBT_PROFILE if your shell sets it)
GOVSQL_WAREHOUSE=snowflake streamlit run src/governed_sql/ui.py
GOVSQL_TEST_SNOWFLAKE=1 pytest tests/test_warehouse.py   # the live tests

pip install -r requirements-snowflake.txt        # in a separate environment if you like
set the SNOWFLAKE_* variables, then, from dbt/:
dbt seed --target snowflake && dbt run --target snowflake && dbt test --target snowflake
```
If your shell sets `DBT_PROFILE`, add `--profile governed_sql`.
