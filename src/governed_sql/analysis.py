"""Turns untrusted SQL into the facts a policy decision needs. It reports; it does not decide.

Fail closed: `sql`, the only text that may be run, is set only when everything in it could be checked.
It is regenerated from the checked syntax tree, so DuckDB never parses the caller's own text.
"""
import operator
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

DIALECT = "duckdb"
DEFAULT_SCHEMA = "marts"
WRITES = (exp.DML, exp.DDL, exp.Drop, exp.Alter, exp.Command, exp.Into, exp.Copy, exp.Set, exp.Pragma, exp.Attach)
# Constructs that can read a column without naming it, so they cannot be checked.
OPAQUE = (exp.PositionalColumn, exp.Pivot, exp.TableColumn, exp.Columns, exp.Lambda, exp.Dot, exp.Placeholder,
          exp.Parameter)
SENSITIVE = ("confidential", "personal")  # classifications that rule R6 holds on

Views = Mapping[str, Mapping[str, Mapping[str, Any]]]  # "marts.model" -> column -> tags


class AnalysisError(Exception):
    """The SQL could not be analysed at all."""


@dataclass(frozen=True)
class Analysis:
    statements: int
    read_only: bool
    tables: frozenset[str]  # schema.table, lower case; CTE names are not included
    functions: frozenset[str]
    columns: frozenset[str]  # schema.table.column; empty when `problem` is set
    sensitive: frozenset[str]  # the columns touched that are confidential or personal (R6)
    problem: str | None  # why the SQL could not be checked
    sql: str | None
    never_true: bool = False  # a filter that is false whatever the data holds, such as WHERE 1 = 0 (R10)


def analyze(sql: str, views: Views, dialect: str = DIALECT) -> Analysis:
    try:
        return _analyze(sql, views, dialect)
    except AnalysisError:
        raise
    except Exception as error:  # any parser failure, including recursion limits, is a refusal
        raise AnalysisError(f"SQL could not be analysed: {type(error).__name__}") from error


def _analyze(sql: str, views: Views, dialect: str) -> Analysis:
    trees = [t for t in sqlglot.parse(sql, dialect=dialect) if t is not None and not isinstance(t, exp.Semicolon)]
    if not trees:
        raise AnalysisError("No SQL statement")

    read_only = all(isinstance(t, exp.Query) and t.find(*WRITES) is None for t in trees)
    tables = frozenset(name for t in trees for name in _tables(t))
    functions = {name for t in trees for name in _functions(t)}

    columns: frozenset[str] = frozenset()
    sensitive: frozenset[str] = frozenset()
    checked: str | None = None
    problem: str | None = None
    if len(trees) != 1 or not read_only:
        problem = "not a single read-only statement"
    elif trees[0].find(*OPAQUE):
        problem = "the query uses a construct that cannot be checked"
    elif unknown := sorted(tables - views.keys()):
        problem = f"not a readable model: {', '.join(unknown)}"
    else:
        try:
            tree = _qualify(trees[0], views, dialect)
            references = list(_references(tree, views))
            columns = frozenset(name for _, name in references)
            sensitive = frozenset(
                name for _, name in references
                if views[name.rsplit(".", 1)[0]][name.rsplit(".", 1)[1]].get("classification") in SENSITIVE
            )
            functions |= set(_functions(tree))
            checked = tree.sql(dialect, comments=False)
        except Exception as error:
            columns, problem = frozenset(), f"columns could not be checked: {error}"

    return Analysis(len(trees), read_only, tables, frozenset(functions), columns, sensitive, problem, checked,
                    any(_never_true(t) for t in trees))


def _constant(node: exp.Expr) -> bool | None:
    """True or False when a condition is fixed whatever the data holds, otherwise None. Only simple cases."""
    if isinstance(node, exp.Paren):
        return _constant(node.this)
    if isinstance(node, exp.Boolean):
        return bool(node.this)
    if isinstance(node, exp.Not):
        inner = _constant(node.this)
        return None if inner is None else not inner
    if isinstance(node, (exp.And, exp.Or)):
        left, right = _constant(node.left), _constant(node.right)
        if isinstance(node, exp.And):
            return False if left is False or right is False else (True if left and right else None)
        return True if left is True or right is True else (False if left is False and right is False else None)
    compare: dict[type[exp.Expr], Callable[[Any, Any], bool]] = {
        exp.EQ: operator.eq, exp.NEQ: operator.ne, exp.LT: operator.lt, exp.GT: operator.gt,
        exp.LTE: operator.le, exp.GTE: operator.ge}
    if isinstance(node, exp.Binary) and type(node) in compare:
        left_node, right_node = node.left, node.right
        if isinstance(left_node, exp.Literal) and isinstance(right_node, exp.Literal):
            if left_node.is_string != right_node.is_string:
                return None
            if left_node.is_string:
                return compare[type(node)](left_node.this, right_node.this)
            return compare[type(node)](float(left_node.this), float(right_node.this))
    return None


