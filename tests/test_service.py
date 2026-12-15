"""The one entry point: A1 (answered), A3-A5 (refused), A6 (held), A8 (recorded), A15 (audit unreachable), limits."""
import dataclasses
import sqlite3
import time
from pathlib import Path

import duckdb
import pytest

from governed_sql import executor
from governed_sql.config import Settings
from governed_sql.executor import ExecutionError
from governed_sql.service import Service, ServiceError
from governed_sql.store import AuditError, Store

COUNT_BY_COUNTRY = "select country, count(*) as customers from dim_customer group by country order by country"


@pytest.fixture
def service(settings: Settings) -> Service:
    return Service(settings)


def audit_rows(settings: Settings) -> list[tuple]:  # type: ignore[type-arg]
    return sqlite3.connect(settings.records_db).execute(
        "select decision, rule_id, row_count, submitted_sql, checked_sql from audit order by id").fetchall()


def test_a_public_question_is_answered_and_recorded(service: Service, settings: Settings) -> None:
    """A1, A17: no human step."""
    answer = service.ask("ana", "analyst", COUNT_BY_COUNTRY)
    assert (answer.outcome, answer.rule_id) == ("ALLOW", "R7")
    assert answer.columns == ("country", "customers") and len(answer.rows) > 5
    assert answer.control_id and answer.question_id
    [(decision, rule, count, submitted, checked)] = audit_rows(settings)
    assert (decision, rule, count, submitted) == ("ALLOW", "R7", len(answer.rows), COUNT_BY_COUNTRY)
    assert checked and Store(settings.records_db).verify().ok


def test_the_checked_text_runs_and_both_texts_are_recorded(service: Service, settings: Settings) -> None:
    sql = "SELECT   genre_name FROM dim_genre /* a comment */ ORDER BY genre_name"
    answer = service.ask("ana", "analyst", sql)
    assert answer.outcome == "ALLOW" and answer.rows[0] == ("Alternative",)
    [(_, _, _, submitted, checked)] = audit_rows(settings)
    assert submitted == sql and checked != sql and "comment" not in checked


@pytest.mark.parametrize(("sql", "rule"), [
    ("delete from fct_invoice", "R1"), ("select * from raw.raw_customer", "R2"),
    ("select * from audit", "R2"), ("select * from records.audit", "R2"), ("select * from main.audit", "R2"),
    ("select read_csv('/etc/passwd')", "R4"), ("select (", "R5"),
])
def test_a_refusal_returns_no_rows_and_is_recorded(service: Service, settings: Settings, sql: str, rule: str) -> None:
    """A3-A5, A8, A15."""
    answer = service.ask("mal", "analyst", sql)
    assert (answer.outcome, answer.rule_id) == ("DENY", rule)
    assert answer.rows is None and answer.reason
    assert [(r[0], r[1]) for r in audit_rows(settings)] == [("DENY", rule)]


def test_a_sensitive_question_is_held_with_no_rows(service: Service, settings: Settings) -> None:
    """A6: the request is recorded; releasing it is phase 3."""
    answer = service.ask("ana", "analyst", "select sum(total_amount) from fct_invoice")
    assert (answer.outcome, answer.rule_id) == ("NEEDS_APPROVAL", "R6")
    assert answer.rows is None
    assert audit_rows(settings)[0][:2] == ("NEEDS_APPROVAL", "R6")


def test_only_masked_values_reach_the_executor(settings: Settings) -> None:
    """A2: the served database holds only masked data."""
    rows = executor.run(settings, "select email_masked, first_name_masked from marts.dim_customer limit 3").rows
    assert all(len(r[0]) == 64 and "@" not in r[0] and r[1] == "***" for r in rows)


def test_the_row_limit_is_applied(settings: Settings) -> None:
    small = dataclasses.replace(settings, row_limit=5)
    answer = Service(small).ask("ana", "analyst", "select track_name from dim_track")
    assert answer.outcome == "ALLOW" and len(answer.rows or []) == 5 and answer.truncated


def test_a_long_query_is_stopped_with_no_partial_rows(settings: Settings) -> None:
    quick = dataclasses.replace(settings, timeout_seconds=1)
    started = time.monotonic()
    with pytest.raises(ExecutionError, match="time limit"):
        executor.run(quick, "select count(*) from range(1000000000000)")
    assert time.monotonic() - started < 10


@pytest.mark.parametrize("sql", [
    "select * from read_csv('/etc/passwd')", "create table x (a int)", "attach 'x.duckdb' as x",
    "copy marts.dim_genre to '/tmp/out.csv'", "select * from read_text('/etc/passwd')",
])
def test_the_executor_alone_cannot_write_or_reach_files(settings: Settings, sql: str) -> None:
    """Defence in depth: even if a bad text got past the rules, the connection itself refuses."""
    with pytest.raises(ExecutionError):
        executor.run(settings, sql)


def test_the_served_database_holds_no_audit_or_policy_data(settings: Settings) -> None:
    """A15: queries open only the served file; the audit log is a different file."""
    con = duckdb.connect(str(settings.serving_db), read_only=True)
    assert {r[0] for r in con.execute("select distinct table_schema from information_schema.tables").fetchall()} == {
        "marts"}
    assert settings.records_db != settings.serving_db


def test_when_the_audit_record_cannot_be_written_no_rows_are_returned(service: Service, settings: Settings) -> None:
    service.ask("ana", "analyst", COUNT_BY_COUNTRY)
    settings.records_db.chmod(0o400)
    with pytest.raises(AuditError):
        service.ask("ana", "analyst", COUNT_BY_COUNTRY)


def test_a_missing_database_says_how_to_build_it(tmp_path: Path) -> None:
    with pytest.raises(ServiceError, match=r"python -m governed_sql\.pipeline"):
        Service(Settings(state_dir=tmp_path))


def test_an_executor_failure_is_recorded_as_failed(service: Service, settings: Settings) -> None:
    answer = service.ask("ana", "analyst", "select cast(genre_name as int) from dim_genre")
    assert answer.outcome == "FAILED" and answer.rows is None
    assert audit_rows(settings)[0][:2] == ("FAILED", "R7")
