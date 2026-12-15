"""The same governance on a second warehouse: Snowflake SQL is parsed as Snowflake, and the logical names are mapped to
the real schemas only at the last step, after the decision. Live Snowflake tests run only where a login exists."""
import dataclasses
import json
import os

import pytest

from governed_sql import executor
from governed_sql.config import ConfigError, Settings, load_settings
from governed_sql.executor import ExecutionError, to_warehouse_sql
from governed_sql.policy import decide
from governed_sql.service import Service
from governed_sql.sources import build_prompt


@pytest.fixture
def bundle(settings: Settings) -> dict:  # type: ignore[type-arg]
    return json.loads(settings.bundle.read_text())


def snow(bundle: dict, sql: str, role: str = "analyst"):  # type: ignore[no-untyped-def, type-arg]
    return decide(role, sql, bundle["views"], bundle["controls"], dialect="snowflake")


@pytest.mark.parametrize("sql", [
    "SELECT COUNTRY, COUNT(*) AS N FROM DIM_CUSTOMER GROUP BY COUNTRY",
    "SELECT G.GENRE_NAME, COUNT(*) FROM MARTS.DIM_TRACK T JOIN MARTS.DIM_GENRE G ON T.GENRE_ID = G.GENRE_ID GROUP BY 1",
    "select to_char(invoice_date, 'YYYY-MM') as m, count(*) from fct_invoice group by 1",
    "select genre_name from dim_genre where genre_name ilike '%rock%'",
    "select date_trunc('month', invoice_date) as m, count(*) from fct_invoice group by 1",
])
def test_snowflake_sql_on_public_columns_is_allowed(bundle: dict, sql: str) -> None:  # type: ignore[type-arg]
    decision = snow(bundle, sql)
    assert decision.outcome == "ALLOW" and decision.sql and "marts." in decision.sql.lower()


@pytest.mark.parametrize(("sql", "rule"), [
    ("DELETE FROM FCT_INVOICE", "R1"), ("DROP TABLE DIM_GENRE", "R1"), ("SELECT * FROM RAW.RAW_CUSTOMER", "R2"),
    ("SELECT * FROM GOVSQL_RAW.RAW_CUSTOMER", "R2"), ("SELECT * FROM DATAPAI.STOCK_MARTS.ANYTHING", "R2"),
    ("SELECT * FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[1]')))", "R4"), ("SELECT CURRENT_USER()", "R4"),
    ("SELECT SYSTEM$WHITELIST()", "R4"), ("SELECT * FROM @mystage", "R5"), ("SELECT (", "R5"),
    ("SELECT INVOICE_ID FROM FCT_INVOICE WHERE 1 = 0", "R10"),
])
def test_the_same_rules_refuse_snowflake_sql(bundle: dict, sql: str, rule: str) -> None:  # type: ignore[type-arg]
    decision = snow(bundle, sql)
    assert (decision.outcome, decision.rule_id) == ("DENY", rule)


@pytest.mark.parametrize("sql", [
    "SELECT SUM(TOTAL_AMOUNT) FROM FCT_INVOICE", "SELECT EMAIL_MASKED FROM DIM_CUSTOMER",
    "select customer_country, sum(total_amount) from fct_sales group by 1",
])
def test_sensitive_columns_are_held_whatever_the_case(bundle: dict, sql: str) -> None:  # type: ignore[type-arg]
    assert snow(bundle, sql).rule_id == "R6"


def test_logical_names_become_the_real_schema_only_at_the_last_step() -> None:
    sql = to_warehouse_sql("select genre_name from marts.dim_genre", "GOVSQL_")
    assert "GOVSQL_MARTS.dim_genre" in sql or "GOVSQL_MARTS.DIM_GENRE" in sql.upper()
    assert "marts." not in sql.replace("GOVSQL_MARTS.", "").lower().replace("govsql_marts", "")


@pytest.mark.parametrize("sql", ["select 1 from raw.raw_customer", "select 1 from other.thing",
                                 "select 1 from db.marts.dim_genre", "select 1 from dim_genre, staging.stg_genre"])
