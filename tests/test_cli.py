"""A1, A17 and the demo: saved questions are answered or refused by the same service as any other SQL."""
import json
from pathlib import Path

import pytest

from governed_sql import cli
from governed_sql.config import Settings
from governed_sql.service import Service

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = json.loads((ROOT / "examples" / "questions.json").read_text())


@pytest.mark.parametrize("question", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_each_saved_question_gets_its_expected_decision(settings: Settings, question: dict[str, str]) -> None:
    answer = Service(settings).ask("demo", question["role"], question["sql"], question["id"])
    assert answer.outcome == question["expect"]


def test_every_outcome_is_shown_by_the_examples() -> None:
    assert {q["expect"] for q in QUESTIONS} == {"ALLOW", "DENY", "NEEDS_APPROVAL"}


def test_allowed_examples_use_public_columns_only(settings: Settings) -> None:
    """A17: a normal question needs no human step."""
    from governed_sql.policy import decide  # noqa: PLC0415

    bundle = json.loads(settings.bundle.read_text())
    for q in QUESTIONS:
        if q["expect"] == "ALLOW":
            assert not decide(q["role"], q["sql"], bundle["views"], bundle["controls"]).sensitive


def test_demo_answers_one_and_refuses_one(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["demo"], settings=settings) == 0
    out = capsys.readouterr().out
    assert "ALLOW" in out and "DENY" in out and "NEEDS_APPROVAL" in out and "rule R1" in out
    assert "@" not in out  # masked data only


def test_ask_by_saved_id(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["ask", "customers-by-country"], settings=settings) == 0
    assert "Brazil" in capsys.readouterr().out


def test_unknown_saved_id_is_reported(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["ask", "nope"], settings=settings) == 2
    assert "customers-by-country" in capsys.readouterr().err


def test_sql_goes_through_the_same_rules(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["sql", "drop table fct_invoice"], settings=settings) == 1
    out = capsys.readouterr().out
    assert "DENY" in out and "R1" in out


def test_verify_audit_reports_a_good_and_a_broken_chain(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    import sqlite3  # noqa: PLC0415

    cli.main(["ask", "customers-by-country"], settings=settings)
    assert cli.main(["verify-audit"], settings=settings) == 0
    with sqlite3.connect(settings.records_db) as con:
        con.execute("update audit set decision = 'ALLOW' where id = 1")
        con.execute("update audit set user = 'x' where id = 1")
    assert cli.main(["verify-audit"], settings=settings) == 1
    assert "record 1" in capsys.readouterr().out


def test_a_missing_load_says_what_to_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["demo"], settings=Settings(state_dir=tmp_path)) == 2
    assert "python -m governed_sql.pipeline" in capsys.readouterr().err


def test_a_question_in_words_uses_the_saved_source_without_a_key(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["question", "How many customers do we have in each country?"], settings=settings) == 0
    assert "USA" in capsys.readouterr().out
    assert cli.main(["question", "Something nobody saved"], settings=settings) == 2
    assert "no saved answer" in capsys.readouterr().err


def test_a_held_question_can_be_approved_and_released_from_the_command_line(
        settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    """A6, A7 through the command line."""
    assert cli.main(["ask", "sales-by-country", "--user", "ana"], settings=settings) == 1
    held = capsys.readouterr().out
    approval_id = held.split("approval ")[1].split()[0].strip(".")
    assert cli.main(["pending"], settings=settings) == 0 and approval_id in capsys.readouterr().out
    assert cli.main(["approve", approval_id, "--user", "ana", "--role", "approver"], settings=settings) == 1
    assert "own request" in capsys.readouterr().err
    assert cli.main(["release", approval_id, "--user", "ana"], settings=settings) == 1
    assert "not approved" in capsys.readouterr().err
    assert cli.main(["approve", approval_id, "--user", "bob", "--role", "approver"], settings=settings) == 0
    assert cli.main(["release", approval_id, "--user", "ana"], settings=settings) == 0
    assert "Released after approval by bob" in capsys.readouterr().out
    assert cli.main(["release", approval_id, "--user", "ana"], settings=settings) == 1
    assert "already used" in capsys.readouterr().err


def test_a_request_can_be_rejected(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["ask", "customer-emails", "--user", "ana"], settings=settings)
    approval_id = capsys.readouterr().out.split("approval ")[1].split()[0].strip(".")
    assert cli.main(["reject", approval_id, "--user", "bob", "--role", "approver"], settings=settings) == 0
    capsys.readouterr()
    assert cli.main(["pending"], settings=settings) == 0
    assert approval_id not in capsys.readouterr().out
