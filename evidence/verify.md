# Verify: what was run, what it showed, what was not tested

All figures below come from runs made during the build. Nothing is estimated.

## 1. A clean checkout passes with no key or account (A10)
Cloned the pushed repository into an empty folder, created a virtual environment, ran `pip install -r requirements.txt`, then
`./verify.sh`. No `.env.local`, no key, no account.

```
pip exit 0
verify exit 0
All checks passed!                              (ruff)
Success: no issues found in 11 source files     (mypy, strict)
Loaded. Masked data: .../var/serving.duckdb     (dbt load, then publish)
369 passed in 203.26s (0:03:23)                 (pytest, all tests including the 28 slow ones)
```
Run on macOS, Python 3.12.

### Also on a second machine
The tracked files were copied (additive, no secrets, no `.env.local`) to a new folder on a Linux server and run there with
Python 3.12: install, dbt load and `./verify.sh` gave `369 passed in 305.83s (0:05:05)`, exit 0. That server holds a
Snowflake connection, which is the target of the planned phase 6; this repository does not use it yet.

## 2. CI on a clean Linux machine
GitHub Actions (`ubuntu-latest`, Python 3.12) runs the same `./verify.sh`. Its history on this repository:

| Run | Result | Cause and fix |
|---|---|---|
| first push | failed | import order: `governed_sql` was third-party locally and first-party in CI; pinned in `pyproject.toml` |
| second | failed | a test of mine asserted the single letter `k` was absent from a printout; made it use a distinctive value |
| every run since, including the Streamlit and approval commits | passed | |

Both failures are real and are logged in `agentic-workflow.md`.

## 3. Tests by area (369 pytest tests; the dbt tests run inside the load)
| File | Tests | What it proves |
|---|---|---|
| `test_policy.py` | 118 | each rule (R1 to R11) has a refused or held example; the order of rules; broken rules fail closed; the function allowlist; R9 wording, R10 no-ops |
| `test_analysis.py` | 62 | writes, hidden tables, file functions, uncheckable SQL, sensitive columns |
| `test_data.py` | 33 | the load fails closed (untagged or badly tagged column, bad name, missing definition, data-quality failures); masking |
| `test_service.py` | 22 | decide, run, record; limits; the executor cannot write or read files; no audit record means no rows |
| `test_ai_calls.py` | 22 | one governed decision and one audit record per model call; personal data never sent; the seed is read first |
| `test_sources.py` | 21 | saved source with no key; provider SQL meets the same rules; hostile SQL; a declining model |
| `test_cli.py` | 20 | each saved question gets its expected decision; approval commands |
| `test_review.py` | 18 | a second model can only tighten, never loosen |
| `test_store.py` | 16 | the audit chain detects an edited, deleted or forged record |
| `test_approvals.py` | 15 | pending, approved, used, rejected, expired; no self-approval; once only; changed SQL refused |
| `test_config.py` | 12 | defaults, `.env.local` precedence, bad values, key never printed, file permissions |
| `test_ui.py` | 10 | the page answers, holds, refuses, runs approve and release between two users |
| dbt tests (run by the load) | 110 at the last count | keys, links, ranges, reconciliation with parent tables, masks, metadata |

## 4. Acceptance criteria against evidence
| Criterion | Evidence | State |
|---|---|---|
| A1, A17 answered with no human step | `test_service`, `test_cli`, `test_sources` | met |
| A2 only masked values | `test_data`, `test_service` | met |
| A3, A4, A5 write, base table, file function refused | `test_policy`, `test_service` | met |
| A6 sensitive column held | `test_policy`, `test_approvals`, `test_ui` | met |
| A7 self-approval, expiry, changed SQL refused | `test_approvals` | met |
| A8 edited audit record found | `test_store` | met, with a stated limit (section 5) |
| A9 untagged column fails the build | `test_data` | met |
| A10 clean checkout passes | section 1 | met on macOS and, by CI, on Linux |
| A11 unparsable SQL or policy error refused | `test_policy`, `test_analysis` | met |
| A12 log line and `status` command | **not built** | **not met** |
| A13 invalid setting stops the service | `test_config` | met |
| A14 verdict names rule and control; no entry means refused | `test_policy`, `test_data` | met |
| A15 audit not reachable by a query | `test_service` | met |
| A16 unknown control fails the build | `test_data` | met |
| A18, A19 hostile provider SQL, provider failure, no fallback | `test_sources` | met against a local stub server |
| A20, A21, A22 | `test_policy`, `test_ai_calls` | met |

## 5. Real model use (not part of the automated tests)
- **Writer model:** `gpt-5.1` through one OpenAI-compatible endpoint, tried on 11 questions, then on follow-up cases (a
  delete request, a personal-data question). Recorded in `text-to-sql-trial.md`. The first prompt told the model to avoid
  confidential columns and produced a wrong, allowed answer; the strftime function was missing from the allowlist; the
  model answered a delete request with a harmless-looking SELECT. All three were found only by trying a live model and are
  fixed (decisions D16 to D18).
- **Reviewer model:** Google's Gemini key was rejected (`CONSUMER_SUSPENDED`). The reviewer was tried live with `gpt-5.1`
  as a stand-in on four cases; it caught the wrong "total sales" answer. **Gemini itself was not tested.**
- **The web page:** the automated tests drive it headless. The agent also used it in a browser and found the Ask-button
  problem that the tests had missed (logged).

## 6. What was not tested, or is not covered
- **Gemini 2.5 Flash as reviewer:** no working key. Only the stand-in and a stub server.
- **Accuracy of a model's SQL:** 11 to 15 questions, one model, answers not checked against a known-correct result. This is
  not a measure of how often a model is right.
- **A fresh clone with no network:** `dbt deps` needs the network once. The no-network path (copying `dbt/dbt_packages/`) is
  described but was not run.
- **Windows, Linux desktop, other browsers:** the code ran on macOS and in CI on Linux; the page was seen in one browser.
- **Concurrent approvals:** the state change is one SQL `update ... where status = ...`, which is atomic, but no test
  races two approvers.
- **Load and size:** the sample data is small (59 customers, 412 invoices). Nothing was measured on large data.
- **The audit tail:** a record cut from the end of the log is not detected (stated in the spec).
- **Identity:** users and roles are self-declared; there is no sign-in. The approval rules are enforced but anyone can
  claim any role.
- **R9 and R11 completeness:** a fixed word list and fixed patterns. Reworded requests and names or addresses get past
  them; R1, the read-only executor and the masking stand behind them.
- **Control references:** each rule's related control is our interpretation, marked `unverified`, `loose` or `weak` in the
  seed (R6's fit is weak). The source links were not checked against the sources.
- **A12:** no `status` command and no log lines; the audit table is the record (see `operate.md`).
- **Cloud promotion, Snowflake:** described in `design-detail.md` and `docs/standards.md`, not built.
- **The R4 function list:** the agent's proposal; the owner never confirmed it.

## 7. How to run it again
```bash
./verify.sh          # everything, about 3.5 minutes
./verify.sh fast     # skips the 28 tests that rebuild a broken copy of the dbt project, about 35 seconds
```