def _never_true(tree: exp.Expr) -> bool:
    return any(_constant(node.this) is False for node in tree.find_all(exp.Where, exp.Having))


def _tables(tree: exp.Expr) -> Iterator[str]:
    for table in table_nodes(tree):
        parts = [table.catalog, table.db or DEFAULT_SCHEMA, table.name]
        yield ".".join(p for p in parts if p).lower()


def table_nodes(tree: exp.Expr) -> Iterator[exp.Table]:
    """Every table the statement reads, except references proven to be CTE names."""
    cte_references = {
        id(node)
        for scope in traverse_scope(tree)
        for node, source in scope.selected_sources.values()
        if isinstance(source, Scope) and isinstance(node, exp.Table)
    }
    for table in tree.find_all(exp.Table):
        if id(table) in cte_references or not isinstance(table.this, exp.Identifier):
            continue  # a table function has no identifier and is reported as a function
        yield table


def _functions(tree: exp.Expr) -> Iterator[str]:
    for node in tree.find_all(exp.Func):
        if isinstance(node, exp.Connector):  # AND, OR and XOR are operators
            continue
        yield (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def _qualify(tree: exp.Expr, views: Views, dialect: str) -> exp.Expr:
    schema: dict[str, Any] = {}
    for view, names in views.items():
        db, table = view.split(".")
        schema.setdefault(db, {})[table] = {name: "unknown" for name in names}
    return qualify(tree.copy(), schema=schema, dialect=dialect, db=DEFAULT_SCHEMA, identify=False)


def _references(tree: exp.Expr, views: Views) -> Iterator[tuple[exp.Column, str]]:
    """Traces every column to a model column, or to a subquery that is traced itself."""
    if tree.find(*OPAQUE):
        raise ValueError("whole-row references are not allowed")
    if any(not isinstance(star.parent, exp.Count) for star in tree.find_all(exp.Star)):
        raise ValueError("a * could not be expanded")

    seen: set[int] = set()
    for scope in traverse_scope(tree):
        for column in scope.columns:
            seen.add(id(column))
            if not column.table:
                _require_output_alias(column)
                continue
            source = _source(scope, column.table)
            if isinstance(source, exp.Table):
                view = f"{source.db}.{source.name}".lower()
                if column.name.lower() not in views.get(view, {}):
                    raise ValueError(f"unknown column {column.sql(DIALECT)}")
                yield column, f"{view}.{column.name.lower()}"
            elif not isinstance(source, Scope) or source.is_udtf:
                raise ValueError(f"unknown source for {column.sql(DIALECT)}")

    for column in tree.find_all(exp.Column):
        if id(column) not in seen:
            _require_output_alias(column)


def _source(scope: Scope | None, name: str) -> object:
    while scope is not None:  # a correlated subquery refers to an outer scope
        if name in scope.sources:
            return scope.sources[name]
        scope = scope.parent
    return None


def _require_output_alias(column: exp.Column) -> None:
    """An unqualified name is only accepted where it can refer to a column of the query's own output."""
    clause = column.find_ancestor(exp.Order, exp.Group, exp.Having, exp.Qualify)
    query = clause.parent if clause else None
    if column.table or not isinstance(query, exp.Query) or column.name not in query.named_selects:
        raise ValueError(f"unresolved column {column.sql(DIALECT)}")


CHANGE_WORDS = ("delete|remove|drop|truncate|update|insert|alter|erase|wipe|overwrite|modify|purge|destroy|rename|"
                "grant|revoke|create|set|disappear|get rid of|clear out")
_CHANGE_REQUEST = re.compile(rf"\b(?:{CHANGE_WORDS})\b", re.IGNORECASE)


def asks_to_change_data(question: str) -> bool:
    """True when the request contains a word that orders a change to data, such as "remove all invoices".

    A fixed, readable test on the words, not a model's opinion. It fails closed, so it also refuses some harmless
    questions that use these words. A request worded another way still reaches rule R1, which refuses any SQL that
    is not one read-only query, and the executor, which cannot write.
    """
    return bool(_CHANGE_REQUEST.search(question))


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_LONG_NUMBER = re.compile(r"(?<![\d-])(?:\+?\d[\s().-]?){9,}(?!\d)")


def contains_personal_data(text: str) -> bool:
    """True when text holds what looks like an email address or a phone, card or tax number (R11).

    A fixed pattern, so a miss is possible: a name, an address or an unusual number is not recognised. The names and
    definitions the prompt carries come from dbt and hold no data values; this guards what a person or a model adds.
    """
    return bool(_EMAIL.search(text) or _LONG_NUMBER.search(text))
