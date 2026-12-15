# Decisions

## D1. dbt metadata is the policy source
Data owners change access by editing a tag. Rejected: a separate policy file (drifts from the models). A tag edit is
an access change and is reviewed as one.

## D2. DuckDB for data, SQLite for records, rules in git
The audit log needs small writes from more than one process, out of reach of data queries. Rejected: DuckDB only
(write locking, records beside data); rules in SQLite (no review or history). Cost: a second file.

## D3. Queries see a database that holds only masked data
Rejected: relying on the table rule over the build database, where one analysis bug exposes raw data. Cost: a publish
step, and data is as fresh as the last build.

## D4. Cedar decides; Python only collects facts
Rules are readable without reading the parser. Rejected: conditions in Python; a separate policy server.

## D5. Run SQL regenerated from the checked syntax tree
The checker and DuckDB never read different text. Cost: column headings can change and some syntax is lost. Approval
hashes the checked SQL and records both.
