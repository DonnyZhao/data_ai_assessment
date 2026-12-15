# Data and pipeline

## Flow
```mermaid
flowchart LR
    S[seeds: CSV files] -- dbt seed --> R[(raw)]
    R -- dbt --> S[staging stg_]
    S --> I[intermediate int_]
    S --> M[(marts dim_ fct_, masked by tag)]
    I --> M
    M -- publish step --> V[(serving: marts only)]
```

Layers and names follow [docs/standards.md](../docs/standards.md); breaking them fails the load.

`python -m governed_sql.pipeline` runs all of it: `dbt build` first, then it publishes the result.

To run one step, work in this folder with the virtualenv active: `dbt deps` (once), `dbt seed`, `dbt run`, `dbt test`.
Data quality checks are dbt tests, listed in `docs/spec.md` section 4.1.

## The data
A sample of music-store sales from the public Chinook database (MIT, see `NOTICE.md`). The customers are fictitious.
No bank, customer or staff data is used. Customers stand in for customers, invoices for transactions.

| Table | Rows | Personal (masked; approval if used) | Confidential (approval if used) |
|---|---|---|---|
| dim_customer | 59 | `first_name_masked`, `last_name_masked`, `email_masked`, phone, fax, address, postal code (all `_masked`) | |
| fct_invoice | 412 | `billing_address_masked`, `billing_postal_code_masked` | `total_amount` |
| fct_invoice_line | 2,240 | | `unit_price`, `quantity` |
| fct_sales (derived) | 412 | | `total_amount` |
| dim_track | 3,503 | | |
| dim_genre | 25 | | |

`int_invoice_customer` is the one transformation: each invoice with its month and the customer's country. `fct_sales`
is that, masked. Each raw table has a `raw_` seed and a `stg_` staging view.

## Folders
| Path | Holds |
|---|---|
| `seeds/raw_*.csv` | sample data, exported once by `scripts/export_seeds.py` |
| `seeds/ai_policy_reference.csv` | six controls exported from the owner's catalogue |
| `seeds/policy_controls.csv` | each rule with its outcome, reason and control id |
| `seeds/schema.yml` | a rule naming a missing control fails the build |
| `models/staging/` | `stg_*`: one typed view per raw table, never served |
| `models/intermediate/` | `int_*`: joins and derived columns, never served |
| `models/marts/schema.yml` | **column tags: the policy source** |
| `models/marts/*.sql` | `dim_*` and `fct_*`: masked, the only layer served |
| `macros/masked_select.sql` | masks from the tags; fails on an untagged column |
| `tests/generic/expectations.sql` | our own `expect_*` data-quality tests; need no download |
| `packages.yml`, `package-lock.yml` | pinned packages (`dbt_utils`, `dbt_expectations`), installed by `dbt deps` |

## Tags
`classification` is `public`, `confidential`, or `personal` with `masking: redact` or `hash`. `entity_key: true` marks
a column that identifies a customer or sale. **Changing a tag changes who can see what, so review it as such.**

## Limits
A one-off load of a static sample: no schedule or incremental load. The links from rules to regulations in
`policy_controls.csv` are our interpretation; see `docs/policy-reference.md` for how well each fits.

A derived model such as `sales` must be tagged by hand. The build checks every column has a tag, not that the tag
matches its source.
