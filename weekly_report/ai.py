"""Optional AI draft of the "what changed" slide. Off unless --ai is passed.

Uses plain HTTP. Looks for ANTHROPIC_API_KEY first, then GEMINI_API_KEY, in the
environment or in a .env file in the folder you run from. Any failure returns
None and the rule based bullets are used instead, so a missing key or a failed
call never breaks the report. The reason is added to notes.

Only the computed facts are sent (the week, the spend sentences, the enquiry
count and the campaign totals). The raw CSVs and the enquiry names and
messages never leave the machine.
"""

from __future__ import annotations

import os
from pathlib import Path

import requests

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_BULLETS = 8

PROMPT = """You write the "what changed" slide of a weekly marketing report for a B2B software company.
Use only the facts below. Write four to six short bullets in plain words a non marketer understands.
No jargon, no em dashes, no emojis, no headings. One line per bullet, starting with a hyphen.
Say the number and the direction for each change. If there were no genuine enquiries, say so in words.

Facts:
{facts}
"""


def load_env_file(path: str | Path = ".env") -> list[str]:
    """Read KEY=VALUE lines from a .env file into the environment. Values already set win. Returns the names added."""
    added = []
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return added
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.replace("export ", "", 1).strip()
        value = value.strip().strip('"').strip("'")
        if name and value and not os.environ.get(name):
            os.environ[name] = value
            added.append(name)
    return added


def _facts_text(report: dict) -> str:
    lines = [f"Week: {report['week_label']}"]
    lines += report["spend_lines"]
    lines.append(report["enquiry_sentence"])
    for c in report["campaigns"][:8]:
        pct = report["pct"](c["spend"], c["last_spend"])
        lines.append(f"Campaign {c['campaign']} ({c['platform']}): spend {c['spend']:.0f}, clicks {c['clicks']:.0f}, spend change {pct}")
    return "\n".join(lines)


def _bullets(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip().lstrip("-*").strip()
        if line:
            out.append(line)
    return out[:MAX_BULLETS]


def _problem(response) -> str:
    """The reason an API gave for turning the call down, in one line, without the key."""
    try:
        detail = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = response.reason or "no reason given"
    return f"HTTP {response.status_code}: {' '.join(str(detail).split())[:200]}"


def _ask_claude(prompt: str, key: str, timeout: int) -> tuple[list[str], str] | str:
    model = os.environ.get("ANTHROPIC_MODEL") or ANTHROPIC_MODEL
    response = requests.post(
        ANTHROPIC_URL,
        headers={
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "anthropic-beta": "server-side-fallback-2026-07-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            # The model thinks before it writes and the thinking counts against this limit,
            # so it is set well above the few hundred tokens the bullets need.
            "max_tokens": 4096,
            "fallbacks": "default",
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=timeout,
    )
    if not response.ok:
        return _problem(response)
    data = response.json()
    stop = data.get("stop_reason")
    if stop == "refusal":
        return "the model declined to answer"
    if stop == "max_tokens":
        return "the reply was cut short"
    text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
    bullets = _bullets(text)
    return (bullets, f"Drafted by {data.get('model') or model}") if bullets else "the reply had no bullets"


def _ask_gemini(prompt: str, key: str, timeout: int) -> tuple[list[str], str] | str:
    model = os.environ.get("GEMINI_MODEL") or GEMINI_MODEL
    response = requests.post(
        GEMINI_URL.format(model=model),
        headers={"x-goog-api-key": key, "content-type": "application/json"},
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=timeout,
    )
    if not response.ok:
        return _problem(response)
    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        return "the model returned no answer"
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    bullets = _bullets(text)
    return (bullets, f"Drafted by {data.get('modelVersion') or model}") if bullets else "the reply had no bullets"


def draft_what_changed(report: dict, timeout: int = 120, notes: list[str] | None = None) -> tuple[list[str], str] | None:
    """Return (bullets, "Drafted by <model>"), or None when no key is set or the call fails."""
    notes = notes if notes is not None else []
    load_env_file()
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not anthropic_key and not gemini_key:
        notes.append("--ai was passed but neither ANTHROPIC_API_KEY nor GEMINI_API_KEY is set, so the rule based bullets were used.")
        return None
    prompt = PROMPT.format(facts=_facts_text(report))
    try:
        result = _ask_claude(prompt, anthropic_key, timeout) if anthropic_key else _ask_gemini(prompt, gemini_key, timeout)
    except requests.RequestException as error:
        result = f"could not reach the service ({type(error).__name__})"
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        result = f"the reply was not in the expected shape ({type(error).__name__})"
    if isinstance(result, str):
        notes.append(f"AI draft skipped: {result}. The rule based bullets were used.")
        return None
    return result
