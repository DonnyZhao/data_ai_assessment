-- Staging: one view per raw table. Source names are kept where they are clear. Nothing is masked. Never served.
select
    invoice_id,
    customer_id,
    invoice_date,
    billing_address,
    billing_city,
    billing_state,
    billing_country,
    billing_postal_code,
    total as total_amount  -- "total" alone does not say what is totalled
from {{ ref('raw_invoice') }}
