"""Load stage: A2 (masking), A9 (untagged column fails), and no raw data in what is served (A4)."""
import csv
import json
import shutil
from pathlib import Path

import duckdb
import pytest

from governed_sql.config import Settings
from governed_sql.pipeline import BuildError, build


def test_personal_data_is_masked(built: Settings) -> None:
    con = duckdb.connect(str(built.serving_db), read_only=True)
    assert con.execute("select count(*) from marts.dim_customer").fetchone() == (59,)
    assert con.execute("select count(*) from marts.dim_customer where email like '%@%'").fetchone() == (0,)
    assert con.execute("select distinct first_name, last_name from marts.dim_customer").fetchall() == [("***", "***")]
    assert con.execute("select count(*) from marts.fct_invoice where billing_address <> '***'").fetchone() == (0,)


def test_served_database_holds_only_masked_data(built: Settings) -> None:
    con = duckdb.connect(str(built.serving_db), read_only=True)
    schemas = con.execute("select distinct table_schema from information_schema.tables").fetchall()
    assert schemas == [("marts",)]


def break_seed(project: Path) -> None:
    seed = project / "seeds" / "raw_genre.csv"
    header, *rows = seed.read_text(encoding="utf-8").splitlines()
    seed.write_text("\n".join([f"{header},secret", *(f"{r},x" for r in rows)]) + "\n", encoding="utf-8")


def break_tag(project: Path) -> None:
    schema = project / "models" / "marts" / "schema.yml"
    text = schema.read_text(encoding="utf-8")
    old = "{name: email, config: {meta: {classification: personal, masking: hash}}"
    assert old in text
    schema.write_text(text.replace(old, "{name: email", 1), encoding="utf-8")


def break_derived_model(project: Path) -> None:
    model = project / "models" / "intermediate" / "int_invoice_customer.sql"
    model.write_text(model.read_text(encoding="utf-8").replace("i.total\n", "i.total,\n    1 as surprise\n"),
                     encoding="utf-8")


@pytest.mark.parametrize(("break_it", "message"), [
    (break_seed, "Untagged column: dim_genre.secret"),
    (break_tag, "Missing or invalid tag: dim_customer.email"),
    (break_derived_model, "Untagged column: fct_sales.surprise"),
])
def test_build_fails_closed(project: Path, tmp_path: Path, break_it, message: str) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(state_dir=tmp_path / "state")
    break_it(project)
    with pytest.raises(BuildError, match=message):
        build(settings, project)
    assert not settings.bundle.exists()


def test_each_rule_carries_its_control(built: Settings) -> None:
    controls = json.loads(built.bundle.read_text(encoding="utf-8"))["controls"]
    assert sorted(controls) == [f"R{n}" for n in range(1, 9)]
    assert controls["R2"]["control_id"] == "APP.11"
    assert controls["R2"]["framework_code"] == "AU_PRIVACY_APPS"
    assert all(c["control_name"] and c["source_url"] for c in controls.values())


def test_a_rule_naming_an_unknown_control_fails_the_build(project: Path, tmp_path: Path) -> None:
    """A16."""
    seed = project / "seeds" / "policy_controls.csv"
    text = seed.read_text(encoding="utf-8")
    assert "APP.11" in text
    seed.write_text(text.replace("APP.11", "APP.99"), encoding="utf-8")
    settings = Settings(state_dir=tmp_path / "state")
    with pytest.raises(BuildError, match="relationships_policy_controls_control_id"):
        build(settings, project)
    assert not settings.bundle.exists()


def add_model(project: Path, folder: str, name: str, sql: str) -> None:
    (project / "models" / folder / f"{name}.sql").write_text(sql + "\n", encoding="utf-8")


STG, RAW, DIM = "{{ ref('stg_customer') }}", "{{ ref('raw_customer') }}", "{{ ref('dim_customer') }}"


