-- Staging: one view per raw table. Source names are kept where they are clear. Nothing is masked. Never served.
select
    invoice_line_id,
    invoice_id,
    track_id,
    unit_price,
    quantity
from {{ ref('raw_invoice_line') }}
