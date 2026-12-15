# Architecture: load, ask, govern

Detail is in `design-detail.md`, reasons in `decisions.md`.

## In one paragraph
AI can write SQL, but it cannot be trusted to run it. This service sits between the SQL and the data. It reads what
the SQL would do, applies rules that use dbt tags, and then allows it, refuses it or asks a second person. Every
outcome is recorded.

## Architecture

```mermaid
flowchart LR
    subgraph load [1. Load]
        S[Seeds: sample and policy data] --> DBT[dbt: mask by tag, transform, test] --> D[(DuckDB: masked data only)]
    end
    subgraph ask [2. Ask]
        U[Analyst] --> Q[Saved AI-written SQL]
    end
    subgraph govern [3. Govern]
        A[Understand the SQL] --> P[Apply rules]
        P -- suspected only --> H[Second-person approval]
        H --> P
        P -- allow --> E[Read-only run]
        P --> L[(SQLite: audit and approvals)]
    end
    Q --> A
    E --> D
    E -- rows --> U
    P -- refuse --> U
    DBT -- tags and control catalogue --> P
```

## Three outcomes
| Ask | Outcome |
|---|---|
| total sales by country | **allow** |
| list each invoice total (suspected) | **ask** a second person |
| delete invoices, read a file or a raw table | **refuse** |

## Four principles
1. SQL is untrusted, whoever wrote it.
2. Refuse when unsure.
3. Data owners control access by tagging columns.
4. Layers: masked data, rules before the run, a read-only run, a record after.

## Not protected
No real login, a small result can still identify a person, and the audit log shows tampering but cannot prevent it.
This is a demonstration, not a production control.
