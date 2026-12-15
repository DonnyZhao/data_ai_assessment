# Execution plan

| | |
|---|---|
| Version | 2.1 |
| Window | first commit 16:29, final commit by 19:29 (2026-12-15) |
| Now | phase 1 built; see the team board |

## Team board
The only place state is kept. Update it in the same commit as the work.

| Step | Task | Skill | Depends on | State | Blocker |
|---|---|---|---|---|---|
| 0.1-0.3 | requirements, spec, design | lead | | review | owner acceptance |
| 1.1-1.5, 1.7 | load, mask, test, publish | data engineer | | review | owner acceptance |
| 1.6 | export the policy reference | data engineer | read access to the catalogue | review | source links unchecked |
| 1.8 | rules name controls | data engineer | 1.6 | review | R6 control is a weak fit: needs risk or compliance |
| 2.1 | SQL analysis | application engineer | 1.7 | parked | phase 1 acceptance |
| 2.2 | Cedar rules | security engineer | 2.1, 1.8 | to do | phase 1 acceptance |
| 2.3 | audit log | application engineer | | to do | phase 1 acceptance |
| 2.4 | read-only run, one entry point | application engineer | 2.2, 2.3 | to do | |
| 2.5 | command line, saved questions, demo | application engineer | 2.4 | to do | |
| 3.1 | hold suspected queries | security engineer | 2.2 | to do | |
| 3.2 | approval lifecycle | application engineer | 2.3, 3.1 | to do | |
| 4.1 | logs and status | platform engineer | 2.4 | to do | |
| 4.2 | settings and query limits | platform engineer | 2.4 | to do | |
| 4.3 | runbook | platform engineer | 4.1 | to do | |
| 5.1-5.2 | evidence, fresh clone | reviewer | 2-4 | to do | |
| 5.3 | push, CI, make public | owner | 5.2 | to do | nothing pushed, so CI has never run |

```mermaid
flowchart LR
    S1[1 Load] --> A[2.1 analysis] --> R[2.2 rules] --> X[2.4 run]
    B[2.3 audit] --> X
    X --> C[2.5 demo]
    R --> H[3.1 hold] --> AP[3.2 approval]
    B --> AP
    X --> O[4 operate]
```

### Working as a team
| Topic | Rule |
|---|---|
| take a task | pick a `to do` step with no blocker; put your name beside the skill |
| parallel work | steps that do not depend on each other, such as 2.2 and 2.3, can run side by side |
| branch and review | one step, one branch, one pull request; a second person reviews |
| done | `./verify.sh` passes, the step's check is met, its README and this board are updated |
| blocked | write what is needed and from whom in the Blocker column |

Today one person and one AI agent do all the skills; the column shows how the work would split.

## Phases
```mermaid
flowchart LR
    P0[0 Specify] --> P1[1 Load] --> P2[2 Ask] --> P3[3 Govern] --> P4[4 Operate] --> P5[5 Submit]
```

States: **done** (committed and accepted), **review** (built, waiting for the owner), **to do**, **parked** (built early).

## Working with a step
Each step has its own files, command and check.
- **To rerun it:** use its command.
- **To change it:** name the step, for example "change 1.2". Its row here and its criteria in `spec.md` change first,
  then the code, in a new commit. History is not rewritten.
- A phase starts when the owner has accepted the one before it.

## Phase 0: specify
| Step | What | Files | Check |
|---|---|---|---|
| 0.1 | requirements from the brief | `docs/requirements.md` | nothing in the brief missing |
| 0.2 | workflow, rules, criteria | `docs/spec.md` | rules make sense for a bank |
| 0.3 | architecture, threats, decisions | `evidence/design*.md`, `decisions.md` | clear on one page |

## Phase 1: load
| Step | What | Files | Run | Check |
|---|---|---|---|---|
| 1.1 | load sample and policy data | `dbt/seeds/` | `dbt seed` | 7 seeds load |
| 1.2 | mask by column tag | `models/masked/schema.yml`, `macros/masked_select.sql` | `dbt run` | 6 views build |
| 1.3 | derived `sales` model | `models/masked/sales.sql` | `dbt run -s sales` | 412 rows |
| 1.4 | data tests | `schema.yml`, `dbt/tests/` | `dbt test` | 22 pass |
| 1.5 | rule and control catalogue | `seeds/policy_controls.csv` | `dbt seed -s policy_controls` | 8 rules |
| 1.6 | **one-off:** export the AI policy reference | `scripts/export_policy_reference.sh`, `seeds/ai_policy_reference.csv` | see below | owner reads CSV and `docs/policy-reference.md` |
| 1.7 | publish masked-only data and policy bundle | `src/governed_sql/pipeline.py` | `python -m governed_sql.pipeline` | no raw table served |
| 1.8 | rules name controls by id; a missing id fails the build (A16) | `policy_controls.csv`, `seeds/schema.yml`, `pipeline.py` | `./verify.sh` | an unknown control fails the load |

Run `dbt` commands from the `dbt/` folder with the virtualenv active; `dbt seed` comes first. They write the build
database only. **Queries see changes after `python -m governed_sql.pipeline`**, run from the root, which does 1.1 to 1.7.

**Step 1.6** is run by the owner or agent, never by a reviewer or CI:
`POLICY_PSQL='<read-only psql command>' scripts/export_policy_reference.sh`, then review the diff and commit.

## Phase 2: ask
| Step | What | Files | Check | Criteria |
|---|---|---|---|---|
| 2.1 | SQL analysis | `analysis.py` | `tests/test_analysis.py` | facts for A3-A6 |
| 2.2 | rules R1-R5, R7, R8 in Cedar | `rules.cedar`, `policy.py` | each rule has a refused example | A3-A5, A11, A14 |
| 2.3 | audit log | `store.py` | an edited record is detected | A8 |
| 2.4 | read-only run, one entry point | `executor.py`, `service.py` | audit not reachable by query | A1, A2, A15 |
| 2.5 | saved questions, command line, demo | `examples/`, `cli.py` | `python -m governed_sql.cli demo` answers one, refuses one | A1, A17 |

## Phase 3: govern
| Step | What | Files | Check | Criteria |
|---|---|---|---|---|
| 3.1 | hold suspected queries (R6) | `rules.cedar` | each row of spec 5.1 | A6 |
| 3.2 | approve, reject, expire, run once | `store.py`, `service.py`, `cli.py` | self-approval and changed SQL refused | A7 |

## Phase 4: operate
| Step | What | Check | Criteria |
|---|---|---|---|
| 4.1 | log lines and `python -m governed_sql.cli status` | decision appears; status reports chain | A12 |
| 4.2 | settings and query limits | bad value stops; slow query is stopped | A13 |
| 4.3 | runbook `evidence/operate.md` | every failure in spec section 8 has a recovery | B7 |

## Phase 5: submit
| Step | What | Check |
|---|---|---|
| 5.1 | `evidence/verify.md` with real output | states what was not tested |
| 5.2 | fresh clone, install, then `./verify.sh` | A10 |
| 5.3 | push and make public | **owner approves** |

## Risks
| Risk | Response |
|---|---|
| time runs out before there is a working workflow | 2.2 to 2.5 come before anything optional |
| the analysis misses a way to read a column | refuse unknown constructs; only masked data is served |
| the Cedar library behaves unexpectedly | fall back to Python rules and record why |
| unverified control references | marked and reviewed before publishing |

## If late
Drop 4.2's query limits, then the `status` command, each stated as a gap. Never drop the workflow, approval, tests or
evidence.
