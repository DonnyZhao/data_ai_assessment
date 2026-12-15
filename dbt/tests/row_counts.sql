-- Fails if the loaded sample is not the expected size.
select name, loaded, expected
from (
    select 'dim_customer' as name, (select count(*) from {{ ref('dim_customer') }}) as loaded, 59 as expected
    union all
    select 'fct_invoice', (select count(*) from {{ ref('fct_invoice') }}), 412
    union all
    select 'fct_sales', (select count(*) from {{ ref('fct_sales') }}), 412
    union all
    select 'fct_invoice_line', (select count(*) from {{ ref('fct_invoice_line') }}), 2240
) as counts
where loaded <> expected
