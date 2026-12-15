# Code

| Module | Job | State |
|---|---|---|
| `config.py` | settings from the environment, then `.env.local`; an invalid value stops the service | built, tested |
| `pipeline.py` | run dbt, enforce the naming standard, publish the marts-only database and the policy bundle | built |
| `analysis.py` | turn SQL into facts: tables, columns, functions, sensitive columns touched; it never decides | built |
| `rules.cedar`, `policy.py` | allow, refuse or ask, with a rule id and its control; `rules.cedar` holds every decision, Python only supplies facts | built |
| `executor.py` | run checked SQL read only, with limits | planned |
| `store.py` | tamper-evident audit chain in SQLite (approvals are added in phase 3) | audit built |
| `service.py`, `cli.py` | the one entry point and the command line | planned |

The checks the load enforces are listed in `docs/standards.md`: layers, column names and metadata.

The publish step removes the old output first, so a failed build leaves nothing that can be queried.
