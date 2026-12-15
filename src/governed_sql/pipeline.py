"""Load: run dbt, then publish a database holding only masked data, plus the policy bundle.

Fail closed: the old bundle is removed first, so a failed build leaves nothing that can be queried.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import duckdb

from governed_sql.config import ROOT, ConfigError, Settings, load_settings

CLASSIFICATIONS = {"public", "personal", "confidential"}


class BuildError(Exception):
    pass


def build(settings: Settings, project: Path = ROOT / "dbt") -> None:
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    for stale in (settings.bundle, settings.serving_db, settings.build_db):
        stale.unlink(missing_ok=True)
    target = settings.state_dir / "dbt-target"
    command = [str(Path(sys.executable).parent / "dbt"), "build", "--project-dir", str(project),
               "--profiles-dir", str(project), "--target-path", str(target),
               "--log-path", str(settings.state_dir / "dbt-logs")]
    env = {**os.environ, "GOVSQL_BUILD_DB": str(settings.build_db)}
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)  # noqa: S603
    if result.returncode != 0:
        raise BuildError(result.stdout + result.stderr)
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    _check_standards(manifest)
    _check_column_names(settings.build_db)
    _publish(settings, manifest)


CRYPTIC = {"amt", "qty", "num", "nbr", "cust", "addr", "tel", "dt", "ts", "cd", "desc", "pct", "tot", "flg"}
VAGUE = {"total", "value", "data", "type", "amount", "number", "code"}  # alone, they do not say what they are
LAYERS = {  # schema -> (allowed name prefixes, article and label, schemas it may read)
    "staging": (("stg_",), "a staging", "raw seeds", {"raw"}),
    "intermediate": (("int_",), "an intermediate", "staging or intermediate", {"staging", "intermediate"}),
    "marts": (("dim_", "fct_"), "a marts", "staging or intermediate", {"staging", "intermediate"}),
}


def _check_standards(manifest: dict[str, dict[str, dict[str, Any]]]) -> None:
    """The naming and layering standard in docs/standards.md. Breaking it fails the load."""
    nodes = manifest["nodes"]
    problems: list[str] = []
    for node in nodes.values():
        kind, schema, name = node["resource_type"], node["schema"], node["name"]
        if kind == "seed" and schema == "raw" and not name.startswith("raw_"):
            problems.append(f"raw.{name}: a raw seed must start with raw_")
        if kind != "model":
            continue
        if schema not in LAYERS:
            problems.append(f"{schema}.{name}: a model must live in staging, intermediate or marts")
            continue
        prefixes, label, reads, allowed = LAYERS[schema]
        if not name.startswith(prefixes):
            problems.append(f"{schema}.{name}: {label} model must start with {' or '.join(prefixes)}")
        if f"/{schema}/" not in "/" + node["original_file_path"].replace("\\", "/"):
            problems.append(f"{schema}.{name}: the folder and the schema must match")
        for parent_id in node["depends_on"]["nodes"]:
            parent = nodes.get(parent_id)
            if parent is not None and parent["schema"] not in allowed:
                problems.append(f"{name}: {label} model may only read {reads} (it reads {parent['name']})")
    if problems:
        raise BuildError("Naming and layering standard broken: " + "; ".join(sorted(set(problems))))
    _check_metadata(nodes)


def _check_metadata(nodes: dict[str, dict[str, Any]]) -> None:
    """Every mart has a description, an owner and a steward; every column a definition and its source."""
    problems: list[str] = []
    for node in nodes.values():
        if node["resource_type"] != "model" or node["schema"] != "marts":
            continue
        name = node["name"]
        meta = node.get("config", {}).get("meta") or node.get("meta") or {}
        if not node.get("description"):
            problems.append(f"{name}: needs a description")
        for key in ("business_owner", "data_steward"):
            if not meta.get(key):
                problems.append(f"{name}: needs a {key}")
        for column_name, column in node["columns"].items():
            column_meta = column.get("config", {}).get("meta") or column.get("meta") or {}
            if not column.get("description"):
                problems.append(f"{name}.{column_name}: needs a business definition")
            if not (column_meta.get("source_table") and column_meta.get("source_column")):
                problems.append(f"{name}.{column_name}: needs a source_table and source_column")
    if problems:
        raise BuildError("Metadata standard broken: " + "; ".join(sorted(problems)))


def _check_column_names(build_db: Path) -> None:
    """Readable names: lower case words joined by underscores, no cryptic abbreviations, nothing vague."""
    con = duckdb.connect(str(build_db), read_only=True)
    try:
        rows = con.execute(
            "select table_schema, table_name, column_name from information_schema.columns "
            "where table_schema in ('staging', 'intermediate', 'marts')").fetchall()
    finally:
        con.close()
    problems = []
    for schema, table, column in rows:
        if not re.fullmatch(r"[a-z][a-z0-9]*(_[a-z0-9]+)*", column):
            problems.append(f"{schema}.{table}.{column}: use lower case words joined by _")
        elif CRYPTIC & set(column.split("_")):
            problems.append(f"{schema}.{table}.{column}: spell the word out, it is an abbreviation")
        elif column in VAGUE:
            problems.append(f"{schema}.{table}.{column}: say what it is, for example total_amount")
    if problems:
        raise BuildError("Column naming standard broken: " + "; ".join(sorted(problems)))


def _tags(manifest: dict[str, dict[str, dict[str, object]]]) -> dict[str, dict[str, dict[str, object]]]:
    views: dict[str, dict[str, dict[str, object]]] = {}
    for node in manifest["nodes"].values():
        if node.get("resource_type") != "model" or node.get("schema") != "marts":
            continue
        columns: dict[str, dict[str, object]] = {}
        for name, column in node["columns"].items():  # type: ignore[attr-defined]
            meta = column.get("config", {}).get("meta") or column.get("meta") or {}
            columns[name.lower()] = {"classification": meta.get("classification"),
                                     "entity_key": bool(meta.get("entity_key")),
                                     "description": column.get("description", "")}
        views[f"marts.{node['name']}"] = columns
    return views


def _publish(settings: Settings, manifest: dict[str, dict[str, dict[str, object]]]) -> None:
    views = _tags(manifest)
    pending = settings.state_dir / "serving.tmp"
    pending.unlink(missing_ok=True)
    con = duckdb.connect(str(pending))
    try:
        # The alias must match the file name, because dbt views name their catalog.
        con.execute(f"attach '{str(settings.build_db).replace(chr(39), chr(39) * 2)}' as build (read_only)")
        con.execute("create schema marts")
        for view, columns in views.items():
            con.execute(f"create table {view} as select * from build.{view}")  # noqa: S608 - model names from dbt
            actual = {row[0].lower() for row in con.execute(f"describe {view}").fetchall()}
            untagged = sorted(
                name for name in actual
                if columns.get(name, {}).get("classification") not in CLASSIFICATIONS
            )
            if untagged or actual != set(columns):
                wrong = untagged or sorted(actual ^ set(columns))
                raise BuildError(f"Untagged or mismatched columns in {view}: {wrong}")
        cursor = con.execute(
            "select p.*, r.framework_code, r.framework_name, r.control_name, r.source_url "
            "from build.policy.policy_controls as p "
            "join build.policy.ai_policy_reference as r using (control_id) order by p.rule_id"
        )
        names = [d[0] for d in cursor.description or []]
        controls = {row[0]: dict(zip(names, row, strict=True)) for row in cursor.fetchall()}
    finally:
        con.close()
    pending.replace(settings.serving_db)
    bundle = settings.state_dir / "bundle.tmp"
    bundle.write_text(json.dumps({"views": views, "controls": controls}, indent=1), encoding="utf-8")
    bundle.replace(settings.bundle)


def main() -> int:
    try:
        settings = load_settings()
        build(settings)
    except (ConfigError, BuildError) as error:
        print(f"Build failed:\n{error}", file=sys.stderr)
        return 1
    print(f"Loaded. Masked data: {settings.serving_db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