@pytest.mark.parametrize(("folder", "name", "source", "message"), [
    ("marts", "orders", STG, "marts.orders: a marts model must start with dim_ or fct_"),
    ("staging", "customer_clean", RAW, "staging.customer_clean: a staging model must start with stg_"),
    ("intermediate", "customers", STG, "intermediate.customers: an intermediate model must start with int_"),
    ("staging", "stg_bad", STG, "stg_bad: a staging model may only read raw seeds"),
    ("marts", "dim_bad", RAW, "dim_bad: a marts model may only read staging or intermediate"),
    ("intermediate", "int_bad", DIM, "int_bad: an intermediate model may only read staging or intermediate"),
])
def test_naming_and_layering_standard_is_enforced(
        project: Path, tmp_path: Path, folder: str, name: str, source: str, message: str) -> None:
    """The standard in docs/standards.md fails the build when broken."""
    add_model(project, folder, name, f"select * from {source}")
    with pytest.raises(BuildError, match=message):
        build(Settings(state_dir=tmp_path / "state"), project)


def test_the_layers_hold_the_expected_models(built: Settings) -> None:
    manifest = json.loads((built.state_dir / "dbt-target" / "manifest.json").read_text(encoding="utf-8"))
    found = {(n["schema"], n["name"]) for n in manifest["nodes"].values() if n["resource_type"] in ("model", "seed")}
    assert ("raw", "raw_invoice_line") in found and ("staging", "stg_invoice_line") in found
    assert ("intermediate", "int_invoice_customer") in found and ("marts", "fct_sales") in found


def edit_seed(project: Path, seed: str, column: str, value: str) -> None:
    """Set one column of the first data row of a seed."""
    path = project / "seeds" / seed
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    rows[1][rows[0].index(column)] = value
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)


@pytest.mark.parametrize(("seed", "column", "value", "failed_test"), [
    ("raw_invoice.csv", "total", "-5", "expect_column_values_to_be_between"),
    ("raw_invoice_line.csv", "quantity", "0", "expect_column_values_to_be_between"),
    ("raw_track.csv", "milliseconds", "0", "expect_column_values_to_be_between"),
    ("raw_invoice_line.csv", "invoice_id", "99999", "relationships"),
    ("raw_track.csv", "genre_id", "99999", "relationships"),
])
def test_bad_data_fails_the_load(project: Path, tmp_path: Path, seed: str, column: str, value: str,
                                 failed_test: str) -> None:
    """Data quality lives in dbt tests; this proves a failing one stops the load and serves nothing."""
    edit_seed(project, seed, column, value)
    settings = Settings(state_dir=tmp_path / "state")
    with pytest.raises(BuildError, match=failed_test):
        build(settings, project)
    assert not settings.bundle.exists()


def test_a_layer_that_loses_rows_fails_reconciliation(project: Path, tmp_path: Path) -> None:
    """A transformation that silently drops invoices is caught by comparing with its parent table."""
    model = project / "models" / "intermediate" / "int_invoice_customer.sql"
    model.write_text(model.read_text(encoding="utf-8") + "where i.invoice_id > 1\n", encoding="utf-8")
    with pytest.raises(BuildError, match="expect_table_row_count_to_equal_other_table_int_invoice_customer"):
        build(Settings(state_dir=tmp_path / "state"), project)


def test_missing_dbt_packages_fail_closed_with_the_fix(project: Path, tmp_path: Path) -> None:
    """The packages are installed once at setup; without them the load stops and says how to install them."""
    (project / "packages.yml").write_text("packages: []\n", encoding="utf-8")
    shutil.rmtree(project / "dbt_packages", ignore_errors=True)
    (project / "packages.yml").write_text(
        "packages:\n  - package: dbt-labs/dbt_utils\n    version: [\">=1.0.0\", \"<2.0.0\"]\n", encoding="utf-8")
    with pytest.raises(BuildError, match="dbt deps"):
        build(Settings(state_dir=tmp_path / "state"), project)


def test_a_duplicated_invoice_line_fails_a_package_test(project: Path, tmp_path: Path) -> None:
    """dbt_utils: an invoice may not list the same track twice."""
    path = project / "seeds" / "raw_invoice_line.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    header = rows[0]
    rows[2][header.index("invoice_id")] = rows[1][header.index("invoice_id")]
    rows[2][header.index("track_id")] = rows[1][header.index("track_id")]
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    with pytest.raises(BuildError, match="unique_combination_of_columns"):
        build(Settings(state_dir=tmp_path / "state"), project)
