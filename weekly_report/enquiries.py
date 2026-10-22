"""Decide which enquiries are genuine, using the rules in definitions.yaml.

An enquiry is genuine when all three hold:
1. the message has none of the reject words (job, resume, guest post ...)
2. the message mentions at least one of the must-mention words (fleet, demo, pricing ...)
3. the designation contains an allowlisted word (director, head, vp ...), when required
"""

from __future__ import annotations

import re


def _has_any(text: str, words: list[str]) -> str | None:
    """Return the first word found in text as a whole word or phrase, else None."""
    lowered = (text or "").lower()
    for word in words or []:
        word = str(word).lower().strip()
        if not word:
            continue
        if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", lowered):
            return word
    return None


def judge(enquiry: dict, definitions: dict) -> tuple[bool, str]:
    """Return (is_genuine, reason in plain words)."""
    rules = definitions.get("genuine_enquiry") or {}
    message = enquiry.get("message", "")
    designation = enquiry.get("designation", "")

    hit = _has_any(message, rules.get("message_reject_if_any"))
    if hit:
        return False, f"message mentions '{hit}'"

    must = rules.get("message_must_mention_any") or []
    if must and not _has_any(message, must):
        return False, "message does not mention anything we sell"

    if rules.get("designation_required", True):
        allow = rules.get("designation_allowlist") or []
        if not designation.strip():
            return False, "no designation given"
        if allow and not _has_any(designation, allow):
            return False, f"designation '{designation}' is not a buyer role"

    return True, "buyer role, asks about what we sell"


def classify(enquiries: list[dict], definitions: dict) -> list[dict]:
    """Add 'genuine' and 'reason' to every enquiry. Returns a new list."""
    out = []
    for enquiry in enquiries:
        genuine, reason = judge(enquiry, definitions)
        row = dict(enquiry)
        row["genuine"] = genuine
        row["reason"] = reason
        out.append(row)
    return out


def enquiries_in_words(count: int, previous: int) -> str:
    """The sentence that goes on the slide. Never a column of zeros."""
    if count == 0 and previous == 0:
        return "No genuine enquiries this week, and none last week."
    if count == 0:
        return f"No genuine enquiries this week. Last week had {previous}."
    noun = "enquiry" if count == 1 else "enquiries"
    if previous == 0:
        return f"{count} genuine {noun} this week. Last week had none."
    return f"{count} genuine {noun} this week, {previous} last week."
