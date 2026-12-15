-- Staging: one view per raw table, same columns, nothing masked. Never served to queries.
select * from {{ ref('raw_invoice_line') }}
