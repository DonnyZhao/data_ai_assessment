"""An optional second model reviews SQL the first one wrote. It can only make a decision stricter, never looser."""
import dataclasses
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from governed_sql.config import ConfigError, Settings, load_settings
from governed_sql.service import Service
from governed_sql.sources import SourceError, parse_review

REVIEW_KEY = "rk-test-review-secret"
Stub = Callable[[str, int], None]


def start(content: str = "") -> tuple[HTTPServer, dict]:  # type: ignore[type-arg]
    state: dict = {"content": content, "status": 200, "seen": []}  # type: ignore[type-arg]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["seen"].append({"auth": self.headers.get("Authorization"), "body": body})
            self.send_response(state["status"])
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
    writer, writer_state = start("select count(*) as customers from dim_customer")
    reviewer, reviewer_state = start('{"verdict": "OK", "reason": "matches the question"}')
    yield (dataclasses.replace(
        settings, sql_source="provider", llm_model="writer-model", llm_api_key="sk-writer",
        llm_base_url=f"http://127.0.0.1:{writer.server_port}/v1",
        review_model="reviewer-model", review_api_key=REVIEW_KEY,
        review_base_url=f"http://127.0.0.1:{reviewer.server_port}/v1"), writer_state, reviewer_state)
    writer.shutdown()
    reviewer.shutdown()


def test_no_reviewer_means_no_second_call(settings: Settings) -> None:
    assert not settings.review_enabled


def test_a_reviewer_that_agrees_lets_the_answer_through(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, reviewer = both
    answer = Service(settings).question("ana", "analyst", "How many customers are there?")
    assert (answer.outcome, answer.rule_id) == ("ALLOW", "R7") and answer.rows == [(59,)]
    assert reviewer["seen"][0]["auth"] == f"Bearer {REVIEW_KEY}"


def test_the_reviewer_sees_the_question_the_sql_and_the_names_but_no_data(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, reviewer = both
    Service(settings).question("ana", "analyst", "How many customers are there?")
    prompt = json.dumps(reviewer["seen"][0]["body"])
    assert "How many customers are there?" in prompt and "select count(*)" in prompt and "dim_customer" in prompt
    assert "Aaron" not in prompt and "sk-writer" not in prompt and REVIEW_KEY not in prompt
    assert reviewer["seen"][0]["body"]["model"] == "reviewer-model"


def test_a_reviewer_that_objects_holds_the_answer_for_a_person(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, reviewer = both
    reviewer["content"] = '{"verdict": "REJECT", "reason": "counts customers, the question asked about sales"}'
    answer = Service(settings).question("ana", "analyst", "What were sales?")
    assert (answer.outcome, answer.rule_id) == ("NEEDS_APPROVAL", "REVIEW") and answer.rows is None
    assert "counts customers" in answer.reason


@pytest.mark.parametrize("reply", ["I think it is fine", "", '{"verdict": "MAYBE"}', "[]", '{"reason": "no verdict"}'])
def test_an_unclear_review_holds_the_answer(both: tuple, reply: str) -> None:  # type: ignore[type-arg]
    settings, _, reviewer = both
    reviewer["content"] = reply
    assert Service(settings).question("ana", "analyst", "How many customers?").outcome == "NEEDS_APPROVAL"


def test_a_failing_reviewer_holds_the_answer_and_does_not_show_the_key(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, reviewer = both
    reviewer["status"] = 500
    answer = Service(settings).question("ana", "analyst", "How many customers?")
    assert (answer.outcome, answer.rule_id) == ("NEEDS_APPROVAL", "REVIEW")
    assert REVIEW_KEY not in answer.reason and "reviewer" in answer.reason.lower()


def test_an_unreachable_reviewer_holds_the_answer(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, _ = both
    dead = dataclasses.replace(settings, review_base_url="http://127.0.0.1:9/v1", review_timeout_seconds=2)
    assert Service(dead).question("ana", "analyst", "How many customers?").outcome == "NEEDS_APPROVAL"


def test_the_reviewer_cannot_loosen_a_refusal_or_a_hold(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, reviewer = both
    reviewer["content"] = '{"verdict": "OK", "reason": "fine"}'
    writer["content"] = "select * from read_csv('/etc/passwd')"
    assert Service(settings).question("ana", "analyst", "x").rule_id == "R4"
    writer["content"] = "select sum(total_amount) from fct_invoice"
    assert Service(settings).question("ana", "analyst", "x").outcome == "NEEDS_APPROVAL"
    assert reviewer["seen"] == []  # a refused or held query is not even sent to the reviewer


def test_the_rules_run_even_if_the_reviewer_is_wrong_in_the_other_direction(both: tuple) -> None:  # type: ignore[type-arg]
    settings, writer, reviewer = both
    writer["content"] = "delete from fct_invoice"
    reviewer["content"] = '{"verdict": "OK"}'
    assert Service(settings).question("ana", "analyst", "x").outcome == "DENY"


def test_the_hold_is_recorded(both: tuple) -> None:  # type: ignore[type-arg]
    import sqlite3  # noqa: PLC0415

    settings, _, reviewer = both
    reviewer["content"] = '{"verdict": "REJECT", "reason": "wrong"}'
    Service(settings).question("ana", "analyst", "x")
    row = sqlite3.connect(settings.records_db).execute("select decision, rule_id from audit order by id desc").fetchone()
    assert row == ("NEEDS_APPROVAL", "REVIEW")


def test_raw_sql_is_not_reviewed(both: tuple) -> None:  # type: ignore[type-arg]
    settings, _, reviewer = both
    assert Service(settings).ask("ana", "analyst", "select count(*) from dim_customer").outcome == "ALLOW"
    assert reviewer["seen"] == []


def test_parse_review_reads_fenced_and_plain_json() -> None:
    assert parse_review('{"verdict": "ok"}').ok
    assert parse_review('```json\n{"verdict": "REJECT", "reason": "r"}\n```') == parse_review('{"verdict":"REJECT","reason":"r"}')
    with pytest.raises(SourceError):
        parse_review("fine")


def test_settings_for_the_reviewer(tmp_path) -> None:  # type: ignore[no-untyped-def]
    assert not load_settings({}, tmp_path / "none").review_enabled
    env = {"GOVSQL_REVIEW_BASE_URL": "https://example.test/v1", "GOVSQL_REVIEW_MODEL": "m", "GOVSQL_REVIEW_API_KEY": "rk-distinct-secret-7"}
    s = load_settings(env, tmp_path / "none")
    assert s.review_enabled and "rk-distinct-secret-7" not in repr(s)
    with pytest.raises(ConfigError, match="GOVSQL_REVIEW_MODEL"):
        load_settings({"GOVSQL_REVIEW_BASE_URL": "https://example.test/v1"}, tmp_path / "none")
    with pytest.raises(ConfigError, match="GOVSQL_REVIEW_BASE_URL"):
        load_settings({"GOVSQL_REVIEW_BASE_URL": "ftp://x", "GOVSQL_REVIEW_MODEL": "m"}, tmp_path / "none")


def test_a_review_key_in_a_world_readable_file_is_refused(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / ".env.local"
    path.write_text("GOVSQL_REVIEW_API_KEY=abc\n")
    path.chmod(0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        load_settings({}, path)
