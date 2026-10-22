"""Optional AI draft of the "what changed" slide. Off unless --ai is passed.

Uses plain HTTP. Looks for ANTHROPIC_API_KEY first, then GEMINI_API_KEY.
Any failure returns None and the rule based bullets are used instead, so a
missing key never breaks the report.
"""

from __future__ import annotations

import os

import requests

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

PROMPT = """You write the "what changed" slide of a weekly marketing report for a B2B software company.
Use only the facts below. Write four to six short bullets in plain words a non marketer understands.
No jargon, no em dashes, no emojis, no headings. One line per bullet, starting with a hyphen.
Say the number and the direction for each change. If there were no genuine enquiries, say so in words.

Facts:
{facts}
"""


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
    return out


def draft_what_changed(report: dict, timeout: int = 60) -> tuple[list[str], str] | None:
    """Return (bullets, provider name) or None when no key is set or the call fails."""
    prompt = PROMPT.format(facts=_facts_text(report))
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    gemini_key = os.environ.get("GEMINI_API_KEY")
    try:
        if anthropic_key:
            response = requests.post(
                ANTHROPIC_URL,
                headers={
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                    "anthropic-beta": "server-side-fallback-2026-07-01",
                    "content-type": "application/json",
                },
                json={
                    "model": ANTHROPIC_MODEL,
                    "max_tokens": 800,
                    "fallbacks": "default",
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("stop_reason") == "refusal":
                return None
            text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
            bullets = _bullets(text)
            return (bullets, f"Drafted by {ANTHROPIC_MODEL}") if bullets else None
        if gemini_key:
            response = requests.post(
                GEMINI_URL,
                headers={"x-goog-api-key": gemini_key, "content-type": "application/json"},
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            bullets = _bullets(text)
            return (bullets, f"Drafted by {GEMINI_MODEL}") if bullets else None
    except (requests.RequestException, KeyError, IndexError, ValueError) as error:
        print(f"AI draft skipped: {error}")
        return None
    return None
