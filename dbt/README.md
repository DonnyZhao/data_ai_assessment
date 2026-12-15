# Data and pipeline

## Flow
```mermaid
flowchart LR
    S[seeds: CSV files] -- dbt seed --> R[(raw)]
    R -- dbt models: mask by tag, one transformation --> M[(masked)]
    M -- publish step --> V[(serving: masked data only)]
```

`python -m governed_sql.pipeline` runs all of it: `dbt build` first, then it publishes the result.

To run one step, work in this folder with the virtualenv active: `dbt seed`, `dbt run`, `dbt test`.

## The data
A sample of music-store sales from the public Chinook database (MIT, see `NOTICE.md`). The customers are fictitious.
No bank, customer or staff data is used. Customers stand in for customers, invoices for transactions.

| Table | Rows | Personal (masked) | Confidential (approval if row-level) |
|---|---|---|---|
| customer | 59 | name, email, phone, fax, address, postal code | |
| invoice | 412 | billing address and postal code | total |
| invoiceline | 2,240 | | unit price, quantity |
| sales (derived) | 412 | | total |
| track | 3,503 | | |
| genre | 25 | | |

`sales` is the one transformation: each invoice with its month and the customer's country.

## Folders
| Path | Holds |
|---|---|
| `seeds/raw_*.csv` | sample data, exported once by `scripts/export_seeds.py` |
| `seeds/ai_policy_reference.csv` | six controls exported from the owner's catalogue |
| `seeds/policy_controls.csv` | each rule with its outcome, reason and control id |
| `seeds/schema.yml` | a rule naming a missing control fails the build |
| `models/masked/schema.yml` | **column tags: the policy source** |
| `models/masked/*.sql` | one view per table |
| `macros/masked_select.sql` | masks from the tags; fails on an untagged column |
| `tests/row_counts.sql` | the loaded sample has the expected size |

## Tags
`classification` is `public`, `confidential`, or `personal` with `masking: redact` or `hash`. `entity_key: true` marks
a column that identifies a customer or sale. **Changing a tag changes who can see what, so review it as such.**

## Limits
A one-off load of a static sample: no schedule or incremental load. The links from rules to regulations in
`policy_controls.csv` are our interpretation; see `docs/policy-reference.md` for how well each fits.

A derived model such as `sales` must be tagged by hand. The build checks every column has a tag, not that the tag
matches its source.
