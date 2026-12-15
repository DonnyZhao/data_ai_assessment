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
    emails = "select count(*) from marts.dim_customer where email_masked like '%@%'"
    assert con.execute(emails).fetchone() == (0,)
    assert con.execute("select distinct first_name_masked, last_name_masked from marts.dim_customer").fetchall() == [("***", "***")]
    assert con.execute("select count(*) from marts.fct_invoice where billing_address_masked <> '***'").fetchone() == (0,)


def test_served_database_holds_only_masked_data(built: Settings) -> None:
    con = duckdb.connect(str(built.serving_db), read_only=True)
    schemas = con.execute("select distinct table_schema from information_schema.tables").fetchall()
    assert schemas == [("marts",)]


def break_seed(project: Path) -> None:
    """A column added to a staging model but never tagged."""
    model = project / "models" / "staging" / "stg_genre.sql"
    model.write_text(model.read_text(encoding="utf-8").replace("name as genre_name", "name as genre_name,\n    'x' as secret_value"),
                     encoding="utf-8")


def break_tag(project: Path) -> None:
    schema = project / "models" / "marts" / "schema.yml"
    text = schema.read_text(encoding="utf-8")
    old = "classification: personal, masking: hash, source_table: stg_customer, source_column: email"
    assert old in text
    schema.write_text(text.replace(old, old.replace(", masking: hash", ""), 1), encoding="utf-8")


def break_derived_model(project: Path) -> None:
    model = project / "models" / "intermediate" / "int_invoice_customer.sql"
    model.write_text(model.read_text(encoding="utf-8").replace("i.total_amount\n", "i.total_amount,\n    1 as surprise\n"),
                     encoding="utf-8")


@pytest.mark.parametrize(("break_it", "message"), [
    (break_seed, "Untagged column: dim_genre.secret_value"),
    (break_tag, "Missing or invalid tag: dim_customer.email_masked"),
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


@pytest.mark.parametrize(("column", "reason"), [
    ("cust_id", "an abbreviation"), ("total", "a single word"), ("amt_paid", "an abbreviation"),
    ("Invoice Total", "not lower snake case"),
])
def test_a_badly_named_column_fails_the_load(project: Path, tmp_path: Path, column: str, reason: str) -> None:
    """The column naming standard: spelled out, at least two words, lower snake case, no abbreviations."""
    add_model(project, "staging", "stg_badly_named", f'select 1 as "{column}" from {{{{ ref(\'raw_genre\') }}}}')
    with pytest.raises(BuildError, match="Column naming standard broken"):
        build(Settings(state_dir=tmp_path / "state"), project)


def test_personal_columns_end_in_masked_and_no_other_column_does(built: Settings) -> None:
    con = duckdb.connect(str(built.serving_db), read_only=True)
    columns = {(t, c) for t, c in con.execute(
        "select table_name, column_name from information_schema.columns where table_schema = 'marts'").fetchall()}
    assert ("dim_customer", "email_masked") in columns
    assert ("fct_invoice", "billing_address_masked") in columns
    assert ("fct_invoice", "total_amount") in columns
    masked = {c for _, c in columns if c.endswith("_masked")}
    assert len(masked) == 9  # seven customer columns and two billing columns


def test_a_personal_column_without_the_masked_suffix_fails_the_build(project: Path, tmp_path: Path) -> None:
    schema = project / "models" / "marts" / "schema.yml"
    text = schema.read_text(encoding="utf-8")
    assert "phone_masked" in text
    schema.write_text(text.replace("phone_masked", "phone"), encoding="utf-8")
    with pytest.raises(BuildError, match="must end with _masked"):
        build(Settings(state_dir=tmp_path / "state"), project)


def drop_text(project: Path, old: str) -> None:
    schema = project / "models" / "marts" / "schema.yml"
    text = schema.read_text(encoding="utf-8")
    assert old in text
    schema.write_text(text.replace(old, "", 1), encoding="utf-8")


@pytest.mark.parametrize(("old", "message"), [
    ('        description: "The title of the track."\n', "dim_track.track_name: needs a business definition"),
    ('    description: "Product categories: one row per genre."\n', "dim_genre: needs a description"),
    ("business_owner: Product Management, ", "dim_genre: needs a business_owner"),
    ("source_table: stg_genre, source_column: genre_name",
     "dim_genre.genre_name: needs a source_table and source_column"),
])
def test_a_mart_without_its_business_and_technical_metadata_fails_the_load(
        project: Path, tmp_path: Path, old: str, message: str) -> None:
    """The metadata standard: every mart has an owner and steward; every column a definition and its source."""
    if "source_table: stg_genre" in old:
        schema = project / "models" / "marts" / "schema.yml"
        text = schema.read_text(encoding="utf-8")
        assert old in text
        schema.write_text(text.replace(", " + old, "").replace(old, ""), encoding="utf-8")
    else:
        drop_text(project, old)
    with pytest.raises(BuildError, match=message):
        build(Settings(state_dir=tmp_path / "state"), project)


def test_a_new_source_column_is_not_exposed_until_it_is_staged_and_tagged(project: Path, tmp_path: Path) -> None:
    """Staging lists its columns, so a column added upstream is invisible downstream by default."""
    seed = project / "seeds" / "raw_genre.csv"
    header, *rows = seed.read_text(encoding="utf-8").splitlines()
    seed.write_text("\n".join([f"{header},secret", *(f"{r},x" for r in rows)]) + "\n", encoding="utf-8")
    settings = Settings(state_dir=tmp_path / "state")
    build(settings, project)
    con = duckdb.connect(str(settings.serving_db), read_only=True)
    assert [r[0] for r in con.execute("describe marts.dim_genre").fetchall()] == ["genre_id", "genre_name"]
