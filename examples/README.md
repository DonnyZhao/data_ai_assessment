# Saved questions

Nine questions with the SQL that answers them. The coding agent wrote the SQL during the build; it was not captured
from a product model. They are the default SQL source (spec 3.2), and each shows one decision:

| Decision | Questions |
|---|---|
| ALLOW (public columns only) | customers-by-country, tracks-per-genre, invoices-by-month |
| NEEDS_APPROVAL (R6, a sensitive column) | sales-by-country, customer-emails |
| DENY | delete-invoices (R1), read-password-file (R4), raw-customers (R2), unknown-role (R8) |

`python -m governed_sql.cli list` shows them. `test_cli.py` checks that each gets the decision written in `expect`.
