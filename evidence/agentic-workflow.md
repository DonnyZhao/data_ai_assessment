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

- During the build: a human is involved for suspected queries only; the policy reference comes from the owner's own catalogue.

## Corrections during the build
- `make setup` failed on the first run: it used the system `python3` (too old for the pinned packages). The Makefile now prefers 3.12 and checks the version.
- The agent planned to leave the README until the last phase and ran on without a review stop. The owner asked why and for room to review. READMEs are now written with each phase, and each phase ends with a stop.
- Documents carried into this repository had been compressed and lost traceability, change control and limitations. The owner said, for the third time, that they are what a bank reviewer assesses. Spec, plan, design detail and decisions were rewritten before any further code.
- Told not to keep asking, the agent tried to build every remaining phase in one go. The owner asked why. The agent now does one reviewable piece at a time, without permission questions.
- The agent chose `make` without asking. The owner does not use it, so it was replaced by plain `dbt` and Python commands and `verify.sh`.
- An edit script stopped partway and the agent committed and reported the change as done. The owner's documents were incomplete for one commit; the agent checked the commit and finished the edits in the next.
- Phase 1 was built with a flat `masked` schema and no staging, intermediate or fact and dimension naming. The owner
  asked after accepting phase 1, and the gap was real: it did not follow dbt's common structure, which the bank's
  engineers would expect. Fixed as step 1.9 with a written standard (`docs/standards.md`) and a build check, so the
  convention cannot drift. The agent should have raised the naming question before phase 1 was offered for acceptance.
- The agent wrote its own test macros instead of using the dbt-expectations package, to avoid a download. The owner
  said to keep them and install the package too, taking the package list from the `dbt-demo` project. The agent found
  that `calogica/dbt_expectations` is deprecated and pinned the `metaplane` fork. One new test (missing packages) passed
  before any code was written, because dbt already refuses to run without them; it stays as a regression test.
- The agent built a fine-grained R6 (aggregates allowed, individual values held) with about 60 lines of analysis and 35
  tests, and advised against the owner's simpler rule because it would hold every revenue question. The owner decided:
  "don't allow them touch sensitive field, or trigger a human-in-the-loop", then "keep simple". The agent removed the
  aggregate code and tests and replaced them with one fact, the sensitive columns a query touches (decision D13). The
  advice was about cost, not correctness, and the owner's call stands.
- The agent first generated the renamed dbt files with a Python script. The owner said to use dbt for renaming, not
  Python. The agent discarded the script and wrote the staging SQL and the YAML directly, as a dbt developer would. The
  owner also raised naming and metadata as the foundation for text-to-SQL, which the agent had not considered when it
  kept the source's column names in phase 1 (steps 1.11 and 1.12).
- The agent renamed every column with its table prefix and spelled `id` out as `identifier`, then the owner said
  `customer_id` and `first_name` are good enough and not to over-engineer. The agent reverted to the source names and kept
  only the renames that remove a real problem. The owner's first message asked for clear names, and the agent read it
  more strictly than meant. Cost: about an hour of the three-hour window.
- A metadata test removed the first `business_owner: Product Management`, which belongs to `dim_track`, while the test
  expected the error for `dim_genre`. The rule was right and the test's guess was wrong; the test now expects the rule's
  message without naming which of the two models was hit.
- The first prompt told the model to avoid confidential columns. For "total sales by country" it answered with an invoice
  count instead, a wrong answer that was allowed. The prompt now lets the model use any column and leaves the decision to
  the rules, so the question is held for a person. Found only by trying a live model.
- The function list for R4 had no `strftime` or `date_part`, so a plain "invoices per month" question was refused.
  Three date functions were added with a test. The list was the agent's proposal and the owner has not confirmed it.
- The owner's Google key for the reviewer was rejected with `CONSUMER_SUSPENDED` (the Google project is suspended). The
  reviewer code was proved live against the other endpoint instead, and the Gemini lines were left commented in
  `.env.local` until a working key is supplied. Gemini itself was not tested.
- The first CI run, after the first push, failed on import order in `tests/test_store.py`. Locally `ruff` saw `governed_sql`
  as an installed third-party package, and in CI it is first-party, so the two disagreed. `./verify.sh` had passed locally
  for every commit. The fix pins `governed_sql` as first-party in `pyproject.toml`. Found only because CI ran on a clean
  machine, which is why the push mattered.
- The second CI run failed a test of mine: it checked that the one letter `k` (the test key) was not in a settings
  printout, which passes or fails by chance depending on the folder path. The test now uses a distinctive key value.
- The owner clicked Ask in the Streamlit page and nothing happened. A click straight after typing commits the text box
  first, and the button press can be lost; there was also no sign that a slow model call was running. The page now uses a
  form (Enter or the button submits) and shows a spinner. The automated page tests had not caught it because they set the
  text without a real browser; it was confirmed fixed by typing and clicking in a browser.
- The owner typed "remove all invoice" in the page and saw ALLOW. The model had refused in its own way by writing a
  harmless `SELECT ... WHERE 1 = 0`, and the rules rightly allowed that query, so the page showed an ALLOW for a request
  to delete data. Nothing was changed, but the answer was misleading: the rules check the SQL, not the intent. The model
  is now told to reply `CANNOT_ANSWER: <reason>` instead of inventing a query; that is shown as a refusal (rule `SOURCE`)
  and written to the audit log. This depends on the model following the instruction; the optional reviewer is the second
  line, and a request to write data still cannot succeed because rule R1 and the read-only executor stand behind it.
- The previous fix made the guardrail depend on the model replying `CANNOT_ANSWER`. The owner said the guardrail has to
  work, meaning it must not need the model's cooperation. The agent added rule R9, which reads the words of the request
  in Cedar before any model is called. The earlier "model declines" tests had to move to a request R9 cannot see.
- The agent governed the SQL a model returned but not the call to the model. The owner said each AI API call needs its
  control and that the policy seed is read first. The gate was added with the catalogue check before every call. The
  agent also recorded allowed calls under one fixed rule's control, which the owner's point showed to be wrong: the call
  is governed by several rules, so the record now lists the seed's controls for all of them.
- Building phase 3, a hand-edit script failed on a wrong argument count and left the files untouched; a second one failed
  on a stale assumption. Both were caught because the tests had been written first and failed for the right reason. A
  lifecycle test also expected the audit trail without the refused second release it deliberately provokes.
- The approvals panel in the page first listed only pending requests, so once an approver approved, the requester could
  not select the request to release it. The page test passed anyway because the selection stayed in session state. The
  test now checks the approved request is still listed; the list includes pending and approved, not expired ones.
- On the first Snowflake `dbt run` six mart models failed: Snowflake reports column names in upper case, the tags are lower
  case, and the masking macro called them untagged. The fix compares in lower case. A second trap: the shell set
  `DBT_PROFILE`, so dbt looked for the owner's own profile instead of this project's; the profile is now named explicitly.
- The Snowflake rules test (written first) failed on `to_char`: Snowflake's date formatter was not in the function allowlist, so a
  valid month question was refused. Added it, as `time_to_str` was added for DuckDB. Also: the shared env file sets `DBT_PROFILE`,
  which made the test fixture's dbt run look for the owner's profile; the live run unsets the `DBT_*` variables.
