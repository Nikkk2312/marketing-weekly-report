"""Week maths: week bounds, week over week totals and the campaign table."""

from __future__ import annotations

import math
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from datetime import date, timedelta

from .definitions import in_scope


def week_bounds(week_ending: date) -> tuple[date, date]:
    """Monday to Sunday for the week that ends on week_ending (any day in that week works)."""
    monday = week_ending - timedelta(days=week_ending.weekday())
    return monday, monday + timedelta(days=6)


def last_complete_week(today: date) -> tuple[date, date]:
    """The most recent Monday to Sunday that has fully passed."""
    last_sunday = today - timedelta(days=today.weekday() + 1)
    return week_bounds(last_sunday)


def week_label(start: date, end: date) -> str:
    """For example "12 Oct to 18 Oct 2026". The first year is shown only when the week crosses New Year."""
    first = f"{start.day} {start.strftime('%b')}" + (f" {start.year}" if start.year != end.year else "")
    return f"{first} to {end.day} {end.strftime('%b %Y')}"


def _in_week(when: date, start: date, end: date) -> bool:
    return start <= when <= end


def totals(rows: list[dict], start: date, end: date, definitions: dict) -> dict:
    """Spend, clicks, impressions and platform conversions for rows in scope inside the week, by platform."""
    out = defaultdict(lambda: {"spend": 0.0, "clicks": 0.0, "impressions": 0.0, "conversions": 0.0})
    for row in rows:
        if not _in_week(row["date"], start, end) or not in_scope(row["campaign"], definitions):
            continue
        bucket = out[row["platform"]]
        bucket["spend"] += row["cost"]
        bucket["clicks"] += row["clicks"]
        bucket["impressions"] += row["impressions"]
        bucket["conversions"] += row["conversions"]
    return dict(out)


def change(now: float, before: float) -> float | None:
    """Percent change. None when there is nothing to compare against."""
    if before == 0:
        return None
    return (now - before) / before * 100.0


def whole_percent(pct: float) -> int:
    """Round a percent to a whole number. A half rounds away from zero, so 12.5 is 13 and -12.5 is -13."""
    return int(math.copysign(math.floor(abs(pct) + 0.5), pct))


def pct_text(now: float, before: float) -> str:
    """The change as a table shows it: +19%, -4%, 0%, "new" when last week was zero, "n/a" when both were."""
    value = change(now, before)
    if value is None:
        return "new" if now else "n/a"
    whole = whole_percent(value)
    return f"{'+' if whole > 0 else ''}{whole}%"


def round_half_up(value: float, places: int = 0) -> Decimal:
    """Round the way people do by hand: 8,640.50 becomes 8,641, not 8,640 as Python's own rounding gives."""
    exact = Decimal(repr(round(float(value), 6)))  # six places first, to drop the noise of adding floats
    return exact.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def fmt_int(value: float) -> str:
    return f"{round_half_up(value):,}"


def fmt_money(value: float, definitions: dict) -> str:
    places = int(definitions.get("rounding", 0))
    symbol = definitions.get("currency_symbol", "")
    rounded = round_half_up(value, places)
    text = f"{symbol}{abs(rounded):,}"
    return f"-{text}" if rounded < 0 else text


def change_words(now: float, before: float, what: str, fmt=fmt_int) -> str:
    """One sentence for a week on week change. fmt turns a number into text: money, or a plain count."""
    pct = change(now, before)
    if pct is None:
        if now == 0:
            return f"{what}: nothing this week or last week."
        return f"{what} came to {fmt(now)}. Last week was zero, so there is no comparison."
    whole = whole_percent(pct)
    if whole == 0:
        if fmt(before) != fmt(now):  # less than half a percent apart: show both numbers so "flat" is not read as "identical"
            return f"{what} about flat week on week ({fmt(before)} to {fmt(now)})."
        return f"{what} stayed flat week on week ({fmt(now)})."
    direction = "up" if whole > 0 else "down"
    return f"{what} {direction} {abs(whole)}% ({fmt(before)} to {fmt(now)})."


def campaign_table(rows: list[dict], this_week: tuple[date, date], last_week: tuple[date, date], definitions: dict) -> list[dict]:
    """One line per campaign in scope: spend, clicks, CPC, impressions and the spend change."""
    acc = defaultdict(lambda: {"spend": 0.0, "clicks": 0.0, "impressions": 0.0, "last_spend": 0.0, "last_clicks": 0.0})
    for row in rows:
        if not in_scope(row["campaign"], definitions):
            continue
        key = (row["platform"], row["campaign"])
        if _in_week(row["date"], *this_week):
            acc[key]["spend"] += row["cost"]
            acc[key]["clicks"] += row["clicks"]
            acc[key]["impressions"] += row["impressions"]
        elif _in_week(row["date"], *last_week):
            acc[key]["last_spend"] += row["cost"]
            acc[key]["last_clicks"] += row["clicks"]
    table = []
    for (platform, campaign), v in acc.items():
        if v["spend"] == 0 and v["last_spend"] == 0:
            continue
        table.append(
            {
                "platform": platform,
                "campaign": campaign,
                "spend": v["spend"],
                "clicks": v["clicks"],
                "impressions": v["impressions"],
                "cpc": (v["spend"] / v["clicks"]) if v["clicks"] else 0.0,
                "last_spend": v["last_spend"],
                "last_clicks": v["last_clicks"],
                "spend_change": change(v["spend"], v["last_spend"]),
            }
        )
    table.sort(key=lambda t: (-t["spend"], t["campaign"]))
    return table


def cpc_risers(campaigns: list[dict], threshold: float = 0.25) -> list[tuple[dict, float]]:
    """Campaigns whose cost per click rose by a quarter or more. Returns (campaign, last week's CPC) pairs."""
    out = []
    for c in campaigns:
        if c["clicks"] and c["last_clicks"] and c["last_spend"]:
            last_cpc = c["last_spend"] / c["last_clicks"]
            if last_cpc and (c["cpc"] - last_cpc) / last_cpc >= threshold:
                out.append((c, last_cpc))
    return out


def coverage_notes(rows: list[dict], file_name: str, this_week: tuple[date, date], last_week: tuple[date, date], definitions: dict) -> list[str]:
    """Plain lines about one export file: does it cover the two weeks, and does anything in it count?"""
    if not rows:
        return []
    label = week_label(*this_week)
    first, last = min(row["date"] for row in rows), max(row["date"] for row in rows)
    span = f"{first.day} {first.strftime('%b %Y')} to {last.day} {last.strftime('%b %Y')}"
    nearby = [row for row in rows if last_week[0] <= row["date"] <= this_week[1]]
    if not nearby:
        return [f"{file_name} covers {span}. Nothing in it falls in the report week ({label}) or the week before. Pass --week-ending with a date inside the week you want."]
    if not any(in_scope(row["campaign"], definitions) for row in nearby):
        names = sorted({row["campaign"] for row in nearby})
        shown = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        return [f"{file_name}: no campaign matches campaigns_in_scope in the definitions file, so nothing was counted. Campaigns in the file: {shown}. Edit the list, or leave it empty to count everything."]
    notes = []
    if last < this_week[1]:
        notes.append(f"{file_name} ends on {last.day} {last.strftime('%b %Y')}, so the report week ({label}) is not complete in it.")
    if first > last_week[0]:
        notes.append(f"{file_name} starts on {first.day} {first.strftime('%b %Y')}, so last week is not complete in it and the changes are not like for like.")
    return notes
