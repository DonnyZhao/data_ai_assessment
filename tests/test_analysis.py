"""The facts behind A3 (read only), A4 (base tables), A5 (file functions) and R6 (sensitive columns)."""
import json

import pytest

from governed_sql.analysis import Analysis, AnalysisError, analyze
from governed_sql.config import Settings


@pytest.fixture(scope="module")
def facts(built: Settings):  # type: ignore[no-untyped-def]
    views = json.loads(built.bundle.read_text(encoding="utf-8"))["views"]
    return lambda sql: analyze(sql, views)


@pytest.mark.parametrize("sql", [
    "delete from fct_invoice", "drop view dim_customer", "update fct_invoice set total_amount = 0",
    "with gone as (delete from fct_invoice returning *) select * from gone", "select * into stolen from dim_customer",
    "copy dim_customer to 'out.csv'", "attach 'other.duckdb'", "set enable_external_access = true",
    "pragma database_list", "install httpfs",
])
def test_anything_but_a_query_is_not_read_only(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    result: Analysis = facts(sql)
    assert not result.read_only and result.sql is None


def test_two_statements_are_counted(facts) -> None:  # type: ignore[no-untyped-def]
    result = facts("select email_masked from dim_customer; delete from fct_invoice")
    assert result.statements == 2 and result.sql is None


@pytest.mark.parametrize("sql", [
    "select * from raw.raw_customer", "select * from policy.policy_controls", "select * from information_schema.tables",
    "select * from '/etc/passwd'", "with dim_customer as (select * from raw.raw_customer) select * from dim_customer",
    "with secret as (select * from secret) select * from secret",
    "select email_masked from dim_customer where email_masked in (select email_masked from raw.raw_customer)",
    "select email_masked from build.marts.dim_customer",
])
def test_unreadable_tables_are_reported_wherever_they_hide(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    assert facts(sql).sql is None


@pytest.mark.parametrize(("sql", "function"), [
    ("select * from read_csv('/etc/passwd')", "read_csv"), ("select read_text('/etc/passwd')", "read_text"),
    ('select "read_text"(email_masked) from dim_customer', "read_text"),
    ("select email_masked.read_blob() from dim_customer", "read_blob"),
    ("select getenv('HOME')", "getenv"), ("select * from query('select 1')", "query"),
    ("select * replace (getenv('HOME') as email_masked) from dim_customer", "getenv"),
])
def test_functions_are_reported_wherever_they_hide(  # type: ignore[no-untyped-def]
        facts, sql: str, function: str) -> None:
    assert function in facts(sql).functions


@pytest.mark.parametrize("sql", [
    "select nope from dim_customer", "select rowid from dim_customer", "select customer from dim_customer",
    "select columns('.*') from dim_customer", "select #9 from fct_invoice", "select x from dim_customer as c(x)",
    "select * from fct_invoice unpivot (v for k in (total_amount))",
    "from fct_invoice pivot (sum(total_amount) for customer_id in (1))",
    "select * from unnest([1]) u", "select 1 from dim_customer where 1 in raw_customer",
    "select * from (describe raw.raw_customer)", "select * from (show tables)",
])
def test_what_cannot_be_checked_has_no_runnable_sql(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    assert facts(sql).sql is None


@pytest.mark.parametrize("sql", ["", "-- nothing", "export database 'd'", "select (", "select " + "(" * 5000])
def test_unparsable_sql_is_refused(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(AnalysisError):
        facts(sql)


@pytest.mark.parametrize(("sql", "sensitive"), [
    ("select sum(total_amount) from fct_invoice", {"marts.fct_invoice.total_amount"}),
    ("select invoice_id, total_amount from fct_invoice", {"marts.fct_invoice.total_amount"}),
    ("select max(total_amount) from fct_invoice where customer_id = 5", {"marts.fct_invoice.total_amount"}),
    ("select billing_country from fct_invoice order by total_amount", {"marts.fct_invoice.total_amount"}),
    ("select count(total_amount) from fct_invoice", {"marts.fct_invoice.total_amount"}),
    ("select sum(t) from (select total_amount as t from fct_invoice) s", {"marts.fct_invoice.total_amount"}),
    ("select email_masked from dim_customer", {"marts.dim_customer.email_masked"}),
    ("select country from dim_customer where first_name_masked = 'x'", {"marts.dim_customer.first_name_masked"}),
    ("select sum(i.total_amount) from fct_invoice i join dim_customer c on i.customer_id = c.customer_id",
     {"marts.fct_invoice.total_amount"}),
    ("select * from dim_genre", set()),
    ("select quantity from fct_invoice_line", {"marts.fct_invoice_line.quantity"}),
    ("with x as (select total_amount from fct_invoice) select count(*) from x", {"marts.fct_invoice.total_amount"}),
])
def test_touching_a_sensitive_column_is_reported(facts, sql: str, sensitive: set[str]) -> None:  # type: ignore[no-untyped-def]
    """R6: any use of a confidential or personal column, in any clause, is a fact the rules can hold on."""
    result = facts(sql)
    assert result.problem is None and set(result.sensitive) == sensitive


def test_select_star_touches_every_sensitive_column(facts) -> None:  # type: ignore[no-untyped-def]
    result = facts("select * from fct_invoice")
    assert {"marts.fct_invoice.total_amount", "marts.fct_invoice.billing_address_masked"} <= set(result.sensitive)


@pytest.mark.parametrize("sql", [
    "select billing_country, count(*) from fct_invoice group by billing_country",
    "select count(*) from fct_invoice where customer_id = 5",
    "select count(distinct customer_id) from fct_invoice",
    "select sales_month, customer_country from fct_sales",
    "select t.track_name, g.genre_name from dim_track t join dim_genre g on t.genre_id = g.genre_id",
    "select city, country from dim_customer order by country",
])
def test_public_columns_only_touch_nothing_sensitive(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    result = facts(sql)
    assert result.problem is None and not result.sensitive
