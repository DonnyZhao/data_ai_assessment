# Architecture: load, ask, govern

Detail is in `design-detail.md`, reasons in `decisions.md`.

## In one paragraph
AI can write SQL, but it cannot be trusted to run it. This service sits between the SQL and the data. It reads what
the SQL would do, applies rules that use dbt tags, and then allows it, refuses it or asks a second person. Every
outcome is recorded.

## Architecture

```mermaid
flowchart LR
    subgraph load [1. ETL]
        S[Seeds: sample and policy data] --> DBT[dbt: mask by tag, transform, test] --> D[(DuckDB: masked data only)]
    end
    subgraph ask [2. Text-to-SQL]
        U[Analyst] --> Q[SQL source: saved, or a configured LLM provider]
    end
    subgraph govern [3. AI governance]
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

## Extending it
The SQL source is a small interface. The default is saved answers, so a reviewer needs no key or network. The owner
can point it at any provider that speaks the OpenAI-compatible API, a hosted model, a local one or a gateway,
through environment settings. The rules do not change, because they check the SQL and not who wrote it.

## Three outcomes
| Ask | Outcome |
|---|---|
| customers per country (public columns only) | **allow** |
| total sales by country (touches the confidential `total_amount`) | **ask** a second person |
| delete invoices, read a file or a raw table | **refuse** |

## Four principles
1. SQL is untrusted, whoever wrote it.
2. Refuse when unsure.
3. Data owners control access by tagging columns.
4. Layers: masked data, rules before the run, a read-only run, a record after.

## Not protected
No real login, a small result can still identify a person, and the audit log shows tampering but cannot prevent it.
This is a demonstration, not a production control.

## Promotion to a cloud environment
How this slice would be built, verified and promoted (pull-request checks, a staging run of the dbt build, tests and policy
validation, then production on a cloud warehouse with the audit log sent to the bank's monitoring) is in
[design-detail.md section 6](design-detail.md). The same `./verify.sh` is the gate at every stage. The load and the service were
built and tested on Snowflake as the second target: see [snowflake.md](snowflake.md).
