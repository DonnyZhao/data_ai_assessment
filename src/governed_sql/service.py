"""The one entry point. Every question, from a person, a saved answer or a model, goes through `ask`.

Order: decide (rules) -> run (only if allowed) -> record -> return. If the record cannot be written, no rows are
returned. Nothing outside this function reaches the data.
"""
import dataclasses
import json
import uuid
from dataclasses import dataclass
from typing import Any

from governed_sql import executor
from governed_sql.config import Settings
from governed_sql.executor import ExecutionError
from governed_sql.policy import Decision, ai_call_controls, decide, decide_ai_call, decide_request
from governed_sql.sources import Declined, SourceError, provider_sql, review_sql, saved_sql
from governed_sql.store import Store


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
    sql: str = ""  # the SQL as submitted, so a person can see what was asked of the data


class Service:
    def __init__(self, settings: Settings) -> None:
        if not (settings.serving_db.exists() and settings.bundle.exists()):
            raise ServiceError("The data is not loaded. Run: python -m governed_sql.pipeline")
        bundle = json.loads(settings.bundle.read_text(encoding="utf-8"))
        self.settings = settings
        self._views = bundle["views"]
        self._controls = bundle["controls"]
        self.store = Store(settings.records_db)

    def ask(self, user: str, role: str, sql: str, question_id: str | None = None,
            reviewed_against: str | None = None) -> Answer:
        return dataclasses.replace(self._ask(user, role, sql, question_id, reviewed_against), sql=sql)

    def _ask(self, user: str, role: str, sql: str, question_id: str | None, reviewed_against: str | None) -> Answer:
        question_id = question_id or uuid.uuid4().hex[:12]
        decision = decide(role, sql, self._views, self._controls)
        if decision.outcome == "ALLOW" and reviewed_against and self.settings.review_enabled:
            decision = self._review(decision, reviewed_against, sql, user, role)
        if decision.outcome != "ALLOW":
            self._record(user, role, question_id, sql, decision, decision.outcome)
            return self._answer(question_id, decision)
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
            return dataclasses.replace(decision, outcome="NEEDS_APPROVAL", rule_id="REVIEW", sql=None,
                                       reason=f"The reviewer was not called ({blocked.rule_id}: {blocked.reason}), "
                                              "so a person must look")
        try:
            review = review_sql(self.settings, self._views, question, sql)
        except SourceError as error:
            return dataclasses.replace(decision, outcome="NEEDS_APPROVAL", rule_id="REVIEW", sql=None,
                                       reason=f"The reviewer gave no usable answer, so a person must look: {error}")
        if review.ok:
            return decision
        return dataclasses.replace(decision, outcome="NEEDS_APPROVAL", rule_id="REVIEW", sql=None,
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
