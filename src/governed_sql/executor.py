"""Runs checked SQL on the served database, read only, with no file or network access and a time and row limit.

This is the second line of defence. The rules decide first; even a text that got past them cannot write, read a file
or run for long here. It opens only the served file, which holds masked marts and nothing else (spec section 4).
"""
import threading
from dataclasses import dataclass
from typing import Any

import duckdb

from governed_sql.config import Settings


class ExecutionError(Exception):
    """The query was stopped or failed. The message never repeats data."""


@dataclass(frozen=True)
class Rows:
    columns: tuple[str, ...]
    rows: list[tuple[Any, ...]]
    truncated: bool  # more rows existed than the row limit allows


def run(settings: Settings, sql: str) -> Rows:
    try:
        con = duckdb.connect(str(settings.serving_db), read_only=True, config={
            "enable_external_access": "false",
            "memory_limit": f"{settings.memory_limit_mb}MB",
        })
    except duckdb.Error as error:
        raise ExecutionError(f"The data could not be opened: {type(error).__name__}") from error
    timer = threading.Timer(settings.timeout_seconds, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(sql)
        columns = tuple(d[0] for d in cursor.description or [])
        rows = cursor.fetchmany(settings.row_limit)
        truncated = cursor.fetchone() is not None
        return Rows(columns, rows, truncated)
    except duckdb.InterruptException as error:
        raise ExecutionError(f"The query exceeded the time limit of {settings.timeout_seconds} seconds") from error
    except duckdb.Error as error:
        raise ExecutionError(f"The query failed: {type(error).__name__}") from error
    finally:
        timer.cancel()
        con.close()
