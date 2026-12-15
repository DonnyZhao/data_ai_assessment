# Data modelling standard

| | |
|---|---|
| Version | 1.2 |
| Applies to | everything under `dbt/` |
| Enforced by | `governed_sql.pipeline` (the load fails) and `tests/test_data.py` |
| Based on | dbt's published project-structure guidance, with one addition: the **masking** rule |

The standard exists so many engineers can add models without each one choosing their own names, layers or masking.
A rule that is only written down gets broken, so every rule marked **enforced** fails the build.

## 1. Layers

| Layer | Schema | Folder | Name starts with | Built from | Served to queries |
|---|---|---|---|---|---|
| raw | `raw` | `seeds/` | `raw_` | source files | no |
| staging | `staging` | `models/staging/` | `stg_` | raw only | no |
| intermediate | `intermediate` | `models/intermediate/` | `int_` | staging or intermediate | no |
| marts | `marts` | `models/marts/` | `dim_` or `fct_` | staging or intermediate | **yes, the only layer** |
| policy | `policy` | `seeds/` | none (reference data) | exported files | no |

```mermaid
flowchart LR
    R[raw_*] --> S[stg_*] --> I[int_*] --> M[dim_* / fct_*]
    S --> M
    M --> P[(serving database)]
```

## 2. Rules

| # | Rule | Why | Check |
|---|---|---|---|
| S1 | a model's folder, schema and prefix agree | one glance tells you the layer | enforced |
| S2 | staging reads raw only; one staging model per raw table; no joins, no masking | keeps staging a plain typed copy | enforced (reads), reviewed (shape) |
| S3 | intermediate reads staging or intermediate only | joins and derived columns live in one place | enforced |
| S4 | marts read staging or intermediate only, never raw | nothing skips the clean layers | enforced |
| S5 | nothing reads a later layer (no staging from marts) | the graph flows one way | enforced |
| S6 | **every marts column carries a `classification` tag; personal columns carry a `masking` tag** | the masking and the AI rules depend on the tags | enforced |
| S7 | marts models are built with `masked_select`, so masking is applied in one macro, not copied | one place to audit | reviewed |
| S8 | a primary key has `unique` and `not_null` tests | basic data trust | reviewed |
| S9 | `dim_` is a descriptive entity (customer, track); `fct_` is an event or measure (invoice, line, sale) | the same meaning across teams | reviewed |
| S10 | names are lower snake case, singular, no abbreviations the business does not use | readable by non-engineers | reviewed |
| S11 | a new model adds its rows to the folder's `schema.yml` with a description | documentation travels with the model | reviewed |
| S12 | every model has `unique` and `not_null` on its key; every marts model reconciles to its parent (row count, and sums of measures) | a layer must account for what it was built from | enforced by the tests that exist; adding them to a new model is reviewed |
| S13 | data quality is a dbt test in `schema.yml`, never a pytest assertion on data | one place, runs everywhere, ports to the warehouse | reviewed |
| S14 | packages are pinned in `dbt/packages.yml` and installed by `dbt deps`; prefer a package test to a new macro | less code to own | reviewed |

### Column names and metadata
Keep it simple: use the source's name when it is already clear. `customer_id` and `first_name` need no `customer_`
prefix inside the customer table.

| # | Rule | Check |
|---|---|---|
| N1 | lower case words joined by `_` | enforced |
| N2 | no cryptic abbreviations such as `amt`, `qty`, `cust`, `addr`, `num`; `id` is fine | enforced |
| N3 | no vague name on its own: `total`, `value`, `type`, `amount`; say what it is (`total_amount`) | enforced |
| N4 | rename only a cryptic name, a unit (`milliseconds` becomes `duration_milliseconds`), or a name that clashes when tables are joined (`name` becomes `track_name`, `genre_name`) | reviewed |
| N5 | a personal column ends in `_masked` (`email_masked`, `first_name_masked`) and no other column does | enforced |
| N6 | the rename happens once, in staging, as a plain SQL alias; raw tables keep the source's names | reviewed |
| M1 | every mart has a `description`, a `business_owner` and a `data_steward` | enforced |
| M2 | every mart column has a business definition in plain words (`description`) | enforced |
| M3 | every mart column names its `source_table` and `source_column`, the technical lineage | enforced |

Staging lists its columns, so a column added upstream is not exposed until someone stages, defines and tags it.

"Reviewed" means a human checks it in the pull request. The pull request checklist is in section 4.

## 3. Moving to Snowflake (or another warehouse)

The standard does not depend on DuckDB. Only these change:

| Item | Here (DuckDB) | Warehouse such as Snowflake |
|---|---|---|
| adapter | `dbt-duckdb` | `dbt-snowflake` |
| profile | `dbt/profiles.yml` with a file path | a profile per environment, credentials from the secret store |
| schemas | schemas inside one file | one database per environment, the same five schemas |
| masking | the `masked_select` macro | the same tags can drive native masking policies, which is the production target |
| row access | not applied; DuckDB has no row access control | row access policies by role, driven by the same tags |
| serving | a copied, masked-only database | a role that can read `marts` only, never `raw`, `staging` or `intermediate` |
| seeds | sample CSV files | loaded by the ingestion tool; `raw_` tables are not seeds |

Model SQL stays ANSI where possible. DuckDB-only functions (such as `strftime`) are the first thing to review in a
port, and the `sales_month` column in `int_invoice_customer` is the one example today.

### Packages
| Package | Version installed | Use | State |
|---|---|---|---|
| `dbt-labs/dbt_utils` | 1.4.2 | `unique_combination_of_columns` | installed |
| `metaplane/dbt_expectations` | 0.10.10 | range, regex, row count, column count, distinct count, aggregation checks | installed (the `calogica` original is deprecated) |
| `godatadriven/dbt_date` | 0.21.0 | needed by `dbt_expectations`; not used directly | installed with it |
| `elementary` | run and test monitoring in production | next step, not installed |
| `audit_helper` | compare a relation before and after a change | next step, not installed |
| `dbt_project_evaluator` | checks the project against dbt best practice | next step, not installed |

The packages are **not committed**. `dbt/packages.yml` gives the allowed range and `dbt/package-lock.yml` the exact
versions above, and `dbt deps` installs them. In production they would come from an internal mirror of approved
versions, or a prebuilt image, because a build there cannot download from the public internet.

The `expect_*` tests in `dbt/tests/generic/` are local copies that need no download. Where the package has the same
test, call it with the `dbt_expectations.` prefix and delete the local one.

## 4. Pull request checklist for a new model

- [ ] it sits in the right folder and starts with the right prefix
- [ ] it reads only the layer below it
- [ ] a marts model uses `masked_select` and every column is tagged
- [ ] its keys have `unique` and `not_null` tests, and it reconciles to its parent
- [ ] the folder's `schema.yml` has a description for it
- [ ] `./verify.sh` passes

## 5. Changing the standard
Change this file in its own pull request and bump the version. If a rule becomes **enforced**, add the test in the
same change. Record why in `evidence/decisions.md` when the change is a trade-off.
