"""AI governance: every call to a model is a decision of its own, taken before the call and recorded whatever it is."""
import dataclasses
import json
import sqlite3
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from governed_sql.analysis import contains_personal_data
from governed_sql.config import Settings
from governed_sql.policy import decide_ai_call
from governed_sql.service import Service
from governed_sql.store import Store


def stub(content: str) -> tuple[HTTPServer, dict]:  # type: ignore[type-arg]
    state: dict = {"content": content, "calls": 0}  # type: ignore[type-arg]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            self.rfile.read(int(self.headers["Content-Length"]))
            state["calls"] += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": state["content"]}}]}).encode())

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, state


@pytest.fixture
def both(settings: Settings) -> Iterator[tuple[Settings, dict, dict]]:  # type: ignore[type-arg]
    writer, w = stub("select count(*) as customers from dim_customer")
    reviewer, r = stub('{"verdict": "OK", "reason": "fine"}')
    yield (dataclasses.replace(
        settings, sql_source="provider", llm_model="writer-model", llm_api_key="sk-writer-secret",
        llm_base_url=f"http://127.0.0.1:{writer.server_port}/v1", review_model="reviewer-model",
        review_api_key="rk-reviewer-secret", review_base_url=f"http://127.0.0.1:{reviewer.server_port}/v1"), w, r)
    writer.shutdown()
    reviewer.shutdown()


def trail(settings: Settings) -> list[tuple]:  # type: ignore[type-arg]
    return sqlite3.connect(settings.records_db).execute(
        "select event, decision, rule_id, control_id from audit order by id").fetchall()


def test_every_model_call_has_its_own_record_made_before_the_answer(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, reviewer = both
    Service(settings).question("ana", "analyst", "How many customers are there?")
    assert writer["calls"] == 1 and reviewer["calls"] == 1
    events = trail(settings)
    assert [e[0] for e in events] == ["ai_call:generate:writer-model", "ai_call:review:reviewer-model", "ask"]
    assert all(e[1] == "ALLOW" and e[3] for e in events[:2])  # each call names the control it ran under
    assert Store(settings.records_db).verify().ok


def test_personal_data_in_a_question_is_never_sent_to_a_model(both: tuple) -> None:  # type: ignore[type-arg]
    """R11."""
    settings, writer, _ = both
    answer = Service(settings).question("ana", "analyst", "What did jane.doe@example.com buy?")
    assert (answer.outcome, answer.rule_id) == ("DENY", "R11") and answer.control_id and answer.rows is None
    assert writer["calls"] == 0
    assert trail(settings) == [("ai_call:generate:writer-model", "DENY", "R11", answer.control_id)]


def test_personal_data_in_the_sql_is_never_sent_to_the_reviewer_and_the_answer_is_held(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, reviewer = both
    writer["content"] = "select customer_id from dim_customer where company = 'jane.doe@example.com'"
    answer = Service(settings).question("ana", "analyst", "Which customer has this fax?")
    assert reviewer["calls"] == 0 and writer["calls"] == 1
    assert (answer.outcome, answer.rule_id) == ("NEEDS_APPROVAL", "REVIEW") and "R11" in answer.reason
    assert ("ai_call:review:reviewer-model", "DENY", "R11") in [e[:3] for e in trail(settings)]


def test_a_refused_request_makes_no_model_call_at_all(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, reviewer = both
    Service(settings).question("ana", "analyst", "Remove all invoices")
    assert writer["calls"] == 0 and reviewer["calls"] == 0
    assert [e[0] for e in trail(settings)] == ["ask"]


def test_the_saved_source_makes_no_model_call_and_records_none(settings: Settings) -> None:
    Service(settings).question("ana", "analyst", "How many customers do we have in each country?")
    assert [e[0] for e in trail(settings)] == ["ask"]


def test_a_denied_call_cannot_be_turned_into_a_call_by_a_model_or_a_role(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, _ = both
    assert Service(settings).question("ana", "intern", "How many customers?").rule_id == "R8"
    assert writer["calls"] == 0


def test_records_hold_no_key_and_no_prompt(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, _ = both
    Service(settings).question("ana", "analyst", "How many customers are there?")
    dump = json.dumps(sqlite3.connect(settings.records_db).execute("select * from audit").fetchall())
    assert "sk-writer-secret" not in dump and "rk-reviewer-secret" not in dump and "system" not in dump.lower()


@pytest.mark.parametrize("text", [
    "email jane.doe@example.com", "call +61 2 9999 0000", "card 4111 1111 1111 1111", "tfn 123 456 782 please",
    "phone 0412345678",
])
def test_personal_data_is_recognised(text: str) -> None:
    assert contains_personal_data(text)


@pytest.mark.parametrize("text", [
    "How many customers are in each country?", "select * from fct_invoice where invoice_date >= date '2011-01-01'",
    "invoices in 2011-05", "select count(*) from dim_track where genre_id = 12 and track_id < 4000",
])
def test_ordinary_text_is_not_personal_data(text: str) -> None:
    assert not contains_personal_data(text)


def test_the_gate_is_a_cedar_decision_with_a_control(settings: Settings) -> None:
    controls = json.loads(settings.bundle.read_text())["controls"]
    assert decide_ai_call("analyst", "generate", "How many customers?", "How many customers?", controls) is None
    refused = decide_ai_call("analyst", "generate", "email a@b.co", "email a@b.co", controls)
    assert refused is not None and refused.rule_id == "R11"
    broken = decide_ai_call("analyst", "generate", "x", "x", controls, rules="not cedar")
    assert broken is not None and broken.rule_id == "R5"


def test_the_controls_come_from_the_policy_seed_and_are_named_on_each_call(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, _ = both
    Service(settings).question("ana", "analyst", "How many customers are there?")
    catalogue = json.loads(settings.bundle.read_text())["controls"]
    expected = {catalogue[r]["control_id"] for r in ("R8", "R9", "R11")}
    for event in trail(settings)[:2]:
        assert set(event[3].split(",")) == expected  # the seed's controls for the rules that govern a call


@pytest.mark.parametrize("missing", ["R8", "R9", "R11"])
def test_a_model_is_not_called_when_the_seed_has_no_control_for_the_call_rules(both: tuple, missing: str) -> None:  # type: ignore[type-arg]
    """The catalogue is read first. If it cannot say which control governs the call, nothing is sent."""
    settings, writer, _ = both
    service = Service(settings)
    service._controls = {k: v for k, v in service._controls.items() if k != missing}  # noqa: SLF001
    answer = service.question("ana", "analyst", "How many customers are there?")
    assert (answer.outcome, answer.rule_id) == ("DENY", "R5") and writer["calls"] == 0
    assert trail(settings)[0][:3] == ("ai_call:generate:writer-model", "DENY", "R5")


def test_an_empty_catalogue_stops_every_call(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, reviewer = both
    service = Service(settings)
    service._controls = {}  # noqa: SLF001
    assert service.question("ana", "analyst", "How many customers?").outcome == "DENY"
    assert writer["calls"] == 0 and reviewer["calls"] == 0
