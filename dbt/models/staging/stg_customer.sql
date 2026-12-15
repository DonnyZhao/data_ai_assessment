-- Staging: one view per raw table. Source names are kept where they are clear. Nothing is masked. Never served.
select
    customer_id,
    first_name,
    last_name,
    company,
    address,
    city,
    state,
    country,
    postal_code,
    phone,
    fax,
    email,
    support_rep_id
from {{ ref('raw_customer') }}
