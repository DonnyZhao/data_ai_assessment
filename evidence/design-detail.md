# Design detail

## Components
| Component | Owns | Must not | Where |
|---|---|---|---|
| dbt project | load, masking, tags, data tests, control catalogue | decide about queries | `dbt/` |
| pipeline | run dbt, publish the masked-only database and policy bundle | publish an untagged column | `pipeline.py` |
| analysis | facts about the SQL, and the checked SQL | decide | `analysis.py` |
| policy | decision and rule id | parse or run SQL | `rules.cedar`, `policy.py` |
| executor | run checked SQL read only, with limits | accept unchecked text | `executor.py` |
| records | audit chain, approvals | store result rows | `store.py` |
| service | the one entry point | hold rules of its own | `service.py` |

## Trust boundaries
| Input | Trust | Protection |
|---|---|---|
| SQL from AI or a person | none | analysis then policy; the checked form is what runs |
| user and role | self-declared | none: there is no authentication |
| dbt tags and rules | trusted | git review; the build rejects missing tags |
| the serving database | | holds no raw data, opened read only, external access off |

Changing a tag changes access, so it needs the data owner's review.

## CI/CD and promotion to a cloud enterprise environment
**Built:** GitHub Actions runs `make setup` and `make verify` on pushes to `main` and on pull requests, with
read-only permission and no secrets. Nothing is deployed.

**Proposed, not built:**

| Stage | What runs | Gate |
|---|---|---|
| pull request | lint, types, tests, hostile cases, dbt build, secret and dependency scans | code owner; data owner for tags and rules |
| build | one container image and a versioned policy bundle | image scan, bill of materials, signature |
| development | deploy by pipeline against a non-production warehouse | one allowed, one refused, one approval query |
| test | the same image, masked or synthetic data | acceptance and security tests, access review |
| production | the same image; only configuration differs | change approval by another person; rollback ready |

| Local | Cloud |
|---|---|
| DuckDB | warehouse with its own roles, masking policies and a read-only query role |
| typed role | single sign-on |
| SQLite records | protected append-only storage, owned by another team |
| environment variables | secrets manager and managed configuration |
| log file | central logging and alerts |

Roll back the image and policy bundle together. The analysis parses the DuckDB dialect, so another warehouse needs
its dialect, function list and hostile cases redone.

## Gap to production
Real authentication, database-enforced permissions, keyed tokenisation, minimum group sizes, protected audit
storage, monitoring, and evaluation of the model under model risk review.
