# Requirements from the brief

Paraphrased from the exercise brief. `spec.md` says how each is met, `plan.md` in what order, and
`evidence/verify.md` records the proof.

| Id | The brief asks for | How we meet it |
|---|---|---|
| B1 | one meaningful end-to-end workflow | load data, ask a question, govern the answer |
| B2 | ownership of the whole slice, running locally with data and configuration | dbt load, service, local databases, sample data |
| B3 | clear setup and run instructions | `README.md` |
| B4 | one build, test and verify command, fit for CI | `make verify`, GitHub Actions |
| B5 | suitable tests, evaluation or acceptance checks | acceptance criteria, dbt tests, hostile cases |
| B6 | safe handling of configuration, errors and failures | settings validated; refuse when unsure |
| B7 | logs, status, known failure modes or runbook | structured log, `make status`, `evidence/operate.md` |
| B8 | at least one guarded failure or safe refusal | refused queries; a bad tag stops the build |
| B9 | concise evidence of AI agent use and of checking its output | `evidence/agentic-workflow.md`, `verify.md` |
| B10 | evidence pack: intent, design, agentic workflow, verify, operate, decisions | `evidence/` |
| B11 | easy to navigate | `README.md`, `src/`, `tests/`, `examples/`, `dbt/`, `evidence/` |
| B12 | explain build, verify and promotion through CI/CD into cloud delivery | `evidence/design-detail.md` |
| B13 | no paid keys or private credentials for the core path | DuckDB, SQLite, saved answers |
| B14 | synthetic, sample or public data only | public Chinook sample |
| B15 | AI coding agents as the main implementation tool | Claude Code |
| B16 | public repository | made public after the owner's review |
| B17 | regular incremental commits, history never rewritten | one or more commits per phase |
| B18 | at most 3 hours building | first to last commit within 3 hours |

Not required: a browser screen, a live model inside the product, or a cloud deployment.
