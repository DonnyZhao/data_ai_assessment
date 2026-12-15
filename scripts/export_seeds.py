"""One-off: export the sales tables of the public Chinook SQLite release to dbt seed CSVs.

Usage: python scripts/export_seeds.py path/to/Chinook.sqlite
The CSVs are committed, so reviewers never need to run this.
"""
import csv
import re
import sqlite3
import sys
from pathlib import Path

TABLES = {
    "Customer": "CustomerId FirstName LastName Company Address City State Country PostalCode Phone Fax Email "
    "SupportRepId",
    "Invoice": "InvoiceId CustomerId InvoiceDate BillingAddress BillingCity BillingState BillingCountry "
    "BillingPostalCode Total",
    "InvoiceLine": "InvoiceLineId InvoiceId TrackId UnitPrice Quantity",
    "Track": "TrackId Name GenreId Composer Milliseconds UnitPrice",
    "Genre": "GenreId Name",
}


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def main(source: str) -> None:
    con = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    out = Path(__file__).resolve().parents[1] / "dbt" / "seeds"
    for table, columns in TABLES.items():
        names = columns.split()
        rows = con.execute(f"select {', '.join(names)} from {table} order by 1").fetchall()  # noqa: S608
        with open(out / f"raw_{table.lower()}.csv", "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow([snake(n) for n in names])
            writer.writerows(rows)
        print(table, len(rows))


if __name__ == "__main__":
    main(sys.argv[1])
