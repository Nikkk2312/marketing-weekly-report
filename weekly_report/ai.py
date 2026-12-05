"""Optional AI draft of the "what changed" slide. Off unless --ai is passed.

Uses plain HTTP. Looks for ANTHROPIC_API_KEY first, then GEMINI_API_KEY, in the
environment or in a .env file in the folder you run from. Any failure returns
None and the rule based bullets are used instead, so a missing key or a failed
call never breaks the report. The reason is added to notes.

Only the computed facts are sent (the week, the spend sentences, the enquiry
count and the campaign totals). The raw CSVs and the enquiry names and
messages never leave the machine.

Care taken with the settings:

- Only the four names in SETTINGS are read from a .env file. Every other line
  is ignored, so a stray or planted .env cannot set a proxy, a module path or
  anything else for the process.
- Nothing is written to the environment. The values are passed to the code
  that makes the call and go nowhere else.
- A model name goes into a request address, so it must be letters, digits,
  dots and hyphens only.
- A key is never printed. If a service repeats it in an error, it is cut out.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import requests

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_BULLETS = 8

# The only names this module reads, from the environment or from a .env file.
SETTINGS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_MODEL", "GEMINI_MODEL")
MODEL_NAME = re.compile(r"[A-Za-z0-9.\-]{1,100}")
HIDDEN = "[key hidden]"

PROMPT = """You write the "what changed" slide of a weekly marketing report for a B2B software company.
Use only the facts below. Write four to six short bullets in plain words a non marketer understands.
No jargon, no em dashes, no emojis, no headings. One line per bullet, starting with a hyphen.
Say the number and the direction for each change. If there were no genuine enquiries, say so in words.

Facts:
{facts}
"""


def read_env_file(path: str | Path = ".env") -> dict[str, str]:
    """Return the settings in SETTINGS that a .env file gives a value for.

    Every other line in the file is ignored, and nothing is written to the
    environment. A file that is missing or cannot be read gives an empty dict.
    """
    found: dict[str, str] = {}
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return found
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name.startswith("export "):
            name = name[len("export "):].strip()
        value = value.strip().strip('"').strip("'").strip()
        if name in SETTINGS and value:
            found[name] = value
    return found


def read_settings(env_file: str | Path = ".env") -> dict[str, str]:
    """The settings to use: the environment first, then the .env file. Only the names in SETTINGS, only those with a value."""
    from_file = read_env_file(env_file)
    settings = {}
    for name in SETTINGS:
        value = (os.environ.get(name) or "").strip() or from_file.get(name, "")
        if value:
            settings[name] = value
    return settings


def valid_model_name(name: str) -> bool:
    """True when the name is safe to put in a request address: letters, digits, dots and hyphens, 100 at most."""
    return isinstance(name, str) and MODEL_NAME.fullmatch(name) is not None


def hide_keys(text: str, keys) -> str:
    """Cut every key out of a piece of text before it is shown to anyone."""
    for key in keys:
        if key:
            text = text.replace(key, HIDDEN)
    return text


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
    """The reason an API gave for turning the call down, in one line."""
    try:
        detail = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = response.reason or "no reason given"
    return f"HTTP {response.status_code}: {' '.join(str(detail).split())[:200]}"


def _answered_by(reported, asked_for: str) -> str:
    """The model name the service says answered, when it is a plain model name. Otherwise the one that was asked for."""
    return reported if valid_model_name(reported) else asked_for


def _ask_claude(prompt: str, key: str, model: str, timeout: int) -> tuple[list[str], str] | str:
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
    return (bullets, f"Drafted by {_answered_by(data.get('model'), model)}") if bullets else "the reply had no bullets"


def _ask_gemini(prompt: str, key: str, model: str, timeout: int) -> tuple[list[str], str] | str:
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
    return (bullets, f"Drafted by {_answered_by(data.get('modelVersion'), model)}") if bullets else "the reply had no bullets"


def draft_what_changed(report: dict, timeout: int = 120, notes: list[str] | None = None, env_file: str | Path = ".env") -> tuple[list[str], str] | None:
    """Return (bullets, "Drafted by <model>"), or None when no key is set, a setting is wrong or the call fails."""
    notes = notes if notes is not None else []
    settings = read_settings(env_file)
    anthropic_key, gemini_key = settings.get("ANTHROPIC_API_KEY"), settings.get("GEMINI_API_KEY")
    keys = (anthropic_key, gemini_key)
    if not anthropic_key and not gemini_key:
        notes.append("--ai was passed but neither ANTHROPIC_API_KEY nor GEMINI_API_KEY is set, so the rule based bullets were used.")
        return None

    if anthropic_key:
        ask, key, setting, default = _ask_claude, anthropic_key, "ANTHROPIC_MODEL", ANTHROPIC_MODEL
    else:
        ask, key, setting, default = _ask_gemini, gemini_key, "GEMINI_MODEL", GEMINI_MODEL
    model = settings.get(setting) or default
    if not valid_model_name(model):
        # The value is not repeated here, in case a key was pasted into the wrong setting.
        notes.append(f"AI draft skipped: {setting} is not a model name. Use letters, digits, dots and hyphens only, for example {default}. The rule based bullets were used.")
        return None

    prompt = PROMPT.format(facts=_facts_text(report))
    try:
        result = ask(prompt, key, model, timeout)
    except requests.RequestException as error:
        result = f"could not reach the service ({type(error).__name__})"
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        result = f"the reply was not in the expected shape ({type(error).__name__})"
    if isinstance(result, str):
        notes.append(hide_keys(f"AI draft skipped: {result}. The rule based bullets were used.", keys))
        return None
    bullets, source = result
    return [hide_keys(bullet, keys) for bullet in bullets], hide_keys(source, keys)
