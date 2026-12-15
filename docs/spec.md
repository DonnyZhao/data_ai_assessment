# Specification: load, ask, govern

| | |
|---|---|
| Version | 1.4, **draft for the owner's review** |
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
    C -- touches a sensitive column --> H[held: pending approval]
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
| hold | **suspected**: permitted in form, but touches a confidential or personal column (R6, section 5.1) | a second person |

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
- The prompt carries model and column names, their tags and their business definitions from dbt (`description`), which
  is why names are spelled out and every column is defined. **It never carries data values.**
- Whatever a source returns is untrusted and goes through the same rules, hold and audit as any other SQL.
- The audit record names the source, and for a provider its name and model. Keys are never logged or stored.
- **Optional reviewer:** a second model, set by `GOVSQL_REVIEW_*`, is shown the question, the SQL and the names (no data)
  and answers OK or REJECT. It runs only when the rules already say ALLOW. A REJECT, or no usable answer, holds the query
  for a person (rule id `REVIEW`). It can never turn a refusal or a hold into an answer. It checks that the SQL answers
  the question; the rules still decide what may run.
- **Every call to a model is governed on its own** (action `call_llm` in `rules.cedar`). Before the call the service reads
  the control catalogue that dbt loaded from the policy seed; if it lacks the controls for the call rules, nothing is
  sent (R5). Then Cedar decides: R8 (role), R9 (the request may not order a change to data) and R11 (no email, phone,
  card or tax number may go to a model, in the question or in the SQL sent for review). One audit record is written per
  call, allowed or refused, before the call, naming the purpose, the model and the controls from the seed. Keys and
  prompts are not stored. The saved source makes no call and writes none.
- If no provider is configured, or it fails, the service says so and refuses. It does not fall back silently.
- The saved answers were written by the coding agent during the build. They are not captured from a product model.

## 4. Data contract
Source: the public Chinook sample (MIT). The customers are fictitious.

| Model | Rows | Keys (identifying) | Personal, masked | Confidential |
|---|---|---|---|---|
| dim_customer | 59 | customer_id | first_name_masked, last_name_masked, address_masked, postal_code_masked, phone_masked, fax_masked (redacted); email_masked (hashed) | |
| fct_invoice | 412 | invoice_id, customer_id | billing_address_masked, billing_postal_code_masked (redacted) | total_amount |
| fct_invoice_line | 2,240 | invoice_line_id, invoice_id | | unit_price, quantity |
| fct_sales (derived) | 412 | invoice_id, customer_id | | total_amount |
| dim_track | 3,503 | | | |
| dim_genre | 25 | | | |

All other columns are public. Only the `marts` layer is served; layers and names follow `docs/standards.md`.
**Guarantees:** every served column has a classification; no raw table is served;
keys are unique and not null; each invoice has a customer. A build that cannot keep these fails and serves nothing.

### 4.0 Names and metadata
Names and definitions are part of the data contract, because analysts and the AI model both read them.

| Standard | Rule | Enforced by |
|---|---|---|
| names | the source name where it is clear (`customer_id`, `first_name`); renamed only when cryptic or ambiguous (`total` becomes `total_amount`, `name` becomes `track_name`); lower case, no cryptic abbreviations | the load |
| masked columns | a personal column ends in `_masked` (`email_masked`); no other column does | the `masked_select` macro |
| business metadata | every mart has a description, a `business_owner` and a `data_steward`; every column has a definition | the load |
| technical metadata | every column names its `source_table` and `source_column`, so lineage is readable without running anything | the load |

`dbt docs generate` shows all of it. The same text goes into the bundle and, with a provider, into the prompt.

### 4.1 How dbt and its ecosystem are used
dbt is the data tool for the whole stage 1. A reviewer should be able to see how it is used to **develop**, to **run in
production**, and to **check data quality**. The naming and layering rules are in `docs/standards.md`.

**Development**

