# Intent

**Problem.** AI can turn a question into SQL, but nothing about that SQL can be trusted. Before it touches data,
something has to decide whether it may run and keep a record of why.

**Users.** An analyst who asks, an approver who signs off sensitive queries, and a data owner who controls access by
tagging columns in dbt.

**Workflow.** Load data, ask a question, govern the answer.

**Assumptions.** Public sample data. AI answers are saved in the repository. Users state their own role.

**Success.** A1-A15 in `docs/spec.md` pass under `./verify.sh`.
