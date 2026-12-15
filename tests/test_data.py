"""Load stage: A2 (masking), A9 (untagged column fails), and no raw data in what is served (A4)."""
import json
from pathlib import Path

import duckdb
import pytest

from governed_sql.config import Settings
from governed_sql.pipeline import BuildError, build


def test_personal_data_is_masked(built: Settings) -> None:
    con = duckdb.connect(str(built.serving_db), read_only=True)
    assert con.execute("select count(*) from masked.customer").fetchone() == (59,)
    assert con.execute("select count(*) from masked.customer where email like '%@%'").fetchone() == (0,)
    assert con.execute("select distinct first_name, last_name from masked.customer").fetchall() == [("***", "***")]
    assert con.execute("select count(*) from masked.invoice where billing_address <> '***'").fetchone() == (0,)


def test_served_database_holds_only_masked_data(built: Settings) -> None:
    con = duckdb.connect(str(built.serving_db), read_only=True)
    schemas = con.execute("select distinct table_schema from information_schema.tables").fetchall()
    assert schemas == [("masked",)]


def break_seed(project: Path) -> None:
    seed = project / "seeds" / "raw_genre.csv"
    header, *rows = seed.read_text(encoding="utf-8").splitlines()
    seed.write_text("\n".join([f"{header},secret", *(f"{r},x" for r in rows)]) + "\n", encoding="utf-8")


def break_tag(project: Path) -> None:
    schema = project / "models" / "masked" / "schema.yml"
    text = schema.read_text(encoding="utf-8")
    old = "{name: email, config: {meta: {classification: personal, masking: hash}}}"
    assert old in text
    schema.write_text(text.replace(old, "{name: email}"), encoding="utf-8")


def break_derived_model(project: Path) -> None:
    model = project / "models" / "masked" / "sales.sql"
    model.write_text(model.read_text(encoding="utf-8").replace("i.total\n", "i.total,\n    1 as surprise\n"),
                     encoding="utf-8")


@pytest.mark.parametrize(("break_it", "message"), [
    (break_seed, "Untagged column: genre.secret"),
    (break_tag, "Missing or invalid tag: customer.email"),
    (break_derived_model, "masked.sales"),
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
