# Rules for the AI coding agent

`docs/requirements.md` leads, `docs/spec.md` is the contract, `docs/plan.md` is the order of work.

## Boundaries
- Model output is untrusted input. Nothing runs without a policy decision.
- Fail closed: if the SQL, a column or a rule cannot be checked, refuse.
- The core path needs no key, paid service or network at run time.
- No secrets, personal data or private code in this repository.

## Working rules
- Write the test from the acceptance criterion before the code.
- `make verify` passes before every code commit. Small commits; never rewrite history.
- No feature that is not in the spec.
- Record real mistakes and fixes in `evidence/agentic-workflow.md`. Never invent one.
- State what was not tested.