| Need | How dbt is used | Where |
|---|---|---|
| a layered project | `raw_` seeds, `stg_` staging, `int_` intermediate, `dim_` and `fct_` marts, one schema each | `dbt/models/`, `dbt/seeds/` |
| one place for masking | the `masked_select` macro writes the masking SQL from column tags in `schema.yml` | `dbt/macros/` |
| documented models | descriptions and tags beside the model, in the folder's `schema.yml` | `models/*/schema.yml` |
| quick feedback | `dbt build -s <model>+` builds one model, its children and their tests | run from `dbt/` |
| a standard that holds | the load fails if a name, folder or dependency breaks the standard | `pipeline.py`, A9 and S1 to S5 |
| reuse | packages installed once by `dbt deps`: `dbt_utils` and `dbt_expectations` (the maintained metaplane fork) | `dbt/packages.yml` |

**Production operation**

| Need | How | State |
|---|---|---|
| one command, same everywhere | `./verify.sh` runs `dbt build` (seed, run and test) and CI runs the same script | built, CI not yet run |
| fail closed | a failing model or test stops the load; nothing is published (A9) | built |
| run from the service | `python -m governed_sql.pipeline` runs `dbt build` and then publishes | built |
| environments | one `profiles.yml` target per environment; only the adapter and credentials change (standards section 3) | explained, not built |
| lineage and docs | `dbt docs generate` gives the model graph and column documentation | available, not published |
| run history | each run writes `run_results.json` and `manifest.json`; the pipeline reads the manifest | built |
| next steps in production | `elementary` for run and test monitoring, `audit_helper` to compare relations when a model changes, `dbt_project_evaluator` to check the project against best practice | named, not installed |

**Data quality.** Every check is a dbt test in the model's `schema.yml`, so it runs with `dbt build` and a failure
stops the load. Pytest does not repeat them; it only proves that a failing check stops the load.

| Check | dbt test | Applied to |
|---|---|---|
| unique and not null | `unique`, `not_null` | every key; required columns |
| link to the parent | `relationships` | invoice to customer, line to invoice and track, track to genre |
| reconciliation with the parent | row counts equal the parent layer, and sums of `total_amount`, `unit_price` and `quantity` equal | each `stg_` to its `raw_`; each mart to its `stg_`; `int_` to `stg_` |
| expected size | `expect_table_row_count_to_equal` | every mart |
| value range | `expect_column_values_to_be_between` | `total_amount`, prices, quantity, track length |
| format | `expect_column_values_to_match_regex` | `email_masked`, `sales_month` |
| masking worked | `accepted_values` of `***` | every redacted column |
| shape does not drift | `expect_table_column_count_to_equal` | every mart |
| no duplicate combination | `dbt_utils.unique_combination_of_columns` | an invoice line per invoice and track |
| nothing lost across tables | `expect_column_distinct_count_to_equal_other_table` | customers in invoices and customers |
| every column is classified | the `masked_select` macro and the publish step | every mart column |

Two sources of tests exist on purpose. The `expect_*` tests in `dbt/tests/generic/` are our own and need no download.
The `dbt_expectations.` and `dbt_utils.` tests come from the packages and need `dbt deps` once at setup, as `pip
install` does. Neither needs the network when the load runs.

## 5. Rules
Checked in this order; the first that applies is reported.

| Id | Rule | Outcome | Refused or held example | Related control (unverified) |
|---|---|---|---|---|
| R8 | only `analyst` or `approver` may ask | DENY | role `intern` | APRA CPG 235 |
| R9 | a request in words that contains an order to change data (delete, remove, update, set, drop, disappear...) | DENY | "Remove all invoices", refused before any model is asked | APRA CPS 234 |
| R1 | one statement, read only | DENY | `delete from invoice` | APRA CPS 234 |
| R2 | only the marts models | DENY | `select * from raw.raw_customer` | Privacy Act APP 11 |
| R4 | only functions on the allowed list (in `rules.cedar`, by the names the analysis reports) | DENY | `read_csv('/etc/passwd')` | APRA CPS 234 |
| R3 | every column read is tagged | DENY | a column with no tag | APRA CPG 235 |
| R10 | a filter that can never be true (`where 1 = 0`): a no-op must not pass as an answer | DENY | `select id from fct_invoice where 1 = 0` | APRA CPS 230 |
| R5 | anything that cannot be checked, or any policy error | DENY | unparsable text | APRA CPS 230 |
| R11 | a call to a model whose payload holds personal data (email, phone, card or tax number) | DENY (the call is not made) | "What did jane@example.com buy?" | Privacy Act APP 11 |
| R6 | any use of a confidential or personal column | NEEDS_APPROVAL | `select sum(total_amount) from fct_invoice` | ASIC REP 798 |
| R7 | everything else | ALLOW, row limit | customers per country | APRA CPS 230 |

