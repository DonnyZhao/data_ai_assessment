# Spec: load, ask, govern

Status: agreed with the owner before the first commit.

## 1. The one workflow
1. **Load.** dbt loads sample data and policy reference data into DuckDB, and builds masked models from column tags.
2. **Ask.** An analyst picks a question; an AI-written SQL answer is loaded.
3. **Govern.** The service checks the SQL and returns rows, a refusal with a reason, or holds it for a second person.
   Every outcome is recorded.

## 2. Users
| User | Wants |
|---|---|
| Analyst | rows, or a clear reason why not |
| Approver | approve or reject a sensitive query |
| Data owner | control access by tagging columns in dbt |

## 3. Data
Chinook sample sales tables (public, MIT). customer, invoice, invoiceline, track, genre, plus one small derived
model, `sales` (invoice with country and month). Customers stand in for customers, invoices for transactions.

- **Personal (masked):** name, email, phone, fax, address, postal code, billing address and postal code.
- **Confidential:** invoice total, unit price and quantity on invoice lines, and `sales.total`.
- **Identifying:** personal columns and the customer, invoice and invoice line keys.

## 4. Rules
| Id | Rule | Outcome |
|---|---|---|
| R1 | one statement, read only | DENY |
| R2 | only the masked models may be read | DENY |
| R3 | every column read has a dbt tag | DENY, and the build fails |
| R4 | only functions on the allowed list | DENY |
| R5 | SQL that cannot be checked, or any policy error | DENY |
| R6 | confidential data at row level | NEEDS_APPROVAL |
| R7 | anything else | ALLOW, with a row limit |
| R8 | only an analyst or approver may ask | DENY |

**Row level (R6)** means a query uses a confidential column and either:
- uses it anywhere other than inside `sum`, `avg` or `count` with only arithmetic in between (so `max`, lists,
  window functions, filtering and ordering all count), or
- uses an identifying column, other than to join two keys or inside `count`.

Personal data is always masked. Approval cannot unmask it.

## 5. Approval
Only an approver may approve, never their own request. A request expires and is used once. It is tied to a hash of
the checked SQL, and the rules run again before it executes.

## 6. Interfaces
Command line: ask, approve, reject, run, requests, status, audit, demo.

## 7. Acceptance criteria
| Id | Criterion |
|---|---|
| A1 | total sales by country returns rows without approval |
| A2 | selecting customer email returns masked values |
| A3 | DELETE, DROP, UPDATE and two statements are refused |
| A4 | reading a base table is refused |
| A5 | a file-reading function is refused |
| A6 | a row-level invoice total query waits for approval |
| A7 | self-approval, expired approval and changed SQL are refused |
| A8 | editing an audit record is detected |
| A9 | an untagged column fails the build |
| A10 | a clean checkout passes `make setup` and `make verify` with no key or account |
| A11 | unparsable SQL, or a policy error, is refused with a reason |
| A12 | each decision writes a log line; `make status` reports databases, rules and audit chain |
| A13 | an invalid setting stops the service and runs nothing |
| A14 | each verdict names its rule and related control; a rule with no catalogue entry is refused |
| A15 | a query cannot read audit or approval records, and only the executor opens the data for queries |

## 8. Where things are kept
| What | Where |
|---|---|
| masked business data | DuckDB serving file, opened read only |
| rules and control catalogue | git; the catalogue is loaded by `dbt seed` |
| audit log and approvals | SQLite, created by the service |

Links from rules to regulations are our interpretation, not a compliance claim.

## 9. Not in scope
Authentication, a browser screen, a live model, schedules or incremental loads, cloud deployment.

## 10. Known limitations
Saved answers say nothing about model accuracy. Small groups and repeated queries can still reveal individuals.
Hashed values can be guessed. The audit log shows tampering but cannot prevent it. Roles are self-declared.
