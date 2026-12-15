"""The audit log: one record per decision, each carrying the hash of the one before it.

Editing, inserting or deleting a record in the middle breaks the chain and `verify` says where. It cannot show that
records were cut from the end (spec section 10). Result rows are never stored. A record that cannot be written is an
error, so the caller must not return rows (spec section 8).
"""
import hashlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64
COLUMNS = ("id", "at", "event", "user", "role", "question_id", "submitted_sql", "checked_sql", "sql_hash", "decision",
           "rule_id", "control_id", "approver", "row_count", "previous_hash")
READ_ALL = "select " + ", ".join(f'"{c}"' for c in COLUMNS) + ", record_hash from audit order by id"  # noqa: S608
SCHEMA = """
create table if not exists audit (
    id integer primary key,
    at text not null,
    event text not null,
    "user" text not null,
    role text not null,
    question_id text,
    submitted_sql text,
    checked_sql text,
    sql_hash text,
    decision text not null,
    rule_id text not null,
    control_id text,
    approver text,
    row_count integer,
    previous_hash text not null,
    record_hash text not null
)
"""


class AuditError(Exception):
    """A record could not be written or read."""


@dataclass(frozen=True)
class Verification:
    ok: bool
    records: int
    first_bad_id: int | None = None
    problem: str = ""


def _hash(values: tuple[Any, ...]) -> str:
    return hashlib.sha256(json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path: Path, clock: Callable[[], str] | None = None) -> None:
        self.path = path
        self._clock = clock or (lambda: datetime.now(UTC).isoformat())
        try:
            with self._connect() as con:
                con.execute(SCHEMA)
        except sqlite3.Error as error:
            raise AuditError(f"The audit log could not be opened: {error}") from error

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5, isolation_level=None)

    def record(self, *, event: str, user: str, role: str, question_id: str | None, submitted_sql: str | None,
               checked_sql: str | None, decision: str, rule_id: str, control_id: str | None,
               approver: str | None = None, row_count: int | None = None) -> int:
        """Append one record and return its id. Raises AuditError when it cannot be written."""
        sql_hash = hashlib.sha256(checked_sql.encode("utf-8")).hexdigest() if checked_sql else None
        con = self._connect()
        try:
            con.execute("begin immediate")  # one writer at a time, so the chain cannot fork
            last = con.execute("select id, record_hash from audit order by id desc limit 1").fetchone()
            record_id, previous = (last[0] + 1, last[1]) if last else (1, GENESIS)
            values = (record_id, self._clock(), event, user, role, question_id, submitted_sql, checked_sql, sql_hash,
                      decision, rule_id, control_id, approver, row_count, previous)
            con.execute("insert into audit values (" + ", ".join("?" * 16) + ")", (*values, _hash(values)))  # noqa: S608
            con.execute("commit")
            return record_id
        except sqlite3.Error as error:
            raise AuditError(f"The audit record could not be written: {error}") from error
        finally:
            con.close()

    def verify(self) -> Verification:
        """Recompute every hash and every link. Reports the first record that does not match."""
        con = self._connect()
        try:
            rows = con.execute(READ_ALL).fetchall()
        except sqlite3.Error as error:
            raise AuditError(f"The audit log could not be read: {error}") from error
        finally:
            con.close()
        previous = GENESIS
        for row in rows:
            values, stored = tuple(row[:-1]), row[-1]
            if _hash(values) != stored:
                return Verification(False, len(rows), values[0], "the record was changed")
            if values[-1] != previous:
                return Verification(False, len(rows), values[0], "a record before it is missing or changed")
            previous = stored
        return Verification(True, len(rows))
