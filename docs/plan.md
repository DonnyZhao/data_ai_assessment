# Execution plan

| | |
|---|---|
| Version | 1.3, **draft for the owner's review** |
| Window | first commit 16:29, final commit by 19:29 (2026-12-15) |
| Now | see the tracker below |

## Approach
Join the whole path first, as thin as possible (phase 2), then add controls to it. This avoids running out of time
with good parts and no working workflow.

```mermaid
flowchart LR
    P0[0 Specify] --> P1[1 Load] --> P2[2 Ask] --> P3[3 Govern] --> P4[4 Operate] --> P5[5 Submit]
```

## Tracker
One piece per turn. Each is committed on its own, so it can be reviewed or redone without the others.

| Piece | What | State |
|---|---|---|
| 0 | requirements, spec, plan, design | committed, open to change |
| 1 | load: seeds, masking, masked-only database | committed, **awaiting review** |
| 1x | **one-off, part of load:** export the AI policy reference from EC2 | exported, not committed, **awaiting review** |
| 2.1 | SQL analysis | committed early, parked until load is accepted |
| 2.2 | rules in Cedar, linked to the policy reference | waits for load |
| 2.3 | audit log | to do |
| 2.4 | read-only run and single entry point | to do |
| 2.5 | command line, saved questions, `make demo` | to do |
| 3 | approval of suspected queries | to do |
| 4 | status, logs, limits, runbook | to do |
| 5 | evidence, fresh clone, submission | to do |

**To revise a phase:** say which and what. Its section here and its criteria in `spec.md` change first, then the
code, in a new commit. History is not rewritten.

## One-off step 1x: AI policy reference
| | |
|---|---|
| Run by | the owner or the agent, once; never by a reviewer or CI |
| Command | `scripts/export_policy_reference.sh`, with `POLICY_PSQL` set to a read-only `psql` command |
| Output | `dbt/seeds/ai_policy_reference.csv` |
| Done when | the owner has read the CSV and the rule mapping, and it is committed |
| Refresh | run again, review the diff, commit |

## How every phase runs
1. Tests written from the phase's acceptance criteria (`spec.md` section 11).
2. Code, then `make verify`.
3. Folder README, traceability and `agentic-workflow.md` updated in the same phase.
4. Small commits, one working piece each.
5. A short report. The owner reviews the commits while work continues.

## Phases

### Phase 0: specify
- **Delivers:** requirements, spec, plan, architecture, design detail, decisions, intent.
- **Done when:** the owner accepts them.
- **Review:** is the workflow right; are the rules right; is anything the brief asks missing.

### Phase 1: load (built)
- **Delivers:** seeds, masking by tag, derived `sales` model, dbt tests, control catalogue, masked-only database.
- **Criteria:** A2 (masking), A9.
- **Done when:** `make verify` passes (it does: 28 dbt results, 5 tests).
- **Review:** `dbt/README.md`, `dbt/models/masked/schema.yml`, `dbt/seeds/policy_controls.csv`.

### Phase 2: ask
- **Delivers, in commit order:** saved questions in `examples/`; SQL analysis; Cedar rules R1-R5, R7, R8; read-only
  executor; SQLite audit chain; one entry point; command line; `make demo`.
- **Criteria:** A1-A5, A8, A11, A14-A17.
- **Tests first:** golden questions; hostile SQL (writes, base tables, file functions, hidden in subqueries and CTEs);
  an edited audit record; a rule with no catalogue entry.
- **Done when:** one question is answered and one refused, both recorded.
- **Review:** the rules file, then the demo output.

### Phase 3: govern
- **Delivers:** the row-level rule R6; approval lifecycle; approve, reject, run and list commands.
- **Criteria:** A6, A7.
- **Tests first:** each row of spec 5.1; self-approval, expiry, changed SQL, second use.
- **Done when:** held, approved and run appear in the demo and audit log.
- **Review:** spec 5.1 against the test list.

### Phase 4: operate
- **Delivers:** log lines, `make status`, settings tests, time and memory limits, `evidence/operate.md`.
- **Criteria:** A12, A13.
- **Done when:** every row of spec section 8 has a test or a stated gap.
- **Review:** could someone who did not build it recover from a failure using `operate.md`?

### Phase 5: submit
- **Delivers:** `evidence/verify.md` with real output, final evidence pack, fresh-clone run, CI result.
- **Criteria:** A10; every requirement has proof or a stated gap.
- **Owner approves:** push, and making the repository public.

## Risks
| Risk | Effect | Response |
|---|---|---|
| time runs out | no end-to-end workflow | phase 2 before anything optional |
| Cedar library behaves differently than expected | rules blocked | try it first in phase 2; fall back to Python and record why |
| the analysis misses a way to read a column | confidential data without approval | refuse unknown constructs; hostile cases; only masked data is served |
| documents drift from code | reviewer misled | traceability updated in each phase |
| EC2 export unavailable | rules lack real control ids | keep our own topics, marked `unverified`, and say so |
| unverified control references | a claim a bank would reject | marked `unverified`; owner checks before publishing |

## If late
Drop, in this order: time and memory limits, then `make status`, each stated as a gap. Never drop the workflow,
approval, tests or evidence.
