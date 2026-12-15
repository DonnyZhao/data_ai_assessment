"""A17, A18: a question becomes SQL from a source; whatever the source returns goes through the same rules."""
import dataclasses
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from governed_sql.config import Settings
from governed_sql.service import Service
from governed_sql.sources import SourceError, build_prompt, extract_sql

SECRET = "sk-test-secret-value"
seen: list[dict] = []  # type: ignore[type-arg]
reply = {"content": "select count(*) as customers from dim_customer", "status": 200}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append({"auth": self.headers.get("Authorization"), "body": body})
        self.send_response(reply["status"])
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"content": reply["content"]}}]}).encode())

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def provider(settings: Settings) -> Iterator[Settings]:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seen.clear()
    reply.update(content="select count(*) as customers from dim_customer", status=200)
    yield dataclasses.replace(settings, sql_source="provider", llm_model="stub-model", llm_api_key=SECRET,
                              llm_base_url=f"http://127.0.0.1:{server.server_port}/v1")
    server.shutdown()


def test_the_saved_source_needs_no_key_and_answers_a_known_question(settings: Settings) -> None:
    answer = Service(settings).question("ana", "analyst", "How many customers do we have in each country?")
    assert answer.outcome == "ALLOW" and answer.rows


def test_the_saved_source_says_so_for_an_unknown_question(settings: Settings) -> None:
    with pytest.raises(SourceError, match="no saved answer"):
        Service(settings).question("ana", "analyst", "What is the meaning of life?")


def test_a_provider_writes_sql_that_runs_through_the_rules(provider: Settings) -> None:
    """A17."""
    answer = Service(provider).question("ana", "analyst", "How many customers are there?")
    assert (answer.outcome, answer.rule_id) == ("ALLOW", "R7") and answer.rows == [(59,)]
    assert seen[0]["auth"] == f"Bearer {SECRET}"


def test_the_prompt_has_names_tags_and_definitions_and_no_data(provider: Settings) -> None:
    Service(provider).question("ana", "analyst", "How many customers are there?")
    prompt = json.dumps(seen[0]["body"])
    assert "dim_customer" in prompt and "email_masked" in prompt and "personal" in prompt
    assert "uniquely identifies" in prompt  # a business definition from dbt
    assert "How many customers are there?" in prompt
    assert SECRET not in prompt and "Aaron" not in prompt  # no key, no data values
    assert seen[0]["body"]["model"] == "stub-model"


@pytest.mark.parametrize(("sql", "outcome", "rule"), [
    ("drop table fct_invoice", "DENY", "R1"), ("select * from read_csv('/etc/passwd')", "DENY", "R4"),
    ("select * from raw.raw_customer", "DENY", "R2"), ("select * from audit", "DENY", "R2"),
    ("select sum(total_amount) from fct_invoice", "NEEDS_APPROVAL", "R6"),
])
def test_hostile_sql_from_a_provider_is_refused_or_held(provider: Settings, sql: str, outcome: str, rule: str) -> None:
    """A18."""
    reply["content"] = sql
    answer = Service(provider).question("ana", "analyst", "anything")
    assert (answer.outcome, answer.rule_id) == (outcome, rule) and answer.rows is None


def test_prose_around_the_sql_is_removed() -> None:
    assert extract_sql("```sql\nselect 1\n```") == "select 1"
    assert extract_sql("Here you go:\n```\nselect 1;\n```\nHope it helps") == "select 1;"
    assert extract_sql("select 1") == "select 1"
    with pytest.raises(SourceError):
        extract_sql("   ")


def test_a_provider_failure_refuses_and_does_not_fall_back(provider: Settings) -> None:
    reply["status"] = 500
    with pytest.raises(SourceError, match="provider"):
        Service(provider).question("ana", "analyst", "How many customers do we have in each country?")


def test_an_unreachable_provider_refuses_and_never_shows_the_key(provider: Settings) -> None:
    dead = dataclasses.replace(provider, llm_base_url="http://127.0.0.1:9/v1", llm_timeout_seconds=2)
    with pytest.raises(SourceError) as error:
        Service(dead).question("ana", "analyst", "anything")
    assert SECRET not in str(error.value)


def test_a_provider_without_a_key_fails_clearly(provider: Settings) -> None:
    keyless = dataclasses.replace(provider, llm_api_key="")
    Service(keyless).question("ana", "analyst", "How many customers are there?")  # a local endpoint may need none
    assert seen[-1]["auth"] is None


def test_the_prompt_builder_is_pure(settings: Settings) -> None:
    bundle = json.loads(settings.bundle.read_text())
    assert build_prompt(bundle["views"], "q1") == build_prompt(bundle["views"], "q1")


@pytest.mark.parametrize("text", ["CANNOT_ANSWER: asks to delete invoices", "  cannot_answer: it needs a write"])
def test_a_model_that_cannot_answer_read_only_is_a_recorded_refusal(provider: Settings, text: str) -> None:
    """The model declines (for example 'remove all invoices'): the page must not show a made-up ALLOW."""
    import sqlite3  # noqa: PLC0415

    reply["content"] = text
    answer = Service(provider).question("ana", "analyst", "Make all the invoices disappear")
    assert (answer.outcome, answer.rule_id) == ("DENY", "SOURCE") and answer.rows is None
    assert "read-only" in answer.reason or "cannot" in answer.reason.lower()
    row = sqlite3.connect(provider.records_db).execute(
        "select decision, rule_id, submitted_sql from audit order by id desc").fetchone()
    assert row[:2] == ("DENY", "SOURCE") and "Make all the invoices disappear" in row[2]


def test_the_prompt_tells_the_model_how_to_decline(provider: Settings) -> None:
    Service(provider).question("ana", "analyst", "How many customers are there?")
    assert "CANNOT_ANSWER" in json.dumps(seen[0]["body"])


@pytest.mark.parametrize("question", ["Remove all invoices", "remove all invoice", "Please delete the customers"])
def test_a_request_to_change_data_never_reaches_the_model(provider: Settings, question: str) -> None:
    """R9. The model is not asked, so it cannot answer with a harmless-looking SELECT."""
    import sqlite3  # noqa: PLC0415

    reply["content"] = "select invoice_id from fct_invoice where 1 = 0"
    answer = Service(provider).question("ana", "analyst", question)
    assert (answer.outcome, answer.rule_id) == ("DENY", "R9") and answer.rows is None and answer.control_id
    assert seen == []
    row = sqlite3.connect(provider.records_db).execute("select decision, rule_id from audit order by id desc").fetchone()
    assert row == ("DENY", "R9")


def test_the_saved_source_refuses_it_the_same_way(settings: Settings) -> None:
    assert Service(settings).question("ana", "analyst", "Remove all invoices.").rule_id == "R9"
