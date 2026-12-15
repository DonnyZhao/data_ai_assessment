# Decisions

**Draft for review.**

## D1. dbt column tags are the policy source
- **Context:** data owners need to control access without a code change.
- **Decision:** classification and masking live in `schema.yml`; the build and the rules read them.
- **Alternatives:** a separate policy file (drifts from the models); database grants (DuckDB has none).
- **Consequence:** a tag edit is an access change and is reviewed as one.

## D2. DuckDB for data, SQLite for records, rules in git
- **Context:** the audit log needs small writes from more than one process, out of reach of data queries.
- **Decision:** DuckDB holds masked data; SQLite holds audit and approvals; rules and catalogue stay in git.
- **Alternatives:** DuckDB only (write locking, records beside data); rules in SQLite (no review or history).
- **Consequence:** a second file to explain and back up; no new package.

## D3. Queries see a database holding only masked data
- **Context:** the build database also holds raw tables, and DuckDB has no roles.
- **Decision:** publish masked results into a separate file and open only that one.
- **Alternatives:** rely on rule R2 alone (one analysis bug would expose raw data).
- **Consequence:** an extra step, and data is as fresh as the last build.

## D4. Cedar decides; Python only collects facts
- **Context:** rules must be readable by someone who does not read the parser.
- **Decision:** analysis reports facts, Cedar returns the decision and rule.
- **Alternatives:** conditions in Python (simpler, harder to review); a separate policy server.
- **Consequence:** a second language, and the facts become a contract.

## D5. Run SQL regenerated from the checked tree
- **Context:** the checker and the database may read the same text differently.
- **Decision:** execute SQL generated from what was checked, never the submitted text.
- **Alternatives:** run the submitted text.
- **Consequence:** column headings can change; approval hashes the checked SQL and records both.

## D6. Saved AI answers by default; real providers by configuration
- **Context:** a reviewer must run it with no key or paid account.
- **Decision:** questions and their AI-written SQL are stored in `examples/`, behind a SQL source interface that a
  configured provider can also fill.
- **Alternatives:** require a model key; ship a local model (large download).
- **Consequence:** by default no live AI is shown and model accuracy is not tested. A provider is chosen by
  environment settings through one OpenAI-compatible endpoint, and its output meets the same rules. The control does
  not depend on which model is used. The same codebase runs with no key. Private values live in a git-ignored
  `.env.local`, the same two-layer idea as the owner's other platform: a committed example and a private file.

## D7. A human only for suspected queries
- **Context:** approving every AI-written query would not scale, and reviewers would stop reading them.
- **Decision:** safe queries run, clearly unsafe ones are refused, and only suspected ones are held.
- **Alternatives:** approve all AI SQL (slow, rubber-stamping); no human (no judgement on sensitive use).
- **Consequence:** the definition of "suspected" carries the risk, so it is written as rules and tested.

## D8. Export the policy reference once, from the owner's catalogue
- **Context:** the owner already keeps AI governance controls in Postgres on EC2.
- **Decision:** export the needed rows to a reviewed seed file.
- **Alternatives:** query Postgres at run time (needs credentials, breaks a clean checkout); write our own only.
- **Consequence:** a snapshot that can go stale, and it becomes public with the repository.

## D9. A dbt naming and layering standard, enforced by the build
- **Context:** many engineers will add models. Without one standard each chooses names and layers, and masking gets
  copied or skipped. The first version had one flat `masked` schema, which hid the layers and overstated what it did.
- **Decision:** `raw_` seeds, `stg_` staging, `int_` intermediate and `dim_` / `fct_` marts, each in its own schema and
  folder, following dbt's published guidance. Only marts are served. The rules are in `docs/standards.md`, and the
  load fails when a name, folder or dependency breaks them.
- **Alternatives:** the flat schema (simple, but not how a team works); a written standard with no check (it drifts).
- **Consequence:** more files for a small sample, which is the cost of a standard that scales. The warehouse can change
  (see standards section 3) without changing the layers.
- **Raised by:** the owner, in review of phase 1. The agent had not applied it.

## D10. Data quality is dbt tests, with a package and a few local macros
- **Context:** the owner wants data checks where dbt engineers expect them, using the dbt ecosystem, and the brief wants
  a simple setup.
