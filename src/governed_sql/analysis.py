"""Turns untrusted SQL into the facts a policy decision needs. It reports; it does not decide.

Fail closed: `sql`, the only text that may be run, is set only when everything in it could be checked.
It is regenerated from the checked syntax tree, so DuckDB never parses the caller's own text.
"""
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

DIALECT = "duckdb"
DEFAULT_SCHEMA = "masked"
WRITES = (exp.DML, exp.DDL, exp.Drop, exp.Alter, exp.Command, exp.Into, exp.Copy, exp.Set, exp.Pragma, exp.Attach)
# Constructs that can read a column without naming it, so they cannot be checked.
OPAQUE = (exp.PositionalColumn, exp.Pivot, exp.TableColumn, exp.Columns, exp.Lambda, exp.Dot, exp.Placeholder,
          exp.Parameter)
SAFE_AGGREGATES = (exp.Sum, exp.Avg, exp.Count)
ARITHMETIC = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Paren, exp.Cast, exp.Neg)

Views = Mapping[str, Mapping[str, Mapping[str, Any]]]  # "masked.view" -> column -> tags


class AnalysisError(Exception):
    """The SQL could not be analysed at all."""


@dataclass(frozen=True)
class Analysis:
    statements: int
    read_only: bool
    tables: frozenset[str]  # schema.table, lower case; CTE names are not included
    functions: frozenset[str]
    columns: frozenset[str]  # schema.table.column; empty when `problem` is set
    row_level: bool  # confidential data at row level (spec 5.1)
    problem: str | None  # why the SQL could not be checked
    sql: str | None


def analyze(sql: str, views: Views) -> Analysis:
    try:
        return _analyze(sql, views)
    except AnalysisError:
        raise
    except Exception as error:  # any parser failure, including recursion limits, is a refusal
        raise AnalysisError(f"SQL could not be analysed: {type(error).__name__}") from error


def _analyze(sql: str, views: Views) -> Analysis:
    trees = [t for t in sqlglot.parse(sql, dialect=DIALECT) if t is not None and not isinstance(t, exp.Semicolon)]
    if not trees:
        raise AnalysisError("No SQL statement")

    read_only = all(isinstance(t, exp.Query) and t.find(*WRITES) is None for t in trees)
    tables = frozenset(name for t in trees for name in _tables(t))
    functions = {name for t in trees for name in _functions(t)}

    columns: frozenset[str] = frozenset()
    row_level = False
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
            tree = _qualify(trees[0], views)
            references = list(_references(tree, views))
            columns = frozenset(name for _, name in references)
            row_level = _row_level(references, views)
            functions |= set(_functions(tree))
            checked = tree.sql(DIALECT, comments=False)
        except Exception as error:
            columns, problem = frozenset(), f"columns could not be checked: {error}"

    return Analysis(len(trees), read_only, tables, frozenset(functions), columns, row_level, problem, checked)


def _tables(tree: exp.Expr) -> Iterator[str]:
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
        parts = [table.catalog, table.db or DEFAULT_SCHEMA, table.name]
        yield ".".join(p for p in parts if p).lower()


def _functions(tree: exp.Expr) -> Iterator[str]:
    for node in tree.find_all(exp.Func):
        if isinstance(node, exp.Connector):  # AND, OR and XOR are operators
            continue
        yield (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def _qualify(tree: exp.Expr, views: Views) -> exp.Expr:
    schema: dict[str, Any] = {}
    for view, names in views.items():
        db, table = view.split(".")
        schema.setdefault(db, {})[table] = {name: "unknown" for name in names}
    return qualify(tree.copy(), schema=schema, dialect=DIALECT, db=DEFAULT_SCHEMA, identify=False)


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


def _row_level(references: list[tuple[exp.Column, str]], views: Views) -> bool:
    tags = {}
    for column, name in references:
        view, short = name.rsplit(".", 1)
        tags[id(column)] = views[view][short]

    confidential = [c for c, _ in references if tags[id(c)].get("classification") == "confidential"]
    if not confidential:
        return False
    if any(not _inside_safe_aggregate(c) for c in confidential):
        return True
    identifying = (
        c for c, _ in references
        if tags[id(c)].get("entity_key") or tags[id(c)].get("classification") == "personal"
    )
    return any(not (_is_counted(c) or _is_join_key(c, tags)) for c in identifying)


def _inside_safe_aggregate(column: exp.Column) -> bool:
    node = column.parent
    while node is not None and not isinstance(node, SAFE_AGGREGATES):
        if not isinstance(node, ARITHMETIC):
            return False
        node = node.parent
    while node is not None and not isinstance(node, exp.Query):
        if isinstance(node, exp.Window):  # a window returns one value per row
            return False
        node = node.parent
    return column.find_ancestor(*SAFE_AGGREGATES) is not None


def _is_counted(column: exp.Column) -> bool:
    parent = column.parent
    if isinstance(parent, exp.Distinct):
        parent = parent.parent
    return isinstance(parent, exp.Count)


def _is_join_key(column: exp.Column, tags: Mapping[int, Mapping[str, Any]]) -> bool:
    """One side of `a.key = b.key` in a join condition."""
    equals = column.parent
    if not isinstance(equals, exp.EQ):
        return False
    other = equals.expression if equals.this is column else equals.this
    if not (isinstance(other, exp.Column) and other.name == column.name
            and tags.get(id(other), {}).get("entity_key") and tags[id(column)].get("entity_key")):
        return False
    node: exp.Expr = equals
    while isinstance(node.parent, exp.And | exp.Paren):
        node = node.parent
    return isinstance(node.parent, exp.Join)
