# Snowflake: the same load on a second target (phase 6, branch `snowflake`)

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

## Not done (so, not claimed)
- **The service does not run on Snowflake.** The pipeline publish step, the read-only executor, the SQL analysis (it parses as DuckDB)
  and the audit log are still DuckDB and SQLite. Only the dbt load is replicated (plan steps 6.3 and 6.4).
- **Masking is the same macro, not Snowflake masking policies** (6.2), and there are no row access policies (6.5).
- The Python tests were not run against Snowflake; `./verify.sh` still runs on DuckDB.
- No CI job for it (6.6); it needs secrets that must not be on the default job.
- Created objects are views and seeded tables owned by the owner's service role. A narrower role is advisable.

## Run it again
```bash
pip install -r requirements-snowflake.txt        # in a separate environment if you like
set the SNOWFLAKE_* variables, then, from dbt/:
dbt seed --target snowflake && dbt run --target snowflake && dbt test --target snowflake
```
If your shell sets `DBT_PROFILE`, add `--profile governed_sql`.
