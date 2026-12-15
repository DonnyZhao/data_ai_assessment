# Agentic workflow

**Tool.** Claude Code (desktop app), model Claude Sonnet 5.5. The agent writes the code, tests and documents. The
owner chose the use case and steered the design.

**Prepared before the first commit.** A practice build of the same idea, by the same agent, was stopped and set
aside. Its requirements, spec, plan and design were reworked into the documents in the first commit. Code here is
written inside the build window but is informed by that attempt; the sample data files are copied from it.

## Owner's steering, from the practice attempt
- Stopped the agent for building before the design was reviewable, and required the brief to lead spec and plan.
- Asked for architecture first and detail second.
- Defined the workflow as load, ask, govern.
- Brought ideas from earlier governance work: named controls on each decision.
- Raised SQLite; after debate it holds records while rules stay in git.
- Dropped per-phase approvals as over-engineering.

## Corrections during the build
- `make setup` failed on the first run: it used the system `python3` (too old for the pinned packages). The Makefile now prefers 3.12 and checks the version.
