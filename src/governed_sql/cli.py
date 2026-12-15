"""Command line: demo | list | ask <id> | question "<words>" | sql "<SQL>" | verify-audit
and the approval steps: pending | approve <id> | reject <id> | release <id>  (run with `python -m governed_sql.cli`).

The web page (ui.py) is the interface; this is the same service for tests and scripts. Every command goes through the
service, so it has no way round the rules.
Exit codes: 0 answered, 1 refused or held, 2 could not run.
"""
import argparse
import json
import sys
from pathlib import Path

from governed_sql.config import ROOT, ConfigError, Settings, load_settings
from governed_sql.service import Answer, ApprovalError, Service, ServiceError
from governed_sql.sources import SourceError
from governed_sql.store import AuditError, Store

QUESTIONS = ROOT / "examples" / "questions.json"
DEMO = ("customers-by-country", "sales-by-country", "delete-invoices")


def _questions() -> dict[str, dict[str, str]]:
    return {q["id"]: q for q in json.loads(Path(QUESTIONS).read_text(encoding="utf-8"))}


def _show(answer: Answer) -> int:
    print(f"{answer.outcome} (rule {answer.rule_id}, control {answer.control_id}) [{answer.question_id}]")
    if answer.rows is None:
        print(f"  {answer.reason}")
        if answer.approval_id:
            print(f"  Held for a person: approval {answer.approval_id}. An approver runs: approve {answer.approval_id}")
        return 1 if answer.outcome in ("DENY", "NEEDS_APPROVAL") else 2
    if answer.reason.startswith("Released"):
        print(f"  {answer.reason}")
    print("  " + " | ".join(answer.columns or ()))
    for row in answer.rows:
        print("  " + " | ".join(str(v) for v in row))
    if answer.truncated:
        print("  (more rows exist than the row limit allows)")
    return 0


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(prog="governed_sql")
    parser.add_argument("command", choices=["demo", "ask", "question", "sql", "list", "verify-audit", "pending",
                                            "approve", "reject", "release"])
    parser.add_argument("value", nargs="?", help="a saved id (ask), words (question), SQL text (sql) or an approval id")
    parser.add_argument("--role", default="analyst")
    parser.add_argument("--user", default="cli")
    args = parser.parse_args(argv)
    saved = _questions()
    if args.command == "list":
        for q in saved.values():
            print(f"{q['id']:<22} {q['question']}")
        return 0
    try:
        settings = settings or load_settings()
        if args.command == "verify-audit":
            result = Store(settings.records_db).verify()
            print("Audit chain intact." if result.ok else f"Audit chain BROKEN at record {result.first_bad_id}: "
                  f"{result.problem}.")
            print(f"{result.records} records checked.")
            return 0 if result.ok else 1
        service = Service(settings)
        if args.command == "pending":
            for request in service.pending():
                print(f"{request['id']}  by {request['requester']}  until {request['expires_at']}")
                print(f"    {request['submitted_sql'][:100]}")
            return 0
        if args.command in ("approve", "reject", "release"):
            if not args.value:
                parser.error(f"{args.command} needs an approval id")
            if args.command == "release":
                return _show(service.release(args.value, args.user, args.role))
            getattr(service, args.command)(args.value, args.user, args.role)
            print(f"Request {args.value}: {dict(approve='approved', reject='rejected')[args.command]} by {args.user}.")
            return 0
        if args.command == "demo":
            print("Three questions through the same service: one answered, one held for a person, one refused.\n")
            codes = []
            for question_id in DEMO:
                q = saved[question_id]
                print(f"Q: {q['question']}\n   {q['sql']}")
                codes.append(_show(service.ask(args.user, q["role"], q["sql"], q["id"])))
                print()
            return 0 if codes == [0, 1, 1] else 2
        if not args.value:
            parser.error(f"{args.command} needs a value")
        if args.command == "ask":
            if args.value not in saved:
                print(f"Unknown question. Saved questions: {', '.join(saved)}", file=sys.stderr)
                return 2
            q = saved[args.value]
            return _show(service.ask(args.user, q["role"], q["sql"], q["id"]))
        if args.command == "question":
            return _show(service.question(args.user, args.role, args.value))
        return _show(service.ask(args.user, args.role, args.value))
    except ApprovalError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (ConfigError, ServiceError, AuditError, SourceError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
