# Execution plan

Join the whole path first, as thin as possible, then add controls.

| Phase | Builds | Done when | Brief |
|---|---|---|---|
| 0 Agree | requirements, spec, plan, design, decisions | first commit | B1, B12 |
| 1 Load | seeds, masking by tag, one derived model, dbt tests, policy catalogue, masked-only database | `make build` | B2, B5, B14 |
| 2 Ask | saved questions, analysis, rules, one entry point, read-only run, audit, command line | a question answered and one refused | B1, B8 |
| 3 Govern | row-level rule, approval | A6, A7 | B1 |
| 4 Operate | status, logs, settings, limits, hostile cases, runbook | A12, A13 | B6, B7 |
| 5 Submit | evidence, fresh-clone check, repository made public on approval | every requirement has proof or a stated gap | B9-B11, B16 |

Each phase: tests from the criteria, code, `make verify`, commit. The agent runs the phases without stopping for
approval. It stops before a push, making the repository public, or committing data exported from the owner's systems.

**If late:** drop limits and extras, and say so. Never drop the workflow, approval, tests or evidence.
