"""Load config/definitions.yaml with sensible defaults."""

from __future__ import annotations

from pathlib import Path

import yaml

DEFAULTS = {
    "currency": "USD",
    "currency_symbol": "$",
    "rounding": 0,
    "campaigns_in_scope": [],
    "sources": {"google_ads": "Google Ads", "linkedin_ads": "LinkedIn", "website": "Website"},
    "genuine_enquiry": {
        "message_must_mention_any": [],
        "message_reject_if_any": [],
        "designation_allowlist": [],
        "designation_required": True,
    },
    "next_week": [],
}


def load_definitions(path: str | Path | None) -> dict:
    data = {}
    if path:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    out = dict(DEFAULTS)
    for key, value in data.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            merged = dict(out[key])
            merged.update(value)
            out[key] = merged
        else:
            out[key] = value
    return out


def in_scope(campaign: str, definitions: dict) -> bool:
    """A campaign is in scope when the list is empty or its name starts with an entry (case does not matter)."""
    scope = definitions.get("campaigns_in_scope") or []
    if not scope:
        return True
    name = (campaign or "").strip().lower()
    return any(name.startswith(str(item).strip().lower()) for item in scope)
