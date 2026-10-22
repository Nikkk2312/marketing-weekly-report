"""Week maths: week bounds, week over week totals and the campaign table."""

from __future__ import annotations

from collections import defaultdict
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


def change_words(now: float, before: float, what: str, money: bool = False, symbol: str = "") -> str:
    pct = change(now, before)
    if pct is None:
        return f"{what} had no comparison last week."
    direction = "up" if pct > 0 else "down" if pct < 0 else "flat"
    if direction == "flat":
        return f"{what} was flat week on week."
    fmt = (lambda v: f"{symbol}{v:,.0f}") if money else (lambda v: f"{v:,.0f}")
    return f"{what} {direction} {abs(pct):.0f}% ({fmt(before)} to {fmt(now)})."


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


def fmt_money(value: float, definitions: dict) -> str:
    places = int(definitions.get("rounding", 0))
    symbol = definitions.get("currency_symbol", "")
    return f"{symbol}{value:,.{places}f}"


def fmt_int(value: float) -> str:
    return f"{value:,.0f}"
