-- Intermediate: each invoice with its month and the customer's country. Unmasked, so never served.
select
    i.invoice_id,
    i.customer_id,
    {% if target.type == 'snowflake' %}to_char(i.invoice_date, 'YYYY-MM'){% else %}strftime(i.invoice_date, '%Y-%m'){% endif %} as sales_month,
    c.country as customer_country,  -- the invoice also has billing_country, so say which country this is
    i.total_amount
from {{ ref('stg_invoice') }} as i
inner join {{ ref('stg_customer') }} as c on i.customer_id = c.customer_id
