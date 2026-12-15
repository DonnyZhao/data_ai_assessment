# Operate: running it, seeing its state, and recovering from failure

Status of this document: written from the code and tests as they stand. Where something is not built, it says so.

## What runs
| Part | Where | Started by |
|---|---|---|
| the data (masked marts, rules bundle) | `var/serving.duckdb`, `var/bundle.json` (the unmasked build is `var/build.duckdb`) | `python -m governed_sql.pipeline` |
| the interface | a Streamlit page on `http://localhost:8501` | `streamlit run src/governed_sql/ui.py` |
| the audit log and approval requests | `var/records.sqlite` (SQLite) | created on first use |
| the same service for scripts | `python -m governed_sql.cli ...` | on demand |

Settings come from the environment, then `.env.local`, then defaults (spec section 9). A bad value stops the service with
a message that never repeats the value. `.env.local` holding a key must be mode 600 or it is refused.

## How to see its state (what exists today)
| Question | How | Honest limit |
|---|---|---|
| Is the audit trail intact? | the page's "Check the audit log" button, or `python -m governed_sql.cli verify-audit` | cannot show records cut from the **end** of the log (spec section 10) |
| What did it decide, and why? | `sqlite3 var/records.sqlite "select at,event,user,decision,rule_id,control_id from audit order by id desc limit 20"` | result rows are never stored |
| What is waiting for a person? | "Held for a person" on the page, or `python -m governed_sql.cli pending` | |
| Which model calls were made? | audit events named `ai_call:generate:<model>` and `ai_call:review:<model>`, allowed or refused | prompts and keys are not stored |
| Which source and reviewer are on? | the sidebar of the page | |

**Not built:** a `status` command and structured log lines (plan 4.1). The audit table is the record of every decision
today. This is a stated gap, not a hidden one.

## Failure modes and recovery
| What goes wrong | What the user sees | Why it is safe | Recovery |
|---|---|---|---|
| The data was never loaded, or `var/` was deleted | "The data is not loaded. Run: python -m governed_sql.pipeline" | the service will not start without the served database | run the pipeline |
| The load fails (bad data, a column with no tag, a missing definition or owner, a badly named column, a rule naming an unknown control) | the build stops with the reason; the old served data and bundle are removed | nothing half-built can be queried | fix the named model, seed or YAML; rerun the pipeline. Tests in `tests/test_data.py` show each case |
| An invalid setting | the service stops with the setting name | nothing runs | fix `.env.local` or the environment variable |
| `.env.local` holds a key and other users can read it | the file is refused | a key never sits in a readable file | `chmod 600 .env.local` |
| SQL cannot be parsed or a column cannot be traced | `DENY`, rule R5 | fail closed | rewrite the question; if it is a legitimate construct, the analysis needs an extension and a test |
| The rules file is broken, or Cedar errors | `DENY`, rule R5, for everything | a policy error is a refusal | restore `rules.cedar` from git; `test_policy.py` has a broken-rules case |
| A rule has no entry in the control catalogue | `DENY` (R5) | an unexplained rule is refused | add the row to `dbt/seeds/policy_controls.csv`, reload |
| The control catalogue lacks the controls for the model-call rules | no model is called (R5) | nothing is sent without a named control | add the missing controls to the seed, reload |
| A request orders a change to data (R9), or holds personal data (R11) | `DENY` before any model is called | the model never sees it | reword the question; some harmless words are refused (a known false refusal) |
| The model declines or writes a query that can never return a row | `DENY` (rule `SOURCE` or R10), recorded | a no-op is not presented as an answer | reword the question |
| The provider (the model that writes SQL) is down, times out or rejects the call | a clear message, nothing runs, **no fallback to saved answers** | no silent change of behaviour | check the endpoint and key in `.env.local`; set `GOVSQL_SQL_SOURCE=saved` to work without it |
| The reviewer model is down or answers unclearly | the answer is held for a person (rule `REVIEW`) | fail closed | fix the reviewer settings, or remove the `GOVSQL_REVIEW_*` lines to run without a reviewer. The Gemini key supplied for this build was rejected by Google (the project is suspended) |
| A query touches a confidential or personal column (R6) | `NEEDS_APPROVAL` with an approval id | a person decides | a different person with the role `approver` approves; the requester releases |
| An approval request expires (3600 s by default) | "This request has expired" | an old yes does not last | ask again; change `GOVSQL_APPROVAL_TTL_SECONDS` |
| Someone approves their own request, or a non-approver tries | refused and recorded | spec section 6 | have a different approver act |
| The approved SQL was edited in the store, or the rules changed before the release | "changed" or "no longer allow", recorded | the hash of the checked SQL and a second run of all rules | ask again |
| A query runs too long or uses too much memory | stopped and recorded as failed; no partial rows | time and memory limits in the executor | narrow the question, or raise `GOVSQL_TIMEOUT_SECONDS` and `GOVSQL_MEMORY_LIMIT_MB` |
| The audit record cannot be written (disk full, file locked, read-only) | no rows are returned | no answer without a record | free the disk or fix permissions on `var/records.sqlite` |
| The audit chain is broken | "Audit chain broken at record N" | tamper-evident, not tamper-proof | investigate record N; the log must not be edited. Restore from a backup of `var/records.sqlite` |
| The page shows nothing after pressing Ask | usually the form had not submitted | the page uses a form with a spinner since the fix logged in `evidence/agentic-workflow.md` | reload the page; press Enter or Ask |

## Routine operations
- **Reload the data:** `python -m governed_sql.pipeline` (removes the old served files first).
- **Run every check:** `./verify.sh` (full) or `./verify.sh fast` (skips the 28 tests that rebuild a broken copy of the dbt project).
- **Work with no key or network:** unset the provider lines in `.env.local`. The saved source needs nothing.
- **Rotate a model key:** edit `.env.local` (keep mode 600); restart the page. Keys are never written to the audit log or to git.
- **Back up:** copy `var/records.sqlite`. Everything else can be rebuilt by the pipeline.

## Known limits that affect operation
- Users and roles are self-declared: there is no sign-in.
- The service is single-machine (DuckDB and SQLite files). Scaling out and the Snowflake path are described in
  `docs/standards.md` and `evidence/design-detail.md`, not built.
- The word list behind R9 and the pattern list behind R11 are incomplete by nature; the read-only executor and R1 stand behind R9.

## Promotion to a cloud environment
How this slice would be built, verified and promoted (pull-request checks, a staging run of the dbt build, tests and policy
validation, then production on a cloud warehouse with the audit log sent to the bank's monitoring) is in
[design-detail.md section 6](design-detail.md). The same `./verify.sh` is the gate at every stage. The load and the service were
built and tested on Snowflake as the second target: see [snowflake.md](snowflake.md).
