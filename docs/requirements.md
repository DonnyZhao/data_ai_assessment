# Requirements from the brief

Paraphrased from the exercise brief. `spec.md` says how each is met, `plan.md` in what order, and
`evidence/verify.md` records the proof.

| Id | The brief asks for | How we meet it | State |
|---|---|---|---|
| B1 | one meaningful end-to-end workflow | load data, ask a question, govern the answer | load only |
| B2 | ownership of the whole slice, running locally with data and configuration | dbt load, service, local databases, sample data | load only |
| B3 | clear setup and run instructions | `README.md` | written for the load stage |
| B4 | one build, test and verify command, fit for CI | `./verify.sh`, GitHub Actions | works locally; CI not run |
| B5 | suitable tests, evaluation or acceptance checks | acceptance criteria, dbt tests, hostile cases | load tests only |
| B6 | safe handling of configuration, errors and failures | settings validated; refuse when unsure | build fails closed; settings untested |
| B7 | logs, status, known failure modes or runbook | structured log, a `status` command, `evidence/operate.md` | not built |
| B8 | at least one guarded failure or safe refusal | refused queries; a bad tag stops the build | build stops on a bad tag |
| B9 | concise evidence of AI agent use and of checking its output | `evidence/agentic-workflow.md`, `verify.md` | log kept; verify.md not written |
| B10 | evidence pack: intent, design, agentic workflow, verify, operate, decisions | `evidence/` | verify.md and operate.md missing |
| B11 | easy to navigate | `README.md`, `src/`, `tests/`, `examples/`, `dbt/`, `evidence/` | holds; examples/ not yet used |
| B12 | explain build, verify and promotion through CI/CD into cloud delivery | `evidence/design-detail.md` | drafted |
| B13 | no paid keys or private credentials for the core path | DuckDB, SQLite, saved answers | holds |
| B14 | synthetic, sample or public data only | public Chinook sample; policy references name public regulations | holds |
| B15 | AI coding agents as the main implementation tool | Claude Code | holds |
| B16 | public repository | made public after the owner's review | not yet |
| B17 | regular incremental commits, history never rewritten | one or more commits per phase | holds so far |
| B18 | at most 3 hours building | first to last commit within 3 hours | window ends 19:29 |

Not required: a browser screen, a live model inside the product, or a cloud deployment.
