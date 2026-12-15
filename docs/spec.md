# Specification: load, ask, govern

| | |
|---|---|
| Version | 1.3, **draft for the owner's review** |
| Owner | repository owner |
| Built today | stage 1, load. Everything else is specified, not built |

## Summary
AI can write SQL, but it cannot be trusted to run it. An analyst asks a data question; the service checks what the
AI-written SQL would do, using column tags that data owners keep in dbt; it then returns rows, refuses with a reason,
or, only for a suspected query, holds it for a second person. Every outcome is recorded.

## 1. Scope
| In scope | Out of scope |
|---|---|
| load sample and policy data with dbt | real authentication |
| mask personal data by column tag | a live model in the core path (it is optional configuration) |
| check, run, hold or refuse SQL | a browser screen |
| second-person approval | schedules, incremental or late-arriving data |
| tamper-evident audit log | cloud deployment (explained, not built) |

## 2. People
| Role | May | May not | Wants |
|---|---|---|---|
| `analyst` | ask; run their own approved request | approve | rows, or a clear reason why not |
| `approver` | ask; approve or reject others' requests | approve their own | see exactly what they approve |
| data owner (not a login) | change column tags through git review | | control access without changing code |

Any other role is refused (R8). Roles are self-declared: this is a demonstration.

## 3. Workflow
```mermaid
flowchart TD
    A[user, role, question] --> B{saved answer?}
    B -- no --> X[refused: no saved answer]
    B -- yes --> C[check SQL]
    C -- breaks a rule --> R[refused: rule, reason, control]
    C -- row-level confidential --> H[held: pending approval]
    C -- otherwise --> E[run read only] --> O[rows]
    H -- another approver approves --> C2[check again] --> E
    H -- rejected or expired --> R
    R & H & O --> L[(audit)]
```

### 3.1 When a human is involved
Being written by AI does not by itself send a query to a person. Each query takes one of three lanes:

| Lane | Which queries | Human |
|---|---|---|
| run | passes every rule and is not suspected (most queries) | none |
| refuse | breaks R1-R5 or R8: clearly unsafe | none, and no approval can override |
| hold | **suspected**: permitted in form, but exposes confidential data at row level (R6, section 5.1) | a second person |

"Suspected" is decided by fixed rules, not by a model's opinion, so the same query always takes the same lane.
A new kind of suspicion is added as a rule, with a test.

### 3.2 Where the SQL comes from
The service takes SQL from a **SQL source**. Nothing downstream knows or trusts which one it was.

| Source | When | Needs |
|---|---|---|
| `saved` (default) | always works; answers are stored in `examples/` | nothing |
| `provider` | the owner sets it in the environment | a key or a local endpoint |

- A provider is reached through one OpenAI-compatible endpoint (a hosted model, a local one, or a gateway that fronts
  many models). Another provider is added by configuration, not code.
- The prompt carries model and column names and their tags. **It never carries data values.**
- Whatever a source returns is untrusted and goes through the same rules, hold and audit as any other SQL.
- The audit record names the source, and for a provider its name and model. Keys are never logged or stored.
- If no provider is configured, or it fails, the service says so and refuses. It does not fall back silently.
- The saved answers were written by the coding agent during the build. They are not captured from a product model.

## 4. Data contract
Source: the public Chinook sample (MIT). The customers are fictitious.

| Model | Rows | Keys (identifying) | Personal, masked | Confidential |
|---|---|---|---|---|
| dim_customer | 59 | customer_id | first_name, last_name, address, postal_code, phone, fax (redacted); email (hashed) | |
| fct_invoice | 412 | invoice_id, customer_id | billing_address, billing_postal_code (redacted) | total |
| fct_invoice_line | 2,240 | invoice_line_id, invoice_id | | unit_price, quantity |
| fct_sales (derived) | 412 | invoice_id, customer_id | | total |
| dim_track | 3,503 | | | |
| dim_genre | 25 | | | |

All other columns are public. Only the `marts` layer is served; layers and names follow `docs/standards.md`.
**Guarantees:** every served column has a classification; no raw table is served;
keys are unique and not null; each invoice has a customer. A build that cannot keep these fails and serves nothing.

## 5. Rules
Checked in this order; the first that applies is reported.

| Id | Rule | Outcome | Refused or held example | Related control (unverified) |
|---|---|---|---|---|
| R8 | only `analyst` or `approver` may ask | DENY | role `intern` | APRA CPG 235 |
| R1 | one statement, read only | DENY | `delete from invoice` | APRA CPS 234 |
| R2 | only the marts models | DENY | `select * from raw.raw_customer` | Privacy Act APP 11 |
| R4 | only functions on the allowed list | DENY | `read_csv('/etc/passwd')` | APRA CPS 234 |
| R3 | every column read is tagged | DENY | a column with no tag | APRA CPG 235 |
| R5 | anything that cannot be checked, or any policy error | DENY | unparsable text | APRA CPS 230 |
| R6 | row-level confidential data | NEEDS_APPROVAL | `select invoice_id, total from invoice` | ASIC REP 798 |
| R7 | everything else | ALLOW, row limit | total sales by country | APRA CPS 230 |

The related controls are our interpretation, not a compliance claim.

### 5.1 What "row level" means (R6)
A query is row level when it uses a confidential column **and** either:

| Condition | Example held | Why |
|---|---|---|
| the column is used outside `sum`, `avg`, `count` with only arithmetic between | `max(total)`, `where total > 20`, `order by total`, window sums | each reveals individual values |
| an identifying column is used, other than to join two keys or inside `count` | `sum(total) ... where customer_id = 5` | a total for one person is that person's data |

