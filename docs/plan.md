# Execution plan

| | |
|---|---|
| Version | 2.1 |
| Window | first commit 16:29, final commit by 19:29 (2026-12-15) |
| Now | phases 1 and 2 accepted; phase 3 (approval) in progress |

## Phases
```mermaid
flowchart LR
    P0[0 Specify] --> P1[1 Load] --> P2[2 Ask] --> P3[3 Govern] --> P4[4 Operate] --> P5[5 Submit]
```

States: **done** (committed and accepted), **review** (built, waiting for the owner), **next**, **to do**,
**parked** (built early, not to be taken further yet).

## Working with a step
Each step has its own files, command and check.
- **To rerun it:** use its command.
- **To change it:** name the step, for example "change 1.2". Its row here and its criteria in `spec.md` change first,
  then the code, in a new commit. History is not rewritten.
- A phase starts when the owner has accepted the one before it.

## Phase 0: specify
| Step | What | Files | Check | State |
|---|---|---|---|---|
| 0.1 | requirements from the brief | `docs/requirements.md` | nothing in the brief missing | review |
| 0.2 | workflow, rules, criteria | `docs/spec.md` | rules make sense for a bank | review |
| 0.3 | architecture, threats, decisions | `evidence/design*.md`, `decisions.md` | clear on one page | review |

## Phase 1: load
| Step | What | Files | Run | Check | State |
|---|---|---|---|---|---|
| 1.1 | load sample and policy data | `dbt/seeds/` | `dbt seed` | 7 seeds load | done |
| 1.2 | mask by column tag | `models/marts/schema.yml`, `macros/masked_select.sql` | `dbt run` | 6 marts build | done |
| 1.3 | derived `int_invoice_customer` and `fct_sales` | `models/intermediate/`, `models/marts/fct_sales.sql` | `dbt run -s +fct_sales` | 412 rows | done |
| 1.4 | data tests | `schema.yml`, `dbt/tests/` | `dbt test` | keys and links pass | done |
| 1.5 | rule and control catalogue | `seeds/policy_controls.csv` | `dbt seed -s policy_controls` | 8 rules | done |
| 1.6 | **one-off:** export the AI policy reference | `scripts/export_policy_reference.sh`, `seeds/ai_policy_reference.csv` | see below | owner reads CSV and `docs/policy-reference.md` | done |
| 1.7 | publish masked-only data and policy bundle | `src/governed_sql/pipeline.py` | `python -m governed_sql.pipeline` | no raw table served | done |
| 1.8 | rules name controls by id; a missing id fails the build (A16) | `policy_controls.csv`, `seeds/schema.yml`, `pipeline.py` | `./verify.sh` | an unknown control fails the load | done |
| 1.9 | **added after review:** dbt layers and naming standard, enforced by the load | `docs/standards.md`, `models/{staging,intermediate,marts}/`, `pipeline.py` | `./verify.sh` | a wrongly named or mislayered model fails the load | done |
| 1.10 | **added after review:** data quality as dbt tests: not null, unique, links, ranges, mask checks, reconciliation with parent tables; packages `dbt_utils` and `dbt_expectations` from `packages.yml` | `schema.yml` files, `dbt/tests/generic/`, `dbt/packages.yml`, `verify.sh` | `cd dbt && dbt deps && dbt build` | 108 dbt tests pass; each kind of bad data fails the load | done |
| 1.11 | **added after review:** clear names kept simple (`total_amount`, `track_name`), a `_masked` suffix on personal columns; renamed as SQL aliases in dbt staging; enforced by the load | `models/staging/*.sql`, `macros/masked_select.sql`, `pipeline.py` | `./verify.sh` | a cryptic name or a wrong `_masked` fails the load | built, to review |
| 1.12 | **added after review:** technical and business metadata in dbt: definitions, owner, steward, source table and column; carried in the bundle for text-to-SQL | `models/marts/schema.yml`, `pipeline.py` | `./verify.sh` | a mart or column without its metadata fails the load | built, to review |

Run `dbt` commands from the `dbt/` folder with the virtualenv active; `dbt seed` comes first. They write the build
database only. **Queries see changes after `python -m governed_sql.pipeline`**, run from the root, which does 1.1 to 1.7.

**Step 1.6** is run by the owner or agent, never by a reviewer or CI:
`POLICY_PSQL='<read-only psql command>' scripts/export_policy_reference.sh`, then review the diff and commit.

