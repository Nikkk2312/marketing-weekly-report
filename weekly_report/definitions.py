"""Load config/definitions.yaml with sensible defaults, and check it before anything is counted."""

from __future__ import annotations

from pathlib import Path

import yaml

from .errors import InputError

DEFAULTS = {
    "brand_line": "Prepared with marketing-weekly-report",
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
WORD_LISTS = ("message_must_mention_any", "message_reject_if_any", "designation_allowlist")


def _as_list(value, where: str, problems: list[str]) -> list[str]:
    """A list of words. One word on its own is accepted and treated as a list of one."""
    if value is None:
        return []
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, list) and all(isinstance(item, (str, int, float)) and not isinstance(item, bool) for item in value):
        return [str(item) for item in value if str(item).strip()]  # a blank entry would match everything
    problems.append(f"{where} must be a list of words, got {value!r}")
    return []


def check_definitions(data: dict, name: str = "definitions.yaml") -> dict:
    """Return the definitions with defaults filled in. Raises InputError naming every problem found."""
    problems: list[str] = []
    out = dict(DEFAULTS)
    out.update({key: value for key, value in data.items() if key not in ("sources", "genuine_enquiry")})

    for key in ("brand_line", "currency", "currency_symbol"):
        value = out[key]
        if isinstance(value, (dict, list)):
            problems.append(f"{key} must be text, got {value!r}")
        else:
            out[key] = "" if value is None else str(value)

    rounding = out["rounding"]
    if isinstance(rounding, bool) or not isinstance(rounding, int) or not 0 <= rounding <= 4:
        problems.append(f"rounding must be a whole number from 0 to 4, got {rounding!r}")

    out["campaigns_in_scope"] = _as_list(out["campaigns_in_scope"], "campaigns_in_scope", problems)
    out["next_week"] = _as_list(out["next_week"], "next_week", problems)

    sources = data.get("sources") or {}
    out["sources"] = dict(DEFAULTS["sources"])
    if isinstance(sources, dict):
        out["sources"].update({_source_key(key): str(value) for key, value in sources.items()})
    else:
        problems.append(f"sources must be a list of code: name pairs, got {sources!r}")

    rules = data.get("genuine_enquiry")
    merged = dict(DEFAULTS["genuine_enquiry"])
    if isinstance(rules, dict):
        merged.update(rules)
    elif rules is not None:
        problems.append(f"genuine_enquiry must be a block of settings, got {rules!r}")
    for key in WORD_LISTS:
        merged[key] = _as_list(merged[key], f"genuine_enquiry.{key}", problems)
    if not isinstance(merged["designation_required"], bool):
        problems.append(f"genuine_enquiry.designation_required must be true or false, got {merged['designation_required']!r}")
    out["genuine_enquiry"] = merged

    if problems:
        raise InputError(f"{name} needs fixing: " + "; ".join(problems) + ".")
    return out


def load_definitions(path: str | Path | None) -> dict:
    """Read the YAML file. With no path the built in defaults are used."""
    if not path:
        return check_definitions({})
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"Definitions file not found: {path.as_posix()}. Pass --definitions with the path to your definitions.yaml.") from None
    except (OSError, UnicodeDecodeError) as error:
        raise InputError(f"Could not read the definitions file {path.as_posix()}: {getattr(error, 'strerror', None) or error}. Save it as UTF-8 text.") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark is not None else ""
        raise InputError(f"{path.name} is not valid YAML{where}: {getattr(error, 'problem', None) or error}.") from None
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise InputError(f"{path.name} must be a list of settings such as 'currency: USD', not {type(data).__name__}.")
    return check_definitions(data, path.name)


def definition_warnings(definitions: dict) -> list[str]:
    """Things that are allowed but probably a mistake."""
    notes = []
    unknown = sorted(str(key) for key in definitions if key not in DEFAULTS)
    if unknown:
        notes.append(f"The definitions file has {'a setting' if len(unknown) == 1 else 'settings'} the tool does not use: {', '.join(unknown)}. Check the spelling.")
    unknown_rules = sorted(str(key) for key in definitions["genuine_enquiry"] if key not in DEFAULTS["genuine_enquiry"])
    if unknown_rules:
        notes.append(f"genuine_enquiry has {'a setting' if len(unknown_rules) == 1 else 'settings'} the tool does not use: {', '.join(unknown_rules)}. Check the spelling.")
    return notes


def _source_key(value) -> str:
    """google_ads, Google Ads and google-ads are the same source."""
    return "_".join(str(value or "").strip().lower().replace("-", " ").replace("_", " ").split())


def source_name(code: str, definitions: dict) -> str:
    """How a source value in enquiries.csv is shown in the report."""
    return definitions.get("sources", {}).get(_source_key(code), code)


def in_scope(campaign: str, definitions: dict) -> bool:
    """A campaign is in scope when the list is empty or its name starts with an entry (case does not matter)."""
    scope = definitions.get("campaigns_in_scope") or []
    if isinstance(scope, str):
        scope = [scope]
    if not scope:
        return True
    name = (campaign or "").strip().lower()
    return any(name.startswith(str(item).strip().lower()) for item in scope)