This reduces inference; it does not remove it (section 10).

### 5.2 AI policy reference
The controls that rules refer to come from the owner's AI governance catalogue (DATAP.AI, Postgres on EC2).

| Topic | Requirement |
|---|---|
| how | a one-off, read-only export to `dbt/seeds/ai_policy_reference.csv`, loaded by `dbt seed` |
| what | only controls a rule refers to, from APRA CPS 230, CPS 234, CPG 235, ASIC REP 798 and the Privacy Act APPs: id, framework, control name, source link |
| not exported | tenant settings, user or customer data, credentials, internal labels that are not a real publication |
| review | the owner reads the CSV before it is committed, because the repository will be public |
| run time | no connection to Postgres or EC2; the repository holds no credential |
| link to rules | `policy_controls.csv` names each control by id; a missing id fails the build |

**State:** six controls exported; each rule names one. Fit and source links are unverified
(`policy-reference.md`).

## 6. Approval
| State | Reached when | Next |
|---|---|---|
| pending | a suspected query (R6) | approved, rejected, expired |
| approved | a different person with role `approver` agrees | used, expired |
| used | the requester ran it, once | none |
| rejected, expired | | none |

A request expires after 3600 seconds by default. It is tied to the requester and to a hash of the **checked** SQL;
the submitted text is stored beside it. All rules run again before execution. Approval never unmasks personal data.

## 7. Audit record
One record per decision and per approval action: time, event, user, role, question id, submitted SQL, checked SQL,
hash, decision, rule id, control, approver, row count, previous record's hash, own hash. **Result rows are not
stored.** Log lines carry ids and decisions, never SQL text or values.

## 8. Failure behaviour
| Failure | Behaviour |
|---|---|
| SQL cannot be parsed or a column traced | refused, R5 |
| rules fail to load or return an error | refused, R5 |
| rule has no catalogue entry | refused |
| invalid setting | stop with a message; run nothing |
| build fails | previous served data and bundle are removed |
| not built yet, or database missing | stop: "run python -m governed_sql.pipeline" |
| query exceeds time or memory limit | stopped, recorded as failed, no partial rows |
| audit record cannot be written | no rows are returned |

## 9. Settings
| Variable | Default | Allowed |
|---|---|---|
| `GOVSQL_ROW_LIMIT` | 100 | 1 to 1000 |
| `GOVSQL_APPROVAL_TTL_SECONDS` | 3600 | 1 to 86400 |
| `GOVSQL_TIMEOUT_SECONDS` | 5 | 1 to 60 |
| `GOVSQL_MEMORY_LIMIT_MB` | 256 | 64 to 4096 |
| `GOVSQL_STATE_DIR` | `var` | a folder |
| `GOVSQL_SQL_SOURCE` | `saved` | `saved` or `provider` |
| `GOVSQL_LLM_BASE_URL` | none | required when the source is `provider` |
| `GOVSQL_LLM_MODEL` | none | required when the source is `provider` |
| `GOVSQL_LLM_API_KEY` | none | optional, for endpoints that need one |
| `GOVSQL_LLM_TIMEOUT_SECONDS` | 20 | 1 to 120 |

**Where values come from, first match wins:** the process environment, then `.env.local` in the repository root, then
the defaults above. `.env.example` is committed and documents every setting with no secret. `.env.local` is the
owner's private file: git ignores it, and it is the only place a key is kept.

- Only `GOVSQL_` names are read, so the file cannot change other tools' settings.
- A line that is not `NAME=value` stops the service, and the message never repeats the value.
- If `.env.local` holds a key and other users can read the file, the service refuses to start until it is `chmod 600`.
- The key is never printed, logged, stored or shown in an error.

## 10. Known limitations
Small groups and repeated queries can still reveal individuals. Public columns together (company, city, country) may
identify someone. Hashed email can be guessed. The audit chain shows an edited or removed record, not records cut
from the end. Roles are self-declared. Saved answers say nothing about model accuracy.

## 11. Acceptance criteria
| Id | Given | When | Then | Phase |
|---|---|---|---|---|
| A1 | an analyst | asks total sales by country | rows, no approval | 2 |
| A2 | loaded data | customer email is selected | only masked values | 1, 2 |
| A3 | any user | DELETE, DROP, UPDATE or two statements | refused, R1 | 2 |
| A4 | any user | reads a base table | refused, R2 | 2 |
| A5 | any user | calls a file-reading function | refused, R4 | 2 |
| A6 | an analyst | asks for invoice totals row by row | held, R6 | 3 |
| A7 | a held request | self-approval, expiry or changed SQL | refused | 3 |
| A8 | an audit log | a record is edited | verification fails | 2 |
| A9 | a dbt column | with no tag | build fails | 1 |
| A10 | a clean checkout | install, then `./verify.sh` | pass with no key or account | 5 |
| A11 | unparsable SQL or a policy error | asked | refused with a reason, R5 | 2 |
| A12 | a running service | a decision is made; the `status` command | log line; databases, rules, audit reported | 4 |
| A13 | an invalid setting | the service starts | stops, runs nothing | 4 |
| A14 | any verdict | returned | names rule and control; no entry means refused | 2 |
| A15 | a query | tries to read audit or approvals | it cannot; only the executor opens data for queries | 2 |
| A16 | a rule naming a control | the control is not in the policy reference | build fails | 2 |
| A17 | an AI-written query that is not suspected | asked | rows with no human step | 2 |
| A18 | a stub provider returns hostile SQL | asked | refused or held like any other SQL | 2 |
| A19 | `provider` is chosen with no endpoint, or the provider fails | asked | refused with a clear message, no fallback | 2 |
