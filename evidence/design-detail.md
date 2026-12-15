# Design detail

**Draft for review.** Read `design.md` first. Only stage 1, load, is built.

## 1. Components
| Component | Owns | Must not | Where | State |
|---|---|---|---|---|
| dbt project | load, masking, tags, data tests, control catalogue | decide about queries | `dbt/` | built |
| pipeline | run dbt; enforce the naming standard; publish the marts-only database and policy bundle | publish an untagged column | `pipeline.py` | built |
| settings | read and validate configuration | accept a bad value | `config.py` | built, untested |
| analysis | facts about the SQL, and the checked SQL | decide | `analysis.py` | planned |
| policy | decision and rule id | parse or run SQL | `rules.cedar`, `policy.py` | planned |
| executor | run checked SQL read only, with limits | accept unchecked text | `executor.py` | planned |
| records | audit chain, approvals | store result rows | `store.py` | planned |
| sources | give the service SQL: saved answers, or a configured provider | send data values; decide | `sources.py` | planned |
| service | the one entry point | hold rules of its own | `service.py` | planned |

Facts and decisions are separate so a reviewer can read the rules without reading the parser.

## 2. A held query, end to end
```mermaid
sequenceDiagram
    actor An as Analyst
    participant S as Service
    participant P as Rules
    participant R as Records (SQLite)
    actor Ap as Approver
    participant D as Masked data
    An->>S: ask (invoice totals)
    S->>P: facts about the SQL
    P-->>S: NEEDS_APPROVAL (R6)
    S->>R: request + audit
    S-->>An: held, request id
    Ap->>S: approve request
    S->>R: status + audit
    An->>S: run request
    S->>P: check again, compare hash
    S->>D: read only, row limit
    S->>R: audit
    S-->>An: rows
```

## 3. Trust boundaries and threats
| Threat | Stopped by | Remaining risk |
|---|---|---|
| AI or a user writes destructive SQL | R1; read-only connection | |
| a configured provider returns hostile SQL | the same rules, hold and audit as any SQL | the analysis may miss a construct |
| the question text steers the model | its output is checked, and the prompt holds names and tags, never values | a model may still write bad SQL, which is refused |
| the provider key leaks | read from the environment; never logged, stored or committed | `.env.dev` handling is the owner's |
| reads raw or personal data | R2; raw data is not in the served database; masking | hashed email can be guessed |
| reads files or calls out | R4 allowed list; external access off | |
| parser and database read the text differently | run SQL regenerated from the checked tree | the analysis may miss a construct |
| infers one person's figures | R6 | small groups, repeated queries |
| approves own request | approver must differ | roles are self-declared |
| SQL changed after approval | hash of checked SQL | |
| audit record edited | hash chain | records cut from the end; whole log rewritten |
| heavy query stalls the service | time and memory limits | no rate limit |
| a tag is weakened | git review; build fails on a missing tag | a wrong but valid tag passes |

## 4. Traceability
| Criterion | Rule | Enforced by | Test | State |
|---|---|---|---|---|
| A1 | R7 | policy, executor | | planned |
| A2 | | `macros/masked_select.sql` | `test_data.py` | masking passes; query path planned |
| A3, A4, A5 | R1, R2, R4 | analysis, policy | | planned |
| A6, A7 | R6 | policy, records | | planned |
| A8 | | records | | planned |
| A9 | R3 | masking macro, pipeline | `test_data.py` | passes |
| A10 | | `verify.sh`, CI | CI | not run yet |
| A11 | R5 | analysis, policy | | planned |
| A12, A13 | | service, settings | | planned |
| A14 | all | catalogue, service | | catalogue loaded; check planned |
| A16 | all | dbt relationship test on the seeds | `test_data.py` | passes |
| A15 | R2 | executor, records | `test_data.py` (no raw tables) | partly |

## 5. Ownership and change control (proposed)
| Change | Who proposes | Who approves | Check | Roll back |
|---|---|---|---|---|
| column tag or masked model | engineer | data owner | `./verify.sh` | revert, rebuild |
| rule or allowed function | engineer | data owner and security reviewer | hostile cases | revert |
| control catalogue entry | engineer | risk or compliance | source checked | revert, rebuild |
| setting | operator | service owner | startup validation | restore |

## 6. CI/CD and promotion to a cloud enterprise environment
**Built:** a GitHub Actions workflow installing the requirements and running `./verify.sh` on pushes to `main` and pull requests,
read-only permission, no secrets. It has not run yet: nothing is pushed.

**Proposed, not built:**

| Stage | What runs | Gate |
|---|---|---|
| pull request | lint, types, tests, hostile cases, dbt build, secret and dependency scans | code owner; data owner for tags and rules |
| build | one container image and a versioned policy bundle | image scan, bill of materials, signature |
| development | deploy by pipeline against a non-production warehouse | one allowed, one refused, one approval query |
| test | the same image, masked or synthetic data | acceptance and security tests, access review |
| production | the same image; only configuration differs | change approval by another person; rollback ready |

| Local | Cloud |
|---|---|
| DuckDB | warehouse with its own roles, masking policies and a read-only query role |
| typed role | single sign-on |
| SQLite records | protected append-only storage owned by another team |
| environment variables | secrets manager and managed configuration |
| log file | central logging, metrics, alerts |

Roll back the image and policy bundle together. Audit records are never rolled back. The analysis parses the DuckDB
dialect, so another warehouse needs its dialect, function list and hostile cases redone.

## 7. Gap to production
| Today | A bank would need |
|---|---|
| column-level control only; no row access control | row access policies by role, driven by the same tags (Snowflake) |
| self-declared roles | single sign-on and managed roles |
| controls in one service | permissions also enforced by the database, and only the service holding credentials |
| local records | protected storage, chain head held elsewhere, retention |
| unkeyed hashing | keyed tokenisation and key management |
| no group-size control | minimum group size or query budgets |
| no monitoring | alerts on refusals, approvals and failures |
| no model in the loop | model evaluation and model risk review |
