"""Where SQL comes from. Whatever a source returns is untrusted: the service sends it through the same rules.

`saved` needs nothing: it looks the question up in `examples/questions.json`. `provider` asks one OpenAI-compatible
endpoint (hosted, local or a gateway). The prompt holds names, tags and definitions, never data values. A failure is an
error, not a silent fallback to another source.
"""
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from governed_sql.config import ROOT, Settings

QUESTIONS = ROOT / "examples" / "questions.json"
FENCE = re.compile(r"```(?:[a-z]+\n|\s*)(.*?)```", re.DOTALL | re.IGNORECASE)
SYSTEM = (
    "You write one read-only DuckDB SQL query that answers the user's question, using only the tables and columns "
    "listed. Reply with the SQL only. Use the plain table names (no schema). Use whatever columns the question needs: "
    "the classification beside each column is for information, and the service decides separately what may run. "
    "Never write anything but a single SELECT. If the question asks to change, delete or add data, or cannot be "
    "answered by reading these tables, do not invent a query: reply exactly CANNOT_ANSWER: followed by a short reason.")


class SourceError(Exception):
    """No SQL could be obtained. The message never contains the key."""


class Declined(SourceError):
    """The model said the question cannot be answered by a read-only query. That is a refusal, not an error."""


def build_prompt(views: dict[str, dict[str, dict[str, Any]]], question: str,
                 dialect: str = "DuckDB") -> list[dict[str, str]]:
    lines = []
    for view, columns in sorted(views.items()):
        lines.append(f"table {view.split('.')[-1]}:")
        for name, meta in columns.items():
            lines.append(f"  - {name} ({meta.get('classification', '?')}): {meta.get('description', '')}")
    return [{"role": "system", "content": SYSTEM.replace("DuckDB", dialect) + "\n\n" + "\n".join(lines)},
            {"role": "user", "content": question}]


def extract_sql(text: str) -> str:
    if text.strip().upper().startswith("CANNOT_ANSWER"):
        reason = text.strip().partition(":")[2].strip() or "no reason given"
        raise Declined(f"The model could not write a read-only query for this: {reason}")
    found = FENCE.search(text)
    sql = (found.group(1) if found else text).strip()
    if not sql:
        raise SourceError("The provider returned no SQL")
    return sql


def saved_questions() -> list[dict[str, str]]:
    return [dict(entry) for entry in json.loads(Path(QUESTIONS).read_text(encoding="utf-8"))]


def saved_sql(question: str) -> str:
    wanted = " ".join(question.lower().split())
    for entry in saved_questions():
        if wanted in (entry["id"], " ".join(entry["question"].lower().split())):
            return str(entry["sql"])
    raise SourceError("There is no saved answer for this question. Set GOVSQL_SQL_SOURCE=provider in .env.local "
                      "to have a model write the SQL.")


def _chat(base_url: str, model: str, key: str, timeout: int, messages: list[dict[str, str]], who: str) -> str:
    """One call to an OpenAI-compatible endpoint. Errors never contain the key."""
    body = json.dumps({"model": model, "temperature": 0, "messages": messages}).encode()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(base_url.rstrip("/") + "/chat/completions",  # noqa: S310
                                     data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            payload = json.loads(response.read())
        return str(payload["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as error:
        raise SourceError(f"The {who} refused the request (HTTP {error.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SourceError(f"The {who} could not be reached") from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise SourceError(f"The {who} returned an answer in an unexpected shape") from None


def provider_sql(settings: Settings, views: dict[str, dict[str, dict[str, Any]]], question: str) -> str:
    reply = _chat(settings.llm_base_url, settings.llm_model, settings.llm_api_key, settings.llm_timeout_seconds,
                  build_prompt(views, question, settings.dialect_name), "provider")
    return extract_sql(reply)


REVIEW_SYSTEM = (
    "You review SQL that another model wrote for a business question. Check that the SQL answers the question as "
    "asked: the right tables, columns, filters, joins, grouping and units. Do not judge access or safety; other "
    "controls do that. Reply with JSON only: {\"verdict\": \"OK\" or \"REJECT\", \"reason\": \"one sentence\"}.")


@dataclass(frozen=True)
class Review:
    ok: bool
    reason: str


def parse_review(text: str) -> Review:
    found = FENCE.search(text)
    try:
        data = json.loads((found.group(1) if found else text).strip())
        verdict = str(data["verdict"]).strip().upper()
    except (ValueError, KeyError, TypeError):
        raise SourceError("The reviewer's answer was not in the expected form") from None
    if verdict not in ("OK", "REJECT"):
        raise SourceError("The reviewer's verdict was neither OK nor REJECT")
    return Review(verdict == "OK", str(data.get("reason", "")).strip())


def review_sql(settings: Settings, views: dict[str, dict[str, dict[str, Any]]], question: str, sql: str) -> Review:
    """Ask the second model whether the SQL answers the question. It sees names and definitions, never data."""
    messages = build_prompt(views, question, settings.dialect_name)
    messages[0] = {"role": "system", "content": REVIEW_SYSTEM + "\n\n" + messages[0]["content"].split("\n\n", 1)[1]}
    messages[1] = {"role": "user", "content": f"Question: {question}\n\nSQL:\n{sql}"}
    return parse_review(_chat(settings.review_base_url, settings.review_model, settings.review_api_key,
                              settings.review_timeout_seconds, messages, "reviewer"))
