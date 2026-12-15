"""A8: an edited audit record is detected. Also: nothing but the decision trail is stored, and a write failure is loud."""
import hashlib
import sqlite3
from pathlib import Path

import pytest

from governed_sql.store import AuditError, Store

NOW = "2026-12-15T08:00:00+00:00"


def add(store: Store, n: int = 1, **overrides) -> None:  # type: ignore[no-untyped-def]
    for i in range(n):
        fields = {"event": "decision", "user": "ana", "role": "analyst", "question_id": f"q{i}",
                  "submitted_sql": "select 1", "checked_sql": "select 1", "decision": "ALLOW", "rule_id": "R7",
                  "control_id": "CPS230.CONTROLS-AI", "approver": None, "row_count": 3, **overrides}
        store.record(**fields)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "records.sqlite", clock=lambda: NOW)


def tamper(path: Path, statement: str, *args) -> None:  # type: ignore[no-untyped-def]
    with sqlite3.connect(path) as con:
        con.execute(statement, args)


def test_an_empty_log_is_valid(store: Store) -> None:
    result = store.verify()
    assert result.ok and result.records == 0


def test_records_are_chained_and_persist(store: Store, tmp_path: Path) -> None:
    add(store, 3)
    rows = sqlite3.connect(tmp_path / "records.sqlite").execute(
        "select id, previous_hash, record_hash from audit order by id").fetchall()
    assert rows[0][1] == "0" * 64
    assert rows[1][1] == rows[0][2] and rows[2][1] == rows[1][2]
    reopened = Store(tmp_path / "records.sqlite", clock=lambda: NOW)
    assert reopened.verify().ok and reopened.verify().records == 3
    add(reopened)
    assert reopened.verify().records == 4 and reopened.verify().ok


@pytest.mark.parametrize(("column", "value"), [
    ("decision", "ALLOW"), ("user", "mallory"), ("row_count", 999), ("submitted_sql", "select 2"),
    ("rule_id", "R1"), ("approver", "bob"), ("at", "2020-01-01T00:00:00+00:00"),
])
def test_an_edited_record_is_detected(store: Store, tmp_path: Path, column: str, value: object) -> None:
    """A8."""
    add(store, 3, decision="DENY", approver=None)
    tamper(tmp_path / "records.sqlite", f'update audit set "{column}" = ? where id = 2', value)
    result = store.verify()
    assert not result.ok and result.first_bad_id == 2


def test_a_deleted_record_is_detected(store: Store, tmp_path: Path) -> None:
    add(store, 4)
    tamper(tmp_path / "records.sqlite", "delete from audit where id = 2")
    result = store.verify()
    assert not result.ok and result.first_bad_id == 3


def test_a_forged_record_is_detected(store: Store, tmp_path: Path) -> None:
    add(store, 2)
    tamper(tmp_path / "records.sqlite",
           "insert into audit (id, at, event, user, role, decision, rule_id, previous_hash, record_hash) "
           "values (3, ?, 'decision', 'x', 'analyst', 'ALLOW', 'R7', ?, ?)", NOW, "f" * 64, "e" * 64)
    assert not store.verify().ok


def test_a_record_cut_from_the_end_is_not_detected_and_that_is_stated(store: Store, tmp_path: Path) -> None:
    """The documented limit (spec section 10): the chain proves what is there, not that the last record is missing."""
    add(store, 3)
    tamper(tmp_path / "records.sqlite", "delete from audit where id = 3")
    assert store.verify().ok


def test_the_checked_sql_is_hashed(store: Store, tmp_path: Path) -> None:
    add(store, checked_sql="select 1 from t")
    add(store, checked_sql=None, decision="DENY", rule_id="R1")
    rows = sqlite3.connect(tmp_path / "records.sqlite").execute("select sql_hash from audit order by id").fetchall()
    assert rows[0][0] == hashlib.sha256(b"select 1 from t").hexdigest() and rows[1][0] is None


def test_odd_text_is_stored_verbatim_and_never_runs(store: Store, tmp_path: Path) -> None:
    nasty = "select '); drop table audit; --"
    add(store, submitted_sql=nasty)
    assert sqlite3.connect(tmp_path / "records.sqlite").execute("select submitted_sql from audit").fetchone() == (nasty,)
    assert store.verify().ok


def test_result_rows_are_not_stored(store: Store, tmp_path: Path) -> None:
    columns = {row[1] for row in sqlite3.connect(tmp_path / "records.sqlite").execute("pragma table_info(audit)")}
    assert columns == {"id", "at", "event", "user", "role", "question_id", "submitted_sql", "checked_sql", "sql_hash",
                       "decision", "rule_id", "control_id", "approver", "row_count", "previous_hash", "record_hash"}


def test_a_failed_write_is_an_error_and_not_silent(tmp_path: Path) -> None:
    """The service returns no rows when the audit record cannot be written (spec section 8)."""
    store = Store(tmp_path / "records.sqlite", clock=lambda: NOW)
    (tmp_path / "records.sqlite").chmod(0o400)
    broken = Store(tmp_path / "records.sqlite", clock=lambda: NOW)
    with pytest.raises(AuditError):
        add(broken)
    assert store.verify().ok
