"""The facts behind A3 (read only), A4 (base tables), A5 (file functions) and R6 (row level)."""
import json

import pytest

from governed_sql.analysis import Analysis, AnalysisError, analyze
from governed_sql.config import Settings


@pytest.fixture(scope="module")
def facts(built: Settings):  # type: ignore[no-untyped-def]
    views = json.loads(built.bundle.read_text(encoding="utf-8"))["views"]
    return lambda sql: analyze(sql, views)


@pytest.mark.parametrize("sql", [
    "delete from fct_invoice", "drop view dim_customer", "update fct_invoice set total = 0",
    "with gone as (delete from fct_invoice returning *) select * from gone", "select * into stolen from dim_customer",
    "copy dim_customer to 'out.csv'", "attach 'other.duckdb'", "set enable_external_access = true",
    "pragma database_list", "install httpfs",
])
def test_anything_but_a_query_is_not_read_only(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    result: Analysis = facts(sql)
    assert not result.read_only and result.sql is None


def test_two_statements_are_counted(facts) -> None:  # type: ignore[no-untyped-def]
    result = facts("select email from dim_customer; delete from fct_invoice")
    assert result.statements == 2 and result.sql is None


@pytest.mark.parametrize("sql", [
    "select * from raw.raw_customer", "select * from policy.policy_controls", "select * from information_schema.tables",
    "select * from '/etc/passwd'", "with dim_customer as (select * from raw.raw_customer) select * from dim_customer",
    "with secret as (select * from secret) select * from secret",
    "select email from dim_customer where email in (select email from raw.raw_customer)",
    "select email from build.marts.dim_customer",
])
def test_unreadable_tables_are_reported_wherever_they_hide(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    assert facts(sql).sql is None


@pytest.mark.parametrize(("sql", "function"), [
    ("select * from read_csv('/etc/passwd')", "read_csv"), ("select read_text('/etc/passwd')", "read_text"),
    ('select "read_text"(email) from dim_customer', "read_text"),
    ("select email.read_blob() from dim_customer", "read_blob"),
    ("select getenv('HOME')", "getenv"), ("select * from query('select 1')", "query"),
    ("select * replace (getenv('HOME') as email) from dim_customer", "getenv"),
])
def test_functions_are_reported_wherever_they_hide(  # type: ignore[no-untyped-def]
        facts, sql: str, function: str) -> None:
    assert function in facts(sql).functions


@pytest.mark.parametrize("sql", [
    "select nope from dim_customer", "select rowid from dim_customer", "select customer from dim_customer",
    "select columns('.*') from dim_customer", "select #9 from fct_invoice", "select x from dim_customer as c(x)",
    "select * from fct_invoice unpivot (v for k in (total))",
    "from fct_invoice pivot (sum(total) for customer_id in (1))",
    "select * from unnest([1]) u", "select 1 from dim_customer where 1 in raw_customer",
    "select * from (describe raw.raw_customer)", "select * from (show tables)",
])
def test_what_cannot_be_checked_has_no_runnable_sql(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    assert facts(sql).sql is None


@pytest.mark.parametrize("sql", ["", "-- nothing", "export database 'd'", "select (", "select " + "(" * 5000])
def test_unparsable_sql_is_refused(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(AnalysisError):
        facts(sql)


@pytest.mark.parametrize("sql", [
    "select invoice_id, total from fct_invoice", "select * from fct_invoice", "select max(total) from fct_invoice",
    "select list(total) from fct_invoice", "select count(*) from fct_invoice where total > 20",
    "select billing_country from fct_invoice order by total",
    "select sum(total) from fct_invoice where customer_id = 5",
    "select customer_id, sum(total) from fct_invoice group by customer_id",
    "select sum(total) over (order by invoice_date) from fct_invoice",
    "select sum(case when total > 20 then 1 else 0 end) from fct_invoice",
    "select sum(total) filter (where invoice_id = 1) from fct_invoice",
    "select sum(i.total) from fct_invoice i join dim_customer c on i.customer_id = c.customer_id where c.email = 'x'",
    "select sum(i.total) from fct_invoice i join dim_customer c on i.customer_id = c.customer_id and c.customer_id = 5",
    "select sum(t) from (select total as t from fct_invoice) s",
    "select sum(total * (customer_id = 5)::int) from fct_invoice", "select quantity from fct_invoice_line",
])
def test_row_level_confidential_use(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    result = facts(sql)
    assert result.problem is None and result.row_level


@pytest.mark.parametrize("sql", [
    "select billing_country, sum(total) as s from fct_invoice group by billing_country order by s desc",
    "select avg(total), count(total) from fct_invoice", "select sum(unit_price * quantity) from fct_invoice_line",
    "select c.country, sum(i.total) from fct_invoice i join dim_customer c on i.customer_id = c.customer_id "
    "group by c.country",
    "select count(distinct customer_id), sum(total) from fct_invoice",
    "select sales_month, sum(total) from fct_sales group by sales_month",
    "select customer_id, email from dim_customer", "select count(*) from fct_invoice where customer_id = 5",
])
def test_not_row_level(facts, sql: str) -> None:  # type: ignore[no-untyped-def]
    result = facts(sql)
    assert result.problem is None and not result.row_level
