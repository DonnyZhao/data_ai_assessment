"""A6, A7: a held query waits for a different approver, once, within its time, and only for the SQL that was checked."""
import dataclasses
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from governed_sql.config import Settings
from governed_sql.service import ApprovalError, Service
from governed_sql.store import Store

HELD = "select customer_country, sum(total_amount) as sales from fct_sales group by customer_country"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)

    def __call__(self) -> str:
        return self.now.isoformat()

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(settings: Settings, clock: Clock) -> Service:
    return Service(dataclasses.replace(settings, approval_ttl_seconds=3600), clock=clock)


def held(service: Service, user: str = "ana"):  # type: ignore[no-untyped-def]
    answer = service.ask(user, "analyst", HELD)
    assert answer.outcome == "NEEDS_APPROVAL" and answer.approval_id
    return answer


def trail(settings: Settings) -> list[tuple]:  # type: ignore[type-arg]
    return sqlite3.connect(settings.records_db).execute("select event, decision, rule_id from audit order by id").fetchall()


def test_a_held_query_creates_one_pending_request(service: Service) -> None:
    answer = held(service)
    [request] = service.pending()
    assert request["id"] == answer.approval_id and request["requester"] == "ana" and request["status"] == "pending"
    assert request["checked_sql"] and request["submitted_sql"] == HELD


def test_nothing_runs_before_approval(service: Service) -> None:
    answer = held(service)
    with pytest.raises(ApprovalError, match="not approved"):
        service.release(answer.approval_id, "ana", "analyst")


def test_the_full_lifecycle_runs_once(service: Service, settings: Settings) -> None:
    answer = held(service)
    service.approve(answer.approval_id, "bob", "approver")
    released = service.release(answer.approval_id, "ana", "analyst")
    assert released.outcome == "ALLOW" and released.rows and released.columns == ("customer_country", "sales")
    with pytest.raises(ApprovalError, match="already used"):
        service.release(answer.approval_id, "ana", "analyst")
    events = [e[0] for e in trail(settings)]
    assert events == ["ask", "approval_requested", "approval_approved", "release", "approval_refused"]  # the last is the second try
    assert Store(settings.records_db).verify().ok


def test_the_requester_cannot_approve_their_own_request(service: Service) -> None:
    """A7."""
    answer = held(service, user="bob")
    with pytest.raises(ApprovalError, match="own request"):
        service.approve(answer.approval_id, "bob", "approver")


def test_only_an_approver_can_approve_or_reject(service: Service) -> None:
    answer = held(service)
    with pytest.raises(ApprovalError, match="approver"):
        service.approve(answer.approval_id, "carl", "analyst")
    with pytest.raises(ApprovalError, match="approver"):
        service.reject(answer.approval_id, "carl", "analyst")


def test_a_rejected_request_cannot_be_released_or_approved_later(service: Service) -> None:
    answer = held(service)
    service.reject(answer.approval_id, "bob", "approver")
    with pytest.raises(ApprovalError, match="not approved"):
        service.release(answer.approval_id, "ana", "analyst")
    with pytest.raises(ApprovalError, match="already decided"):
        service.approve(answer.approval_id, "bob", "approver")


def test_only_the_requester_can_release(service: Service) -> None:
    answer = held(service)
    service.approve(answer.approval_id, "bob", "approver")
    with pytest.raises(ApprovalError, match="requester"):
        service.release(answer.approval_id, "mallory", "analyst")


def test_an_unapproved_request_expires(service: Service, clock: Clock) -> None:
    answer = held(service)
    clock.advance(3601)
    with pytest.raises(ApprovalError, match="expired"):
        service.approve(answer.approval_id, "bob", "approver")
    assert service.pending() == []


def test_an_approval_expires_before_it_is_used(service: Service, clock: Clock) -> None:
    answer = held(service)
    service.approve(answer.approval_id, "bob", "approver")
    clock.advance(3601)
    with pytest.raises(ApprovalError, match="expired"):
        service.release(answer.approval_id, "ana", "analyst")


def test_changed_sql_is_refused(service: Service, settings: Settings) -> None:
    """A7: the approval is for the checked SQL only."""
    answer = held(service)
    service.approve(answer.approval_id, "bob", "approver")
    with sqlite3.connect(settings.records_db) as con:
        con.execute("update approvals set checked_sql = 'select email_masked from dim_customer' where id = ?",
                    (answer.approval_id,))
    with pytest.raises(ApprovalError, match="changed"):
        service.release(answer.approval_id, "ana", "analyst")


def test_the_rules_run_again_before_the_release(service: Service, settings: Settings) -> None:
    answer = held(service)
    service.approve(answer.approval_id, "bob", "approver")
    with sqlite3.connect(settings.records_db) as con:  # a forged row that also fixes its hash still meets the rules
        import hashlib  # noqa: PLC0415
        bad = "delete from fct_invoice"
        con.execute("update approvals set checked_sql = ?, sql_hash = ? where id = ?",
                    (bad, hashlib.sha256(bad.encode()).hexdigest(), answer.approval_id))
    with pytest.raises(ApprovalError, match="rules"):
        service.release(answer.approval_id, "ana", "analyst")


def test_approval_does_not_unmask_data(service: Service) -> None:
    answer = service.ask("ana", "analyst", "select customer_id, email_masked from dim_customer")
    service.approve(answer.approval_id, "bob", "approver")
    released = service.release(answer.approval_id, "ana", "analyst")
    assert released.rows and all("@" not in str(row[1]) and len(str(row[1])) == 64 for row in released.rows)


def test_every_refusal_is_recorded(service: Service, settings: Settings) -> None:
    answer = held(service, user="bob")
    with pytest.raises(ApprovalError):
        service.approve(answer.approval_id, "bob", "approver")
    assert ("approval_refused", "DENY", "APPROVAL") in trail(settings)


def test_an_unknown_request_is_refused(service: Service) -> None:
    with pytest.raises(ApprovalError, match="no such"):
        service.approve("nope", "bob", "approver")


def test_a_reviewer_hold_is_approved_the_same_way(service: Service, settings: Settings) -> None:
    """A model reviewer's doubt is also a held request, with the checked SQL kept."""
    import json  # noqa: PLC0415
    import threading  # noqa: PLC0415
    from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: PLC0415

    class Reply(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            text = self.server.text  # type: ignore[attr-defined]
            self.wfile.write(json.dumps({"choices": [{"message": {"content": text}}]}).encode())

        def log_message(self, *args: object) -> None:
            pass

    writer, reviewer = HTTPServer(("127.0.0.1", 0), Reply), HTTPServer(("127.0.0.1", 0), Reply)
    writer.text = "select count(*) as customers from dim_customer"  # type: ignore[attr-defined]
    reviewer.text = '{"verdict": "REJECT", "reason": "doubt"}'  # type: ignore[attr-defined]
    for server in (writer, reviewer):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    both = dataclasses.replace(
        service.settings, sql_source="provider", llm_model="w", llm_base_url=f"http://127.0.0.1:{writer.server_port}/v1",
        review_model="r", review_base_url=f"http://127.0.0.1:{reviewer.server_port}/v1")
    chained = Service(both, clock=service.store._clock)  # noqa: SLF001
    answer = chained.question("ana", "analyst", "How many customers are there?")
    assert (answer.outcome, answer.rule_id) == ("NEEDS_APPROVAL", "REVIEW") and answer.approval_id
    chained.approve(answer.approval_id, "bob", "approver")
    assert chained.release(answer.approval_id, "ana", "analyst").rows == [(59,)]
    writer.shutdown()
    reviewer.shutdown()
