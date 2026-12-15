"""The one entry point. Every question, from a person, a saved answer or a model, goes through `ask`.

Order: decide (rules) -> run (only if allowed) -> record -> return. If the record cannot be written, no rows are
returned. Nothing outside this function reaches the data.
"""
import dataclasses
import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from governed_sql import executor
from governed_sql.config import Settings
from governed_sql.executor import ExecutionError
from governed_sql.policy import Decision, ai_call_controls, decide, decide_ai_call, decide_request
from governed_sql.sources import Declined, SourceError, provider_sql, review_sql, saved_sql
from governed_sql.store import Store


class ApprovalError(Exception):
    """An approval step was refused. The refusal is recorded."""


class ServiceError(Exception):
    """The service cannot start, for example because the data has not been loaded."""


@dataclass(frozen=True)
class Answer:
    question_id: str
    outcome: str  # ALLOW, DENY, NEEDS_APPROVAL or FAILED
    rule_id: str
    reason: str
    control_id: str
    control_name: str
    columns: tuple[str, ...] | None = None
    rows: list[tuple[Any, ...]] | None = None
    truncated: bool = False
    approval_id: str = ""  # set when the query is held for a person
    sql: str = ""  # the SQL as submitted, so a person can see what was asked of the data


class Service:
    def __init__(self, settings: Settings, clock: Callable[[], str] | None = None) -> None:
        if not (settings.serving_db.exists() and settings.bundle.exists()):
            raise ServiceError("The data is not loaded. Run: python -m governed_sql.pipeline")
        bundle = json.loads(settings.bundle.read_text(encoding="utf-8"))
        self.settings = settings
        self._views = bundle["views"]
        self._controls = bundle["controls"]
        self.store = Store(settings.records_db, clock=clock)

    def ask(self, user: str, role: str, sql: str, question_id: str | None = None,
            reviewed_against: str | None = None) -> Answer:
        return dataclasses.replace(self._ask(user, role, sql, question_id, reviewed_against), sql=sql)

    def _ask(self, user: str, role: str, sql: str, question_id: str | None, reviewed_against: str | None) -> Answer:
        question_id = question_id or uuid.uuid4().hex[:12]
        decision = decide(role, sql, self._views, self._controls, dialect=self.settings.dialect)
        if decision.outcome == "ALLOW" and reviewed_against and self.settings.review_enabled:
            decision = self._review(decision, reviewed_against, sql, user, role)
        if decision.outcome != "ALLOW":
            self._record(user, role, question_id, sql, decision, decision.outcome)
            answer = self._answer(question_id, decision)
            if decision.outcome == "NEEDS_APPROVAL" and decision.sql:
                approval_id = self.store.add_approval(
                    requester=user, role=role, question_id=question_id, submitted_sql=sql, checked_sql=decision.sql,
                    rule_id=decision.rule_id, ttl_seconds=self.settings.approval_ttl_seconds)
                self._step("approval_requested", user, role, approval_id, "NEEDS_APPROVAL", decision.rule_id,
                           decision.control_id, sql, decision.sql)
                answer = dataclasses.replace(answer, approval_id=approval_id)
            return answer
        assert decision.sql is not None
        try:
            result = executor.run(self.settings, decision.sql)
        except ExecutionError as error:
            self._record(user, role, question_id, sql, decision, "FAILED")
            return self._answer(question_id, decision, outcome="FAILED", reason=str(error))
        self._record(user, role, question_id, sql, decision, "ALLOW", len(result.rows))
        return self._answer(question_id, decision, result)

    def question(self, user: str, role: str, text: str) -> Answer:
        """A question in words: the configured source writes the SQL, then `ask` treats it like any other SQL."""
        stopped = decide_request(role, text, self._controls)
        if stopped is not None:
            question_id = uuid.uuid4().hex[:12]
            self._record(user, role, question_id, text, stopped, "DENY")
            return self._answer(question_id, stopped)
        if self.settings.sql_source == "provider":
            blocked = self._gate(user, role, "generate", self.settings.llm_model, text, text)
            if blocked is not None:
                return blocked
        try:
            sql = provider_sql(self.settings, self._views, text) if self.settings.sql_source == "provider" \
                else saved_sql(text)
        except Declined as declined:
            question_id = uuid.uuid4().hex[:12]
            self.store.record(event="ask", user=user, role=role, question_id=question_id, submitted_sql=text,
                              checked_sql=None, decision="DENY", rule_id="SOURCE", control_id=None)
            return Answer(question_id, "DENY", "SOURCE", str(declined), "", "", sql="")
        return self.ask(user, role, sql, reviewed_against=text if self.settings.sql_source == "provider" else None)

    def _gate(self, user: str, role: str, purpose: str, model: str, question: str, payload: str) -> Answer | None:
        """One policy decision per call to a model, recorded before the call. An Answer means the call was refused."""
        question_id = uuid.uuid4().hex[:12]
        refused = decide_ai_call(role, purpose, question, payload, self._controls)
        if refused is None:
            self.store.record(event=f"ai_call:{purpose}:{model}", user=user, role=role, question_id=question_id,
                              submitted_sql=payload, checked_sql=None, decision="ALLOW", rule_id="R7",
                              control_id=ai_call_controls(self._controls))
            return None
        self.store.record(event=f"ai_call:{purpose}:{model}", user=user, role=role, question_id=question_id,
                          submitted_sql=payload, checked_sql=None, decision="DENY", rule_id=refused.rule_id,
                          control_id=refused.control_id)
        return self._answer(question_id, refused)

    def _review(self, decision: Decision, question: str, sql: str, user: str = "", role: str = "") -> Decision:
        """The second model can only make an ALLOW stricter: a no, or no answer, holds it for a person."""
        blocked = self._gate(user, role, "review", self.settings.review_model, question, f"{question}\n{sql}")
        if blocked is not None:
            return dataclasses.replace(decision, outcome="NEEDS_APPROVAL", rule_id="REVIEW",
                                       reason=f"The reviewer was not called ({blocked.rule_id}: {blocked.reason}), "
                                              "so a person must look")
        try:
            review = review_sql(self.settings, self._views, question, sql)
        except SourceError as error:
            return dataclasses.replace(decision, outcome="NEEDS_APPROVAL", rule_id="REVIEW",
                                       reason=f"The reviewer gave no usable answer, so a person must look: {error}")
        if review.ok:
            return decision
        return dataclasses.replace(decision, outcome="NEEDS_APPROVAL", rule_id="REVIEW",
                                   reason=f"The reviewer doubts this SQL answers the question: {review.reason}")

    def _record(self, user: str, role: str, question_id: str, submitted: str, decision: Decision, outcome: str,
                row_count: int | None = None) -> None:
        self.store.record(event="ask", user=user, role=role, question_id=question_id, submitted_sql=submitted,
                          checked_sql=decision.sql, decision=outcome, rule_id=decision.rule_id,
                          control_id=decision.control_id, row_count=row_count)

    @staticmethod
    def _answer(question_id: str, decision: Decision, result: executor.Rows | None = None, outcome: str | None = None,
                reason: str | None = None) -> Answer:
        return Answer(question_id, outcome or decision.outcome, decision.rule_id, reason or decision.reason,
                      decision.control_id, decision.control_name,
                      result.columns if result else None, result.rows if result else None,
                      result.truncated if result else False)

    # --- approval: pending -> approved -> used, or rejected or expired (spec section 6)

    def pending(self) -> list[dict[str, Any]]:
        return self.store.pending()

    def open_requests(self) -> list[dict[str, Any]]:
        return self.store.open_requests()

    def approve(self, approval_id: str, user: str, role: str) -> None:
        request = self._open_request(approval_id, user, role, "approve", "pending")
        self._decide(request, user, role, "approved", "approval_approved")

    def reject(self, approval_id: str, user: str, role: str) -> None:
        request = self._open_request(approval_id, user, role, "reject", "pending")
        self._decide(request, user, role, "rejected", "approval_rejected")

    def release(self, approval_id: str, user: str, role: str) -> Answer:
        """Run an approved query once, for its requester, if its SQL is unchanged and the rules still allow it."""
        request = self._open_request(approval_id, user, role, "release", "approved")
        if user != request["requester"]:
            raise self._refuse(request, user, role, "release", "Only the requester can release this query")
        checked = str(request["checked_sql"])
        if hashlib.sha256(checked.encode("utf-8")).hexdigest() != request["sql_hash"]:
            raise self._refuse(request, user, role, "release", "The checked SQL has changed since it was approved")
        again = decide(request["role"], checked, self._views, self._controls, dialect=self.settings.dialect)
        if again.outcome == "DENY" or again.sql != checked:
            raise self._refuse(request, user, role, "release", "The rules no longer allow this SQL")
        if not self.store.transition(approval_id, "approved", "used", None):
            raise self._refuse(request, user, role, "release", "This request was already used")
        question_id = request["question_id"] or approval_id
        try:
            result = executor.run(self.settings, checked)
        except ExecutionError as error:
            self._step("release", user, role, approval_id, "FAILED", request["rule_id"], again.control_id,
                       request["submitted_sql"], checked, request["decided_by"])
            return Answer(question_id, "FAILED", request["rule_id"], str(error), again.control_id, again.control_name,
                          sql=request["submitted_sql"])
        self._step("release", user, role, approval_id, "ALLOW", request["rule_id"], again.control_id,
                   request["submitted_sql"], checked, request["decided_by"], len(result.rows))
        reason = f"Released after approval by {request['decided_by']}"
        released = self._answer(question_id, again, result, "ALLOW", reason)
        return dataclasses.replace(released, rule_id=request["rule_id"], sql=request["submitted_sql"])

    def _open_request(self, approval_id: str, user: str, role: str, action: str, needs: str) -> dict[str, Any]:
        request = self.store.get_approval(approval_id)
        if request is None:
            raise ApprovalError("There is no such request")
        if request["status"] in ("pending", "approved") and self.store.now() >= request["expires_at"]:
            if self.store.transition(approval_id, request["status"], "expired", None):
                self._step("approval_expired", user, role, approval_id, "DENY", request["rule_id"], None,
                           request["submitted_sql"], request["checked_sql"])
            raise self._refuse(request, user, role, action, "This request has expired")
        if request["status"] != needs:
            if needs == "approved":
                used = request["status"] == "used"
                message = "This request was already used" if used else "This request is not approved"
            else:
                message = "This request was already decided"
            raise self._refuse(request, user, role, action, message)
        return request

    def _decide(self, request: dict[str, Any], user: str, role: str, target: str, event: str) -> None:
        action = event.removeprefix("approval_")
        if role != "approver":
            raise self._refuse(request, user, role, action, "Only a user with the role approver can decide")
        if user == request["requester"]:
            raise self._refuse(request, user, role, action, "Nobody can decide their own request")
        if not self.store.transition(request["id"], "pending", target, user):
            raise self._refuse(request, user, role, action, "This request was already decided")
        self._step(event, user, role, request["id"], target.upper(), request["rule_id"], None,
                   request["submitted_sql"], request["checked_sql"], user)

    def _refuse(self, request: dict[str, Any], user: str, role: str, action: str, message: str) -> ApprovalError:
        self._step("approval_refused", user, role, request["id"], "DENY", "APPROVAL", None,
                   request["submitted_sql"], request["checked_sql"])
        return ApprovalError(f"{message} ({action})")

    def _step(self, event: str, user: str, role: str, approval_id: str, decision: str, rule_id: str,
              control_id: str | None, submitted: str, checked: str | None, approver: str | None = None,
              row_count: int | None = None) -> None:
        self.store.record(event=event, user=user, role=role, question_id=approval_id, submitted_sql=submitted,
                          checked_sql=checked, decision=decision, rule_id=rule_id, control_id=control_id,
                          approver=approver, row_count=row_count)
