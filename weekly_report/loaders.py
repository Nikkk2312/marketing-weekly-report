"""Read Google Ads and LinkedIn Campaign Manager CSV exports into one shape.

Every row becomes {platform, campaign, date, impressions, clicks, cost, conversions}.
Column names are matched case insensitively against the alias lists below, so
the raw export works without renaming anything.
"""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

ALIASES = {
    "campaign": ["campaign", "campaign name", "campaign_name"],
    "date": ["date", "day", "start date (in utc)", "start date", "report date"],
    "impressions": ["impressions", "impr.", "impr", "searches"],
    "clicks": ["clicks", "link clicks"],
    "cost": ["cost", "spend", "total spent", "amount spent", "cost (usd)", "cost (inr)", "spend (usd)"],
    "conversions": ["conversions", "conv.", "leads", "results", "all conv."],
}

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%b %d, %Y", "%d %b %Y", "%Y/%m/%d")


def detect_date_format(values: list[str]) -> str | None:
    """Work out whether slash dates in a file are day first or month first.

    Looks at every value: if any first part is over 12 the file is day first,
    if any second part is over 12 it is month first. Returns None when the
    file has no slash dates or they are all ambiguous (then day first is used).
    """
    day_first = month_first = False
    for value in values:
        parts = (value or "").strip().split("/")
        if len(parts) != 3:
            continue
        try:
            first, second = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if first > 12:
            day_first = True
        if second > 12:
            month_first = True
    if month_first and not day_first:
        return "%m/%d/%Y"
    if day_first:
        return "%d/%m/%Y"
    return None


def parse_date(text: str, preferred: str | None = None) -> date | None:
    text = (text or "").strip().strip('"')
    if not text:
        return None
    formats = ((preferred,) if preferred else ()) + DATE_FORMATS
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_number(text) -> float:
    if text is None:
        return 0.0
    cleaned = str(text).strip().replace(",", "").replace("%", "")
    for symbol in ("$", "Rs", "INR", "USD", "EUR", "GBP"):
        cleaned = cleaned.replace(symbol, "")
    cleaned = cleaned.strip()
    if cleaned in ("", "--", "-"):
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _find_header(lines: list[str]) -> int:
    """Google Ads exports put a title and date range above the header. Find the real header row."""
    for index, line in enumerate(lines[:10]):
        lowered = line.lower()
        if "campaign" in lowered and ("click" in lowered or "impr" in lowered or "cost" in lowered or "spent" in lowered):
            return index
    return 0


def _map_columns(header: list[str]) -> dict[str, str]:
    lowered = {h.strip().lower(): h for h in header}
    mapping = {}
    for field, names in ALIASES.items():
        for name in names:
            if name in lowered:
                mapping[field] = lowered[name]
                break
    missing = [f for f in ("campaign", "date", "clicks", "cost") if f not in mapping]
    if missing:
        raise ValueError(f"Could not find columns for {missing}. Header was: {header}")
    return mapping


def load_platform_csv(path: str | Path, platform: str) -> list[dict]:
    """Read one export. Skips total rows and rows without a usable date."""
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        lines = handle.read().splitlines()
    start = _find_header(lines)
    reader = csv.DictReader(lines[start:])
    mapping = _map_columns(reader.fieldnames or [])
    raws = list(reader)
    preferred = detect_date_format([raw.get(mapping["date"], "") for raw in raws])
    rows = []
    for raw in raws:
        campaign = (raw.get(mapping["campaign"]) or "").strip()
        if not campaign or campaign.lower().startswith("total"):
            continue
        when = parse_date(raw.get(mapping["date"], ""), preferred)
        if when is None:
            continue
        rows.append(
            {
                "platform": platform,
                "campaign": campaign,
                "date": when,
                "impressions": parse_number(raw.get(mapping.get("impressions", ""), 0)),
                "clicks": parse_number(raw.get(mapping["clicks"], 0)),
                "cost": parse_number(raw.get(mapping["cost"], 0)),
                "conversions": parse_number(raw.get(mapping.get("conversions", ""), 0)),
            }
        )
    return rows


ENQUIRY_COLUMNS = ("date", "name", "company", "designation", "message", "source")


def load_enquiries(path: str | Path) -> list[dict]:
    """Read the enquiries CSV the user maintains: date, name, company, designation, message, source."""
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        lowered = {h.strip().lower(): h for h in (reader.fieldnames or [])}
        missing = [c for c in ENQUIRY_COLUMNS if c not in lowered]
        if missing:
            raise ValueError(f"enquiries CSV is missing columns {missing}")
        raws = list(reader)
        preferred = detect_date_format([raw.get(lowered["date"], "") for raw in raws])
        rows = []
        for raw in raws:
            when = parse_date(raw.get(lowered["date"], ""), preferred)
            if when is None:
                continue
            row = {col: (raw.get(lowered[col]) or "").strip() for col in ENQUIRY_COLUMNS}
            row["date"] = when
            rows.append(row)
    return rows
