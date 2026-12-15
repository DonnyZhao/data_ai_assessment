# Tests

Run with `./verify.sh`, or `pytest` for the tests alone.

| Test | Proves | Criterion |
|---|---|---|
| `test_data.py::test_personal_data_is_masked` | names, email and addresses are masked; 59 customers | A2, masking only |
| `test_data.py::test_served_database_holds_only_masked_data` | only the marts schema is served | supports A4 |
| `test_data.py::test_naming_and_layering_standard_is_enforced` | six breaches of `docs/standards.md` each fail the load | S1 to S5 |
| `test_data.py::test_the_layers_hold_the_expected_models` | raw, staging, intermediate and marts exist | S1 |
| `test_data.py::test_build_fails_closed` | an untagged or wrongly tagged column stops the build | A9 |
| `test_data.py::test_each_rule_carries_its_control` | every rule reaches the service with its control | part of A14 |
| `test_data.py::test_a_rule_naming_an_unknown_control_fails_the_build` | a missing control stops the load | A16 |
| `test_config.py` | defaults, `.env.local` precedence, bad values, the key never printed, file permissions | A13, part of A19 |
| `test_analysis.py` | writes, hidden tables, file functions, uncheckable and row-level SQL are detected | facts for A3-A6 |
| dbt tests in `dbt/` | unique and non-null keys, invoice to customer link, row counts | |

The facts exist, but no rule decides on them yet, so A1, A3-A8 and A11-A15 are not met.
