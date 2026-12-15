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
