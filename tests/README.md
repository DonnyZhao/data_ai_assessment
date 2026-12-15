# Tests

Run with `./verify.sh`, or `pytest` for the tests alone.

| Test | Proves | Criterion |
|---|---|---|
| `test_data.py::test_personal_data_is_masked` | names, email and addresses are masked, and named with `_masked`; 59 customers | A2, masking only |
| `test_data.py::test_served_database_holds_only_masked_data` | only the marts schema is served | supports A4 |
| `test_data.py::test_naming_and_layering_standard_is_enforced` | six breaches of `docs/standards.md` each fail the load | S1 to S5 |
| `test_data.py::test_bad_data_fails_the_load` | a negative total, zero quantity, orphan line or orphan genre each stops the load | A9, data quality |
| `test_data.py::test_a_layer_that_loses_rows_fails_reconciliation` | dropped rows are caught against the parent table | data quality |
| `test_data.py::test_a_duplicated_invoice_line_fails_a_package_test` | a `dbt_utils` test stops the load | data quality |
| `test_data.py::test_missing_dbt_packages_fail_closed_with_the_fix` | missing packages stop the load and name `dbt deps` | A9 |
| `test_data.py::test_the_layers_hold_the_expected_models` | raw, staging, intermediate and marts exist | S1 |
| `test_data.py::test_build_fails_closed` | an untagged or wrongly tagged column stops the build | A9 |
| `test_data.py::test_each_rule_carries_its_control` | every rule reaches the service with its control | part of A14 |
| `test_data.py::test_a_rule_naming_an_unknown_control_fails_the_build` | a missing control stops the load | A16 |
| `test_config.py` | defaults, `.env.local` precedence, bad values, the key never printed, file permissions | A13, part of A19 |
| `test_policy.py` | every rule has a refused or held example; order of rules; 35 allowed functions; broken rules fail closed; names its control; query text never reaches Cedar | A1, A3-A6, A11, A14 |
| `test_ui.py` | the browser page answers, holds, refuses, shows the SQL, rule and control, and runs approve and release between two users; skipped when streamlit is not installed | A1, A3-A6 |
| `test_sources.py` (decline) | a model that says CANNOT_ANSWER is a recorded refusal, not a made-up ALLOW | D16 |
| `test_policy.py` (R9) | 13 requests to change data are refused by their words; 6 ordinary questions are not; no model is called | A20 |
| `test_approvals.py` | pending, approved, used, rejected, expired; no self-approval; only an approver; only the requester releases; once only; changed SQL and changed rules refused; every step recorded | A6, A7 |
| `test_ai_calls.py` | one audit record per model call, before the call; personal data is never sent (R11); the seed is read first and a missing control stops the call; no key or prompt stored | A22 |
| `test_review.py` | a second model can hold an answer, never loosen one; unclear or failing reviewer holds | D16 |
| `test_sources.py` | saved source needs no key; provider SQL goes through the same rules; no key in prompts or errors | A17, A18 |
| `test_cli.py` | each of 9 saved questions gets its expected decision; allowed ones use public columns; demo; audit check; missing load message | A1, A17 |
| `test_service.py` | answered and recorded, refused with no rows, held, only masked values, row and time limits, executor refuses writes and files, audit unreachable, no record means no rows | A1, A2, A3-A6, A15 |
| `test_store.py` | chain links, edited, deleted and forged records are found, an end cut is a stated limit, no result rows stored, write failure is loud | A8 |
| `test_analysis.py` | writes, hidden tables, file functions, uncheckable SQL and the sensitive columns a query touches are detected | facts for A3-A6 |
| `test_data.py` standards tests | a badly named column, a missing definition or owner, a personal column without `_masked` each fail the load | N1-N5, M1-M3 |
| dbt tests in `dbt/` | keys, links, ranges, reconciliation with parent tables, masks | data quality |

A decision can now be made, but nothing yet runs the query, records it or holds it, so A1, A7-A8 and A12-A15 are not met.
