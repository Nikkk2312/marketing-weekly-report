from datetime import date

import pytest

from weekly_report.definitions import in_scope
from weekly_report.metrics import campaign_table, change, last_complete_week, totals, week_bounds


def row(campaign, when, cost, clicks=10, impressions=100, platform="google", conversions=0):
    return {"platform": platform, "campaign": campaign, "date": when, "cost": cost, "clicks": clicks, "impressions": impressions, "conversions": conversions}


def test_week_bounds_are_monday_to_sunday():
    assert week_bounds(date(2026, 10, 18)) == (date(2026, 10, 12), date(2026, 10, 18))
    assert week_bounds(date(2026, 10, 14)) == (date(2026, 10, 12), date(2026, 10, 18))


def test_last_complete_week_from_a_wednesday():
    assert last_complete_week(date(2026, 10, 21)) == (date(2026, 10, 12), date(2026, 10, 18))


def test_last_complete_week_from_a_monday_is_the_week_just_gone():
    assert last_complete_week(date(2026, 10, 19)) == (date(2026, 10, 12), date(2026, 10, 18))


def test_totals_only_count_rows_inside_the_week(definitions):
    definitions["campaigns_in_scope"] = []
    rows = [row("A", date(2026, 10, 12), 10), row("A", date(2026, 10, 18), 20), row("A", date(2026, 10, 19), 99)]
    out = totals(rows, date(2026, 10, 12), date(2026, 10, 18), definitions)
    assert out["google"]["spend"] == 30
    assert out["google"]["clicks"] == 20


def test_totals_respect_campaign_scope(definitions):
    definitions["campaigns_in_scope"] = ["Search - Fleet"]
    rows = [row("Search - Fleet maintenance", date(2026, 10, 12), 10), row("Brand - Kestrel", date(2026, 10, 12), 50)]
    out = totals(rows, date(2026, 10, 12), date(2026, 10, 18), definitions)
    assert out["google"]["spend"] == 10


def test_scope_is_prefix_and_case_insensitive(definitions):
    definitions["campaigns_in_scope"] = ["search - fleet"]
    assert in_scope("Search - Fleet maintenance software", definitions)
    assert not in_scope("Brand - Kestrel", definitions)
    definitions["campaigns_in_scope"] = []
    assert in_scope("Anything", definitions)


def test_change_percent_and_zero_safe():
    assert change(120, 100) == pytest.approx(20)
    assert change(80, 100) == pytest.approx(-20)
    assert change(10, 0) is None


def test_campaign_table_week_over_week(definitions):
    definitions["campaigns_in_scope"] = []
    rows = [
        row("A", date(2026, 10, 5), 100, clicks=10),
        row("A", date(2026, 10, 13), 150, clicks=15),
        row("B", date(2026, 10, 13), 50, clicks=5, platform="linkedin"),
    ]
    table = campaign_table(rows, (date(2026, 10, 12), date(2026, 10, 18)), (date(2026, 10, 5), date(2026, 10, 11)), definitions)
    a = next(t for t in table if t["campaign"] == "A")
    b = next(t for t in table if t["campaign"] == "B")
    assert a["spend"] == 150 and a["last_spend"] == 100 and a["spend_change"] == pytest.approx(50)
    assert a["cpc"] == pytest.approx(10)
    assert b["spend_change"] is None
    assert table[0]["campaign"] == "A"  # sorted by spend
