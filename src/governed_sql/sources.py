"""Where SQL comes from. Whatever a source returns is untrusted: the service sends it through the same rules.

`saved` needs nothing: it looks the question up in `examples/questions.json`. `provider` asks one OpenAI-compatible
endpoint (hosted, local or a gateway). The prompt holds names, tags and definitions, never data values. A failure is an
error, not a silent fallback to another source.
"""
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from governed_sql.config import ROOT, Settings

QUESTIONS = ROOT / "examples" / "questions.json"
FENCE = re.compile(r"```(?:sql)?\s*\n?(.*?)```", re.DOTALL | re.IGNORECASE)
SYSTEM = (
    "You write one read-only DuckDB SQL query that answers the user's question, using only the tables and columns "
    "listed. Reply with the SQL only. Use the plain table names (no schema). Use whatever columns the question needs: "
    "the classification beside each column is for information, and the service decides separately what may run. "
    "Never write anything but a single SELECT.")


class SourceError(Exception):
    """No SQL could be obtained. The message never contains the key."""


def build_prompt(views: dict[str, dict[str, dict[str, Any]]], question: str) -> list[dict[str, str]]:
    lines = []
    for view, columns in sorted(views.items()):
        lines.append(f"table {view.split('.')[-1]}:")
        for name, meta in columns.items():
            lines.append(f"  - {name} ({meta.get('classification', '?')}): {meta.get('description', '')}")
    return [{"role": "system", "content": SYSTEM + "\n\n" + "\n".join(lines)},
            {"role": "user", "content": question}]


def extract_sql(text: str) -> str:
    found = FENCE.search(text)
    sql = (found.group(1) if found else text).strip()
    if not sql:
        raise SourceError("The provider returned no SQL")
    return sql


def saved_sql(question: str) -> str:
    wanted = " ".join(question.lower().split())
    for entry in json.loads(Path(QUESTIONS).read_text(encoding="utf-8")):
        if wanted in (entry["id"], " ".join(entry["question"].lower().split())):
            return str(entry["sql"])
    raise SourceError("There is no saved answer for this question. Set GOVSQL_SQL_SOURCE=provider in .env.local "
                      "to have a model write the SQL.")


def provider_sql(settings: Settings, views: dict[str, dict[str, dict[str, Any]]], question: str) -> str:
    body = json.dumps({"model": settings.llm_model, "temperature": 0,
                       "messages": build_prompt(views, question)}).encode()
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    request = urllib.request.Request(settings.llm_base_url.rstrip("/") + "/chat/completions",  # noqa: S310
                                     data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=settings.llm_timeout_seconds) as response:  # noqa: S310
            payload = json.loads(response.read())
        return extract_sql(payload["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as error:
        raise SourceError(f"The provider refused the request (HTTP {error.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SourceError("The provider could not be reached") from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise SourceError("The provider returned an answer in an unexpected shape") from None
