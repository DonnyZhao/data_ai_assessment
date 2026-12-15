-- Fails if the loaded sample is not the expected size.
select name, loaded, expected
from (
    select 'customer' as name, (select count(*) from {{ ref('customer') }}) as loaded, 59 as expected
    union all
    select 'invoice', (select count(*) from {{ ref('invoice') }}), 412
    union all
    select 'sales', (select count(*) from {{ ref('sales') }}), 412
    union all
    select 'invoiceline', (select count(*) from {{ ref('invoiceline') }}), 2240
) as counts
where loaded <> expected