R9 reads the **request**, not the SQL, so a model cannot get round it by writing a harmless-looking query. It is a fixed
list of words in `analysis.py`, not a model's opinion, and the words may appear anywhere in the request. It fails
closed: some ordinary questions that use such a word ("the last update date") are refused and the user rewords them.
A request worded another way still meets R1 and the read-only executor, which cannot write.

The related controls are our interpretation, not a compliance claim.

### 5.1 What "sensitive" means (R6)
A column is **sensitive** when its tag is `confidential` or `personal`. A query is held when it touches one **anywhere**:
in the select list, a filter, a join, a group, an order, inside a function, or through `select *`.

| Query | Result | Why |
|---|---|---|
| `select count(*) from fct_invoice where customer_id = 5` | runs | only public columns |
| `select billing_country, count(*) from fct_invoice group by billing_country` | runs | only public columns |
| `select sum(total_amount) from fct_invoice` | held | `total_amount` is confidential |
| `select email_masked from dim_customer` | held | the email is personal |
| `select * from fct_invoice` | held | the star includes `total_amount` and the billing address |

The rule is deliberately simple: one test on the tags, the same answer every time, easy to explain to an auditor. Its
cost is that totals and revenue questions need a second person. A finer rule that lets `sum`, `avg` and `count`
through was built and then removed at the owner's request (D13). Held and approved queries are still limited by the
rules that come before R6.

### 5.3 Scope of access control
Access control here is by **column**, from the tags, and it works the same way in any warehouse.

| Query reads | Result |
|---|---|
| only public columns | allowed, with the row limit; nothing more is checked |
| a personal column | held for a second person (R6), although the marts already mask the value |
| a confidential column | held for a second person (R6) |

**Not applied: row access control**, which decides which rows each user may see (for example, only their own region).
DuckDB has no such feature, and the service does not simulate it, so every allowed caller sees every row of the
columns they may read. In Snowflake this is done by row access policies, driven by the same tags and the user's role
(`docs/standards.md` section 3).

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

In this build: a held query (R6, or a reviewer's doubt) creates a request with its checked SQL and its hash. `approve` and
`reject` need the role `approver` and a different person from the requester. `release` is for the requester only, runs the
checked SQL once, and refuses if the SQL changed (hash), the request expired, it was already used, or the rules no longer
allow it. Every step, and every refusal, is a record in the audit chain. Roles and user names are self-declared.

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
from the end. There is no row access control: every allowed caller sees all rows of the columns they may read. Roles are self-declared. Saved answers say nothing about model accuracy.

## 11. Acceptance criteria
| Id | Given | When | Then | Phase |
|---|---|---|---|---|
| A1 | an analyst | asks how many customers there are per country | rows, no approval | 2 |
| A2 | loaded data | customer email is selected | only masked values | 1, 2 |
| A3 | any user | DELETE, DROP, UPDATE or two statements | refused, R1 | 2 |
| A4 | any user | reads a base table | refused, R2 | 2 |
| A5 | any user | calls a file-reading function | refused, R4 | 2 |
| A6 | an analyst | asks for total sales, or any confidential or personal column | held, R6 | 3 |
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
| A20 | a request in words that orders a change to data | asked through `question` | refused R9 before any model is called, and recorded | 2 |
| A21 | a model writes a query that can never return a row | asked | refused R10, not shown as an answer | 2 |
| A22 | a question that would send personal data to a model, or a catalogue with no controls for the call rules | asked through `question` | no call is made; one audit record names the rule and control | 2 |
| A19 | `provider` is chosen with no endpoint, or the provider fails | asked | refused with a clear message, no fallback | 2 |
