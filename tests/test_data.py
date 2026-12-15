"""Load stage: A2 (masking), A9 (untagged column fails), and no raw data in what is served (A4)."""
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
