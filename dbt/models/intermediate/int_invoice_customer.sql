-- Intermediate: each invoice with its month and the customer's country. Unmasked, so never served.
select
    i.invoice_id,
    i.customer_id,
    strftime(i.invoice_date, '%Y-%m') as sales_month,
    c.country,
    i.total
from {{ ref('stg_invoice') }} as i
inner join {{ ref('stg_customer') }} as c on i.customer_id = c.customer_id