## Phase 2: ask
| Step | What | Files | Check | Criteria | State |
|---|---|---|---|---|---|
| 2.1 | SQL analysis | `analysis.py` | `tests/test_analysis.py` | facts for A3-A6 | built early, to review |
| 2.2 | rules R1-R5, R7, R8 in Cedar, and R6 | `rules.cedar`, `policy.py` | each rule has a refused or held example | A3-A6, A11, A14 | built, to review |
| 2.3 | audit log | `store.py` | an edited record is detected | A8 | built, to review |
| 2.4 | read-only run, one entry point | `executor.py`, `service.py` | audit not reachable by query | A1, A2, A15 | built, to review |
| 2.5 | saved questions, command line (for tests and scripts), demo | `examples/`, `cli.py` | `python -m governed_sql.cli demo` answers one, holds one, refuses one | A1, A17 | built, to review |
| 2.6 | provider settings from `.env.local`, SQL source interface, stub provider | `config.py`, `sources.py`, `.env.example` | a stub provider's hostile SQL is refused; a missing endpoint is refused | A13, A18, A19 | built, to review |
| 2.7 | **optional:** live provider through one OpenAI-compatible endpoint | `sources.py` | the owner runs one question with their own endpoint; result in `verify.md` | | built; tried live with the owner's key, see `evidence/text-to-sql-trial.md` |
| 2.8 | **optional:** HTTP endpoint for AI agents, localhost only | `api.py` | an agent call is checked, held or refused like a command-line call | | optional |
| 2.9 | **added after review:** optional second model reviews the first model's SQL; it can only tighten (D16) | `sources.py`, `service.py`, `config.py` | a REJECT, an error or an unclear answer holds the query; it never loosens a refusal | A17, A18 | built, to review; Gemini key rejected by Google, tried with a stand-in |
| 2.11 | **added after review:** AI governance per model call: the policy seed is read first, each call is decided in Cedar (R8, R9, R11) and recorded | `rules.cedar`, `policy.py`, `service.py` | no call when a rule refuses or the catalogue lacks the controls; one record per call | A22 | built, to review |
| 2.10 | **added after review:** the Streamlit page is the interface for asking, approving and checking the audit log | `ui.py`, `requirements.txt` | the page answers, holds and refuses, and shows the SQL, rule and control | A1, A3-A6 | built, to review |

## Phase 3: govern
| Step | What | Files | Check | Criteria | State |
|---|---|---|---|---|---|
| 3.1 | hold suspected queries (R6) | `rules.cedar` | each row of spec 5.1 | A6 | built, to review |
| 3.2 | approve, reject, expire, run once | `store.py`, `service.py`, `cli.py` | self-approval and changed SQL refused | A7 | built, to review |

## Phase 4: operate
| Step | What | Check | Criteria | State |
|---|---|---|---|---|
| 4.1 | log lines and `python -m governed_sql.cli status` | decision appears; status reports chain | A12 | to do |
| 4.2 | settings and query limits | bad value stops; slow query is stopped | A13 | to do |
| 4.3 | runbook `evidence/operate.md` | every failure in spec section 8 has a recovery | B7 | built |

## Phase 6: Snowflake as a second target (planned, after the submission; needs an account)
The same load, rules and approval flow, with Snowflake in place of DuckDB. It is **not** part of the three-hour build: it
needs an account and a key, which the core path must never need (B13), and it could not be tested in the time left.
`docs/standards.md` section 3 already lists what changes.

| Step | What | Check | State |
|---|---|---|---|
| 6.1 | a `snowflake` dbt target (`dbt-snowflake`, key-pair login from the environment); the same models, tests and standards run on it | `dbt build --target snowflake` passes the same 110 data tests | **done** on branch `snowflake`: 7 seeds, 12 models, 110 tests pass (`evidence/snowflake.md`) |
| 6.2 | masking done by Snowflake: a masking policy per `personal` tag, replacing the `masked_select` macro on this target | a role without the privilege sees `***` or the hash; the same contract test as DuckDB | partly: same masking macro with `sha2`; native masking policies not done |
| 6.3 | a warehouse executor behind the same interface: read-only role, `STATEMENT_TIMEOUT_IN_SECONDS`, row limit, query tag | the executor tests pass against a Snowflake test schema | **done** (executor, timeout, row limit, query tag); a read-only role is not (`evidence/snowflake.md`) |
| 6.4 | SQL dialect: the analysis parses as `snowflake`; the function allowlist is rechecked for Snowflake names | every `test_analysis` and `test_policy` case runs for both dialects | **done**: parsed as Snowflake, logical names mapped to `GOVSQL_MARTS` after the decision |
| 6.5 | row access policies replace the missing row-level control (D12) | a user sees only the rows their role allows | planned |
| 6.6 | CI job that runs 6.1 to 6.4 only when Snowflake secrets are present (never on a fork or without them) | the default job still needs no secrets | planned |

What stays the same: Cedar rules, the approval lifecycle, the audit log (SQLite here; a Snowflake table or the bank's
log platform there), the Streamlit page, and the model-call governance. What the owner decides first: account and role
design, where the key lives, and whether the audit log moves.

## Phase 5: submit
| Step | What | Check | State |
|---|---|---|---|
| 5.1 | `evidence/verify.md` with real output | states what was not tested | built |
| 5.2 | fresh clone, install, then `./verify.sh` | A10 | done: 369 passed on a fresh clone |
| 5.3 | push and make public | **owner approves** | to do |

## Risks
| Risk | Response |
|---|---|
| time runs out before there is a working workflow | 2.2 to 2.6 come before anything optional |
| the analysis misses a way to read a column | refuse unknown constructs; only masked data is served |
| a live provider is unavailable or changes behaviour | the saved source is the default; the live path is optional and tested with a stub |
| the Cedar library behaves unexpectedly | fall back to Python rules and record why |
| unverified control references | marked and reviewed before publishing |

## If late
Drop 4.2's query limits, then the `status` command, each stated as a gap. Never drop the workflow, approval, tests or
evidence.
