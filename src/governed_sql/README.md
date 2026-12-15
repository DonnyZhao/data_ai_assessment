# Code

| Module | Job | State |
|---|---|---|
| `config.py` | settings from the environment, then `.env.local`; an invalid value stops the service | built, tested |
| `pipeline.py` | run dbt, enforce the naming standard, publish the marts-only database and the policy bundle | built |
| `analysis.py` | turn SQL into facts: tables, columns, functions, sensitive columns touched; it never decides | built |
| `rules.cedar`, `policy.py` | allow, refuse or ask, with a rule id and its control; `rules.cedar` holds every decision, Python only supplies facts | built |
| `executor.py` | run checked SQL read only on the served file, no file access, time, memory and row limits | built |
| `store.py` | tamper-evident audit chain and the approval requests, in SQLite | built |
| `service.py` | the one entry point: decide, run if allowed, record, return; no record means no rows | built |
| `sources.py` | where SQL comes from: saved answers, or one OpenAI-compatible provider; optional second-model review | built |
| `ui.py` | the interface: a Streamlit page over the same service (ask, approve, release, audit check) | built |
| `cli.py` | `pending`, `approve`, `reject`, `release <approval id>`, `demo`, `ask <id>`, `sql "<SQL>"`, `list`, `verify-audit`; all through the service | built |

The checks the load enforces are listed in `docs/standards.md`: layers, column names and metadata.

The publish step removes the old output first, so a failed build leaves nothing that can be queried.
