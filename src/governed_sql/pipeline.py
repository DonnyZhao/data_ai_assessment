"""Load: run dbt, then publish a database holding only masked data, plus the policy bundle.

Fail closed: the old bundle is removed first, so a failed build leaves nothing that can be queried.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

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
    _publish(settings, json.loads((target / "manifest.json").read_text(encoding="utf-8")))


def _tags(manifest: dict[str, dict[str, dict[str, object]]]) -> dict[str, dict[str, dict[str, object]]]:
    views: dict[str, dict[str, dict[str, object]]] = {}
    for node in manifest["nodes"].values():
        if node.get("resource_type") != "model" or node.get("schema") != "masked":
            continue
        columns: dict[str, dict[str, object]] = {}
        for name, column in node["columns"].items():  # type: ignore[attr-defined]
            meta = column.get("config", {}).get("meta") or column.get("meta") or {}
            columns[name.lower()] = {"classification": meta.get("classification"),
                                     "entity_key": bool(meta.get("entity_key"))}
        views[f"masked.{node['name']}"] = columns
    return views


def _publish(settings: Settings, manifest: dict[str, dict[str, dict[str, object]]]) -> None:
    views = _tags(manifest)
    pending = settings.state_dir / "serving.tmp"
    pending.unlink(missing_ok=True)
    con = duckdb.connect(str(pending))
    try:
        # The alias must match the file name, because dbt views name their catalog.
        con.execute(f"attach '{str(settings.build_db).replace(chr(39), chr(39) * 2)}' as build (read_only)")
        con.execute("create schema masked")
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
