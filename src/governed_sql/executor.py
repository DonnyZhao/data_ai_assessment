"""Runs checked SQL on the served database, read only, with no file or network access and a time and row limit.

This is the second line of defence. The rules decide first; even a text that got past them cannot write, read a file
or run for long here. It opens only the served file, which holds masked marts and nothing else (spec section 4).
"""
import os
import threading
from dataclasses import dataclass
from typing import Any

import duckdb
import sqlglot
from sqlglot import exp

from governed_sql.analysis import table_nodes
from governed_sql.config import Settings

SCHEMA_PREFIX = "GOVSQL_"  # on Snowflake every schema this project owns starts with this (dbt macro schema_name.sql)


class ExecutionError(Exception):
    """The query was stopped or failed. The message never repeats data."""


@dataclass(frozen=True)
class Rows:
    columns: tuple[str, ...]
    rows: list[tuple[Any, ...]]
    truncated: bool  # more rows existed than the row limit allows


def to_warehouse_sql(sql: str, prefix: str = SCHEMA_PREFIX) -> str:
    """Maps the logical name `marts.<table>` to the real schema, after the decision and nowhere else.

    The rules reason about logical names, so one rule set serves every warehouse. Here, at the last step, a second check
    makes sure the statement is one query that reads only marts tables, then the schema is renamed.
    """
    try:
        trees = [t for t in sqlglot.parse(sql, dialect="snowflake") if t is not None]
    except Exception as error:
        raise ExecutionError("The query could not be read") from error
    if len(trees) != 1 or not isinstance(trees[0], exp.Query):
        raise ExecutionError("Only one read-only query can run")
    tree = trees[0]
    for table in table_nodes(tree):
        if table.catalog or (table.db or "marts").lower() != "marts":
            raise ExecutionError("Only the marts may be read")
        table.set("db", exp.to_identifier(f"{prefix}MARTS"))
    return tree.sql("snowflake", comments=False)


def run(settings: Settings, sql: str) -> Rows:
    if settings.warehouse == "snowflake":
        return _run_snowflake(settings, to_warehouse_sql(sql))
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


def _run_snowflake(settings: Settings, sql: str) -> Rows:
    try:
        import snowflake.connector
    except ImportError as error:
        raise ExecutionError("Snowflake is not installed: pip install -r requirements-snowflake.txt") from error
    try:
        con = snowflake.connector.connect(
            account=os.environ["SNOWFLAKE_ACCOUNT"], user=os.environ["SNOWFLAKE_USER_SVC"],
            private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], role=os.environ["SNOWFLAKE_ROLE"],
            warehouse=os.environ["SNOWFLAKE_WAREHOUSE"], database=os.environ["SNOWFLAKE_DATABASE"],
            login_timeout=settings.timeout_seconds * 3,
            session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": settings.timeout_seconds, "QUERY_TAG": "governed_sql"})
    except Exception as error:  # the message of a login error can hold account details, so only its type is kept
        raise ExecutionError(f"Snowflake could not be reached: {type(error).__name__}") from error
    try:
        cursor = con.cursor()
        cursor.execute(sql)
        columns = tuple(str(d[0]).lower() for d in cursor.description or [])
        rows = [tuple(r) for r in cursor.fetchmany(settings.row_limit + 1)]
        return Rows(columns, rows[:settings.row_limit], len(rows) > settings.row_limit)
    except Exception as error:
        raise ExecutionError(f"The query failed: {type(error).__name__}") from error
    finally:
        con.close()