- **Decision:** checks are dbt tests in `schema.yml` (not pytest assertions on data). The maintained
  `metaplane/dbt_expectations` and `dbt_utils` packages are pinned in `dbt/packages.yml` and installed once by
  `dbt deps`. A few local `expect_*` macros stay, so the basic checks work with no download.
- **Alternatives:** only local macros (nothing to learn, but code to own); the Python Great Expectations tool (heavy,
  a second place for checks); elementary and `dbt_project_evaluator` (useful in production, too much for this sample).
- **Consequence:** setup has one more command, which needs the network once, like `pip install`. The load itself needs
  none. The package list follows the owner's `dbt-demo` project.
- **Raised by:** the owner. The first version had keys and one row-count check only.

## D11. dbt packages are listed and pinned, not committed
- **Context:** `dbt_packages/` is 8.4 MB in 473 files. The brief asks for local running and clear setup, not for an
  install with no network, and `pip install` already needs the network once.
- **Decision:** commit `packages.yml` and `package-lock.yml`, and list each package with its version in
  `docs/standards.md` and the README. `dbt deps` installs them.
- **Alternatives:** commit the packages (works offline, but adds third-party code, a licence notice and noisy updates).
- **Consequence:** setup has one command that needs the network. In production the packages would come from an internal
  mirror or a prebuilt image. If a reviewer must run with no network at all, the decision is reversed.
- **Raised by:** the owner, who settled it: listing the packages with their versions is enough.

## D12. Column-level access control here; row access control is a warehouse feature
- **Context:** DuckDB cannot restrict which rows a user sees, and a service that fakes it would be easy to get wrong.
- **Decision:** control access by column, from the tags. A query on public columns needs no further check. Row access
  control is stated as out of scope and mapped to Snowflake row access policies, driven by the same tags and roles.
- **Alternatives:** filter rows in the service by role (looks like a control, but the database does not enforce it).
- **Consequence:** every allowed caller sees all rows of the columns they may read. This is listed in the known limits.
- **Raised by:** the owner.

## D13. Touching a sensitive column holds the query
- **Context:** the first rule for R6 let `sum`, `avg` and `count` on confidential columns run, and held only queries
  that exposed individual values. It needed about 60 lines of analysis and 35 tests, and was hard to explain.
- **Decision:** a query that touches any confidential or personal column, anywhere, is held for a second person.
  A query on public columns only runs. Nothing else about the column's use is examined.
- **Alternatives:** the aggregate exception (more precise, more code, more ways to be wrong); refusing outright
  (no analyst could ask about sales at all).
- **Consequence:** totals and revenue questions need approval, which is the point of the human step. The demo's allowed
  questions use public columns, such as counts by country or genre. The aggregate code and its tests were removed.
- **Raised by:** the owner ("keep simple"), who set the rule: do not touch sensitive fields, or a human decides.

## D14. Clear names, kept simple, with a `_masked` suffix on personal columns
- **Context:** analysts and the AI model read column names. `total` says little, and with hundreds of columns nobody
  can tell which are masked.
- **Decision:** keep the source name when it is clear (`customer_id`, `first_name`). Rename only what is cryptic
  (`total` becomes `total_amount`), a bare unit (`milliseconds` becomes `duration_milliseconds`) or ambiguous across
  tables (`name` becomes `track_name`). A personal column ends in `_masked`. The rename is a plain SQL alias in staging.
  The load rejects cryptic or vague names and a missing or misplaced `_masked`.
- **Alternatives:** prefix every column with its table (`customer_first_name`), tried first and rejected as
  over-engineering; keep every source name (cheap, but `total` and an unmarked email stay).
