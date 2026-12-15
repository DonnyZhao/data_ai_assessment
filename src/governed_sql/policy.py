"""A request becomes facts, Cedar decides, and the answer names the rule and its control.

Cedar (`rules.cedar`) holds every decision. This module supplies facts and reads the answer. It fails closed: when
the SQL cannot be analysed, the rules cannot be read, or Cedar reports an error, the answer is DENY under R5.
The query text itself is never given to Cedar, only counts, names and the role.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cedarpy

from governed_sql.analysis import Analysis, AnalysisError, Views, analyze, asks_to_change_data, contains_personal_data

RULES_FILE = Path(__file__).with_name("rules.cedar")
REFUSALS = ("R8", "R9", "R1", "R2", "R4", "R3", "R5", "R10")  # the order the spec checks them in
VALID_TAGS = ("public", "confidential", "personal")
Controls = Mapping[str, Mapping[str, Any]]


@dataclass(frozen=True)
class Decision:
    outcome: str  # ALLOW, DENY or NEEDS_APPROVAL
    rule_id: str
    reason: str
    control_id: str
    control_name: str
    source_url: str
    sql: str | None  # the checked text to run; set only for ALLOW and NEEDS_APPROVAL
    sensitive: tuple[str, ...] = ()


def decide(role: str, sql: str, views: Views, controls: Controls, rules: str | None = None,
           dialect: str = "duckdb") -> Decision:
    try:
        analysis = analyze(sql, views, dialect)
    except AnalysisError:
        return _decision("DENY", "R5", None, controls)
    try:
        policies = RULES_FILE.read_text(encoding="utf-8") if rules is None else rules
        facts = _facts(role, analysis, views)
        refused = _ask("run", facts, policies)
        if refused is not None:
            rule = next((r for r in REFUSALS if r in refused), "R5")
            return _decision("DENY", rule, None, controls)
        held = _ask("run_without_approval", facts, policies)
    except Exception:  # an unreadable rules file or any engine failure is a refusal
        return _decision("DENY", "R5", None, controls)
    if held is None:
        return _decision("ALLOW", "R7", analysis.sql, controls)
    if "R6" in held:
        return _decision("NEEDS_APPROVAL", "R6", analysis.sql, controls, sensitive=tuple(sorted(analysis.sensitive)))
    return _decision("DENY", "R5", None, controls)


def decide_request(role: str, question: str, controls: Controls, rules: str | None = None) -> Decision | None:
    """Rules that read the request, before any SQL exists. None means nothing in the words stops it."""
    facts = {"role": role, "statements": 1, "read_only": True, "unreadable_tables": 0, "functions": [],
             "untagged_columns": 0, "checkable": True, "sensitive": 0,
             "asks_to_change_data": asks_to_change_data(question), "never_true": False}
    try:
        refused = _ask("run", facts, RULES_FILE.read_text(encoding="utf-8") if rules is None else rules)
    except Exception:  # an unreadable rules file or any engine failure is a refusal
        return _decision("DENY", "R5", None, controls)
    if refused is None:
        return None
    return _decision("DENY", next((r for r in ("R8", "R9") if r in refused), "R5"), None, controls)


AI_CALL_RULES = ("R8", "R9", "R11")  # the rules that govern a call to a model


def ai_call_controls(controls: Controls) -> str | None:
    """The controls, from the policy seed, that govern a call to a model, as one comma-separated text.

    None when the catalogue lacks any of them: then no call may be made, because nothing could be named as its control.
    """
    if not all(rule in controls and controls[rule].get("control_id") for rule in AI_CALL_RULES):
        return None
    return ",".join(sorted({controls[rule]["control_id"] for rule in AI_CALL_RULES}))


def decide_ai_call(role: str, purpose: str, question: str, payload: str, controls: Controls,
                   rules: str | None = None) -> Decision | None:
    """The decision on one call to a model, taken before it is made. None means the call may go ahead.

    `payload` is everything the person or the model added to the prompt: the question, and for a review the SQL.
    """
    if ai_call_controls(controls) is None:  # the catalogue is read first
        return _decision("DENY", "R5", None, controls)
    facts = {"role": role, "purpose": purpose, "asks_to_change_data": asks_to_change_data(question),
             "has_personal_data": contains_personal_data(payload)}
    try:
        refused = _ask("call_llm", facts, RULES_FILE.read_text(encoding="utf-8") if rules is None else rules)
    except Exception:  # an unreadable rules file or any engine failure is a refusal
        return _decision("DENY", "R5", None, controls)
    if refused is None:
        return None
    return _decision("DENY", next((r for r in ("R8", "R9", "R11") if r in refused), "R5"), None, controls)


def _facts(role: str, analysis: Analysis, views: Views) -> dict[str, Any]:
    untagged = 0
    for name in analysis.columns:
        view, column = name.rsplit(".", 1)
        if views[view][column].get("classification") not in VALID_TAGS:
            untagged += 1
    return {
        "role": role,
        "statements": analysis.statements,
        "read_only": analysis.read_only,
        "unreadable_tables": len(analysis.tables - views.keys()),
        "functions": sorted(analysis.functions),
        "untagged_columns": untagged,
        "checkable": analysis.problem is None,
        "sensitive": len(analysis.sensitive),
        "asks_to_change_data": False,
        "never_true": analysis.never_true,
    }


def _ask(action: str, facts: dict[str, Any], policies: str) -> set[str] | None:
    """None when the action is permitted; otherwise the rule ids that stopped it (empty means no rule permits it)."""
    request = {"principal": 'User::"caller"', "action": f'Action::"{action}"', "resource": 'Query::"q"',
               "context": facts}
    result = cedarpy.is_authorized(request, policies, [])
    diagnostics = result.diagnostics
    if diagnostics.errors:
        raise RuntimeError("the rules reported an error")
    if result.allowed:
        return None
    return {diagnostics.id_annotations_by_reason[reason] for reason in diagnostics.reasons
            if reason in diagnostics.id_annotations_by_reason}


def _decision(outcome: str, rule: str, sql: str | None, controls: Controls, sensitive: tuple[str, ...] = (),
              note: str = "") -> Decision:
    entry = controls.get(rule)
    if entry is None:
        if rule != "R5":  # a rule with no catalogue entry is refused
            return _decision("DENY", "R5", None, controls, note=f"{rule} has no catalogue entry")
        return Decision("DENY", "R5", f"The query could not be checked. {note}".strip(), "", "", "", None)
    reason = f"{entry['reason']}. {note}".strip() if note else str(entry["reason"])
    return Decision(outcome, rule, reason, str(entry["control_id"]), str(entry["control_name"]),
                    str(entry["source_url"]), sql, sensitive)
