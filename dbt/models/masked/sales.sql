-- The one transformation: each sale with its month and the customer's country.
select
    i.invoice_id,
    i.customer_id,
    strftime(i.invoice_date, '%Y-%m') as sales_month,
    c.country,
    i.total
from {{ ref('invoice') }} as i
inner join {{ ref('customer') }} as c on i.customer_id = c.customer_id