- **Consequence:** few renames, so lineage is easy to read. A reviewer sees `_masked` on every masked column.
- **Raised by:** the owner ("`account_name_masked` is a better name"), then ("`customer_id` is good enough, don't
  over-engineer").

## D15. Business and technical metadata live in dbt, and gate the load
- **Context:** text-to-SQL is only as good as the names and definitions it is given, and reviewers need lineage.
- **Decision:** each mart has a description, owner and steward. Each column has a plain-language definition and its
  `source_table` and `source_column`. All of it is in `schema.yml`, enforced by the load, shown by `dbt docs generate`,
  and carried in the bundle for the prompt.
- **Alternatives:** a separate catalogue tool (one more system); documentation only (it drifts).
- **Consequence:** adding a column means writing its definition. That is the point.
- **Raised by:** the owner ("foundation to use AI for text-to-SQL").

## D16. An optional second model reviews the first model's SQL, and can only tighten
- **Context:** in the live trial a model answered "total sales" with an invoice count. The rules allowed it, because it was
  a valid, public query. Nothing checked that it answered the question.
- **Decision:** an optional reviewer model (any OpenAI-compatible endpoint) reads the question, the SQL and the names, and
  says OK or REJECT. It runs only on an ALLOW. A REJECT, an error or an unclear answer holds the query (rule `REVIEW`).
- **Alternatives:** let the reviewer decide (a model would then control access; rejected); no reviewer (the wrong answer
  above gets through).
- **Consequence:** one more call and some false holds. Fail closed means a reviewer outage holds model-written answers.
- **Raised by:** the owner.

## D17. The guardrail reads the request, not only the SQL (R9)
- **Context:** "Remove all invoices" came back as ALLOW. The model declined in its own way by writing a no-op SELECT, which
  the rules rightly allowed. A guardrail that needs the model to behave is not a guardrail (owner).
- **Decision:** rule R9 in Cedar refuses a request that opens with an order to change data, before any model is called.
  Python supplies one fact (`asks_to_change_data`) from a fixed word list; Cedar decides. The model's `CANNOT_ANSWER` and
  the optional reviewer remain as further lines, and R1 and the read-only executor still stop any write.
- **Alternatives:** a model classifies intent (the thing we are guarding against); no check on words (what failed).
- **Consequence:** a word list is not complete and refuses some harmless questions that start with those words.
- **Raised by:** the owner.

## D18. R9 looks anywhere in the request, and R10 refuses a query that can never return a row
- **Context:** after D17 the owner said a denied request must not reach the model, and must not produce a harmless-looking
  SELECT. "Make the invoices disappear" got past a start-of-sentence check, and the model answered with `WHERE 1 = 0`.
- **Decision:** R9 now matches a change word anywhere (fails closed, with false refusals documented). R10 refuses any
  filter that is constant false, found by folding simple constants in the parsed query.
- **Alternatives:** leave it to the model (failed); a model judges intent (the thing under guard).
- **Consequence:** more false refusals; constant folding handles only simple cases, so a disguised no-op can still pass.

## D19. Every call to a model is its own governed decision, with the policy seed read first
- **Context:** the owner: AI governance means applying a control to each AI API call, and the policy seed exists to be
  read before the call. Until now only the SQL that came back was decided, and the call itself was not.
- **Decision:** before each call (generate, review) the service checks that the seed-derived catalogue holds the controls
  for the call rules, then asks Cedar (`call_llm`: R8, R9, R11). It writes one audit record per call, allowed or refused,
  with the controls from the seed. Personal data in what is sent (R11) stops the call.
- **Alternatives:** gate only the SQL (what failed to cover the call itself); log calls without deciding (no control).
- **Consequence:** one extra record per model call; R11 is a pattern list, so names and addresses are not recognised.

## D20. Snowflake is a planned second target, not part of this build
- **Context:** the owner asked for a step that connects to Snowflake and repeats the DuckDB work there.
- **Decision:** recorded as phase 6 in the plan, with checks. Not built in the three-hour window.
- **Why not now:** it needs an account and a key (B13 forbids that on the core path), nothing could be tested against a real
  warehouse in the time left, and an untested connector would weaken the claim that everything here is verified.
- **Why it is cheap later:** the models are plain dbt SQL with the standard layers; the rules and the approval flow do not
  touch the database; only masking, the executor and the SQL dialect change (`docs/standards.md` section 3).
- **Raised by:** the owner.

## D21. One rule set on logical names; the real schema only after the decision
**Decision:** Snowflake SQL is parsed as Snowflake and checked against `marts.<table>`; the rename to `GOVSQL_MARTS` happens in the
executor after the decision, behind a second check that refuses any table outside the marts.
**Why:** the SQL text differs by warehouse (case, schema names, date functions), but the policy must not. Keeping the rules on
logical names means one Cedar file and one test suite for both, and a mapping bug can only fail closed.
**Cost:** the executor now parses SQL too. **Not done:** a read-only Snowflake role; the live tests run only on a server with a login.