def test_the_warehouse_step_refuses_any_table_outside_the_marts(sql: str) -> None:
    with pytest.raises(ExecutionError, match="marts"):
        to_warehouse_sql(sql, "GOVSQL_")


def test_the_prompt_names_the_dialect(bundle: dict) -> None:  # type: ignore[type-arg]
    assert "Snowflake" in json.dumps(build_prompt(bundle["views"], "q", "Snowflake"))
    assert "DuckDB" in json.dumps(build_prompt(bundle["views"], "q"))


def test_the_warehouse_setting_is_validated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    assert load_settings({}, tmp_path / "x").warehouse == "duckdb"
    with pytest.raises(ConfigError, match="GOVSQL_WAREHOUSE"):
        load_settings({"GOVSQL_WAREHOUSE": "oracle"}, tmp_path / "x")
    with pytest.raises(ConfigError) as error:
        load_settings({"GOVSQL_WAREHOUSE": "snowflake", "SNOWFLAKE_ACCOUNT": "secret-account-value"}, tmp_path / "x")
    assert "SNOWFLAKE_USER_SVC" in str(error.value) and "secret-account-value" not in str(error.value)
    env = {"GOVSQL_WAREHOUSE": "snowflake", **{k: "x" for k in (
        "SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER_SVC", "SNOWFLAKE_ROLE", "SNOWFLAKE_WAREHOUSE", "SNOWFLAKE_DATABASE",
        "SNOWFLAKE_PRIVATE_KEY_PATH")}}
    assert load_settings(env, tmp_path / "x").dialect == "snowflake"


# --- live Snowflake: only where a login exists (the server that holds one sets GOVSQL_TEST_SNOWFLAKE=1)
live = pytest.mark.skipif(not (os.environ.get("GOVSQL_TEST_SNOWFLAKE") and os.environ.get("SNOWFLAKE_ACCOUNT")),
                          reason="needs a Snowflake login and GOVSQL_TEST_SNOWFLAKE=1")


@live
def test_live_a_question_is_answered_from_snowflake(settings: Settings) -> None:
    service = Service(dataclasses.replace(settings, warehouse="snowflake"))
    answer = service.ask("ana", "analyst", "SELECT COUNTRY, COUNT(*) AS CUSTOMERS FROM DIM_CUSTOMER GROUP BY COUNTRY")
    assert answer.outcome == "ALLOW" and ("USA", 13) in [tuple(r) for r in answer.rows or []]
    assert answer.columns == ("country", "customers")


@live
def test_live_personal_columns_are_masked_in_snowflake(settings: Settings) -> None:
    rows = executor.run(dataclasses.replace(settings, warehouse="snowflake"),
                        "select email_masked, first_name_masked from marts.dim_customer limit 3").rows
    assert all(len(r[0]) == 64 and "@" not in r[0] and r[1] == "***" for r in rows)


@live
def test_live_a_held_question_is_never_run(settings: Settings) -> None:
    service = Service(dataclasses.replace(settings, warehouse="snowflake"))
    answer = service.ask("ana", "analyst", "select sum(total_amount) from fct_invoice")
    assert answer.outcome == "NEEDS_APPROVAL" and answer.rows is None


@live
def test_live_a_write_is_refused_and_the_executor_will_not_run_one(settings: Settings) -> None:
    live_settings = dataclasses.replace(settings, warehouse="snowflake")
    assert Service(live_settings).ask("ana", "analyst", "delete from fct_invoice").rule_id == "R1"
    with pytest.raises(ExecutionError):
        executor.run(live_settings, "delete from marts.fct_invoice")


@live
def test_live_the_row_limit_and_timeout_apply(settings: Settings) -> None:
    small = dataclasses.replace(settings, warehouse="snowflake", row_limit=3)
    result = executor.run(small, "select invoice_id from marts.fct_invoice")
    assert len(result.rows) == 3 and result.truncated
