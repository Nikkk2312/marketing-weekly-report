"""Nothing may run off a slide, however many campaigns or enquiries a week has, and the words must read right."""

from datetime import date, timedelta

import pytest
from pptx.util import Inches

from weekly_report.cli import build_report, not_counted_note
from weekly_report.deck import SLIDE_H_IN, build_presentation, campaign_rows_for_slide, fit_lines, shorten
from weekly_report.markdown import markdown_text
from weekly_report.metrics import change_words, fmt_int, fmt_money, pct_text, week_label, whole_percent

THIS_WEEK = [date(2026, 10, 12) + timedelta(days=n) for n in range(7)]
LAST_WEEK = [day - timedelta(days=7) for day in THIS_WEEK]


def busy_week(definitions, campaigns=25, enquiries=15, name="Search - Fleet maintenance software - region {n:02d} - exact match - long tail keywords"):
    definitions["campaigns_in_scope"] = []
    rows = []
    for n in range(1, campaigns + 1):
        for day in THIS_WEEK + LAST_WEEK:
            # Clicks halve this week, so cost per click doubles on every campaign.
            rows.append({"platform": "google", "campaign": name.format(n=n), "date": day, "impressions": 1500, "clicks": 20 if day in THIS_WEEK else 40, "cost": 300.0 + 10 * n, "conversions": 0})
    people = [
        {"date": THIS_WEEK[n % 7], "name": f"Person {n:02d} With A Very Long Double Barrelled Name", "company": f"Company {n:02d} | Holdings International Group", "designation": "Director of Fleet Operations and Maintenance Planning",
         "message": "Need a demo for our fleet.", "source": "google_ads"}
        for n in range(enquiries)
    ]
    people += [{"date": THIS_WEEK[0], "name": f"Student {n}", "company": "", "designation": "Student", "message": "An assignment about fleet software", "source": "website"} for n in range(9)]
    return build_report(rows, [], people, definitions, date(2026, 10, 18))


def shapes_end_on_the_slide(presentation):
    for number, slide in enumerate(presentation.slides, start=1):
        for shape in slide.shapes:
            bottom = (shape.top + shape.height) / Inches(1)
            assert bottom <= SLIDE_H_IN + 0.001, f"slide {number}: a shape ends at {bottom:.2f} inches, the slide is {SLIDE_H_IN} tall"


def test_twenty_five_long_campaign_names_stay_on_the_slide(definitions):
    report = busy_week(definitions)
    rows, size, row_height = campaign_rows_for_slide(report)
    lines = sum(2 if len(row[0]) > 62 else 1 for row in rows)
    assert 1.8 + row_height + len(rows) * row_height + (lines - len(rows)) * size * 1.2 / 72 <= SLIDE_H_IN - 0.4
    assert rows[-1][0].startswith("Other ") and rows[-1][0].endswith("campaigns (listed in report.md)")
    shown = len(rows) - 1
    assert rows[0][0] == "Search - Fleet maintenance software - region 25 - exact match - long tail keywords"  # the name is kept whole
    # The summary row is the sum of the campaigns that are not shown.
    rest = report["campaigns"][shown:]
    assert rows[-1][2] == fmt_money(sum(c["spend"] for c in rest), definitions) and rows[-1][3] == fmt_int(sum(c["clicks"] for c in rest))
    # report.md still lists every campaign.
    assert markdown_text(report).count("| Search - Fleet maintenance software - region") == 25
    shapes_end_on_the_slide(build_presentation(report))


@pytest.mark.parametrize("campaigns", [1, 8, 9, 13, 14, 40])
def test_any_number_of_short_campaign_names_fits(definitions, campaigns):
    report = busy_week(definitions, campaigns=campaigns, name="Search - Region {n:02d}")
    rows, size, row_height = campaign_rows_for_slide(report)
    assert 1.8 + (len(rows) + 1) * row_height <= SLIDE_H_IN - 0.4
    assert len(rows) == campaigns or rows[-1][0].startswith("Other ")
    assert sum(1 for row in rows if row[0].startswith("Search")) + (int(rows[-1][0].split()[1]) if rows[-1][0].startswith("Other ") else 0) == campaigns
    shapes_end_on_the_slide(build_presentation(report))


def test_many_enquiries_show_the_first_seven_and_point_to_the_markdown(definitions):
    report = busy_week(definitions)
    presentation = build_presentation(report)
    table = next(shape.table for shape in presentation.slides[2].shapes if getattr(shape, "has_table", False) and shape.has_table)
    assert len(table.rows) == 8  # the header and seven people
    for row in list(table.rows)[1:]:
        assert all(len(cell.text) <= 36 for cell in row.cells), [cell.text for cell in row.cells]
    words = "\n".join(shape.text_frame.text for shape in presentation.slides[2].shapes if shape.has_text_frame)
    assert "8 more genuine enquiries are listed in report.md." in words
    assert "9 other enquiries came in and were not counted" in words and "and 3 more in the enquiries file" in words
    assert markdown_text(report).count("| Director of Fleet Operations and Maintenance Planning |") == 15
    shapes_end_on_the_slide(presentation)


def test_per_campaign_bullets_are_capped_so_the_slide_does_not_overflow(definitions):
    report = busy_week(definitions)
    rises = [line for line in report["what_changed"] if line.startswith("Cost per click on ")]
    assert len(rises) == 3
    assert "Cost per click also rose by a quarter or more on 22 other campaigns. See the campaign table." in report["what_changed"]
    checks = [line for line in report["next_week"] if line.startswith("Check search terms and bids on ")]
    assert len(checks) == 3
    assert "Do the same check on the 22 other campaigns where cost per click is up a quarter or more." in report["next_week"]


def test_file_properties_describe_the_report_not_the_blank_template(definitions):
    properties = build_presentation(busy_week(definitions, campaigns=1, enquiries=1)).core_properties
    assert properties.title == "Weekly marketing report, 12 Oct to 18 Oct 2026"
    assert properties.author == properties.last_modified_by == "marketing-weekly-report"
    assert properties.comments == "" and properties.created.year >= 2026


def test_fit_lines_shrinks_the_type_then_trims_the_list():
    few = ["Short line."] * 4
    assert fit_lines(few, 5.0) == (18, few)
    size, shown = fit_lines(["A line of ordinary length about one campaign and its numbers."] * 14, 5.0)
    assert size < 18 and len(shown) == 14
    size, shown = fit_lines(["word " * 60] * 30, 3.0)
    assert size == 12 and shown[-1] == "More in report.md." and len(shown) < 30


def test_shorten():
    assert shorten("Short", 20) == "Short"
    assert shorten("Director of Fleet Operations and Maintenance Planning", 36) == "Director of Fleet Operations and..."
    long_name = "Search - Fleet maintenance software - region 25 - exact match - long tail keywords and then some more words to make it far too long"
    cut = shorten(long_name, 120, keep_end=True)
    assert len(cut) <= 120 and cut.startswith("Search - Fleet maintenance software - region 25") and cut.endswith("far too long") and " ... " in cut


def test_pipes_and_line_breaks_do_not_break_the_markdown_table(definitions):
    report = busy_week(definitions, campaigns=1, enquiries=1)
    row = next(line for line in markdown_text(report).splitlines() if line.startswith("| 2026-10-12 | Person 00"))
    assert "Company 00 \\| Holdings International Group" in row
    assert row.count(" | ") == 5  # six cells


# ---- wording -----------------------------------------------------------------------


def test_change_sentences():
    money = lambda value: fmt_money(value, {"rounding": 0, "currency_symbol": "$"})  # noqa: E731
    assert change_words(9663.40, 8091.52, "Google Ads spend", money) == "Google Ads spend up 19% ($8,092 to $9,663)."
    assert change_words(80, 100, "LinkedIn clicks") == "LinkedIn clicks down 20% (100 to 80)."
    assert change_words(100.2, 100, "LinkedIn clicks") == "LinkedIn clicks stayed flat week on week (100)."
    assert change_words(3061.4, 3057.2, "LinkedIn spend", money) == "LinkedIn spend about flat week on week ($3,057 to $3,061)."
    assert change_words(50, 0, "Google Ads spend", money) == "Google Ads spend came to $50. Last week was zero, so there is no comparison."
    assert change_words(0, 0, "Google Ads spend", money) == "Google Ads spend: nothing this week or last week."
    assert change_words(0, 100, "Google Ads spend", money) == "Google Ads spend down 100% ($100 to $0)."


def test_percent_text_never_shows_minus_zero_and_rounds_halves_away_from_zero():
    assert pct_text(99.7, 100) == "0%" and pct_text(100.3, 100) == "0%"
    assert pct_text(112.5, 100) == "+13%" and pct_text(87.5, 100) == "-13%"
    assert pct_text(5, 0) == "new" and pct_text(0, 0) == "n/a"
    assert whole_percent(-50.5) == -51 and whole_percent(0.4) == 0


def test_money_rounds_the_way_people_do_by_hand():
    usd = {"rounding": 0, "currency_symbol": "$"}
    assert fmt_money(8640.5, usd) == "$8,641" and fmt_money(8641.5, usd) == "$8,642"
    assert fmt_money(-0.3, usd) == "$0" and fmt_money(-12.5, usd) == "-$13"
    assert fmt_money(1234567.891, dict(usd, rounding=2)) == "$1,234,567.89"
    assert fmt_money(0.1 + 0.2, dict(usd, rounding=2)) == "$0.30"
    assert fmt_int(1200.5) == "1,201"


def test_week_label():
    assert week_label(date(2026, 10, 5), date(2026, 10, 11)) == "5 Oct to 11 Oct 2026"
    assert week_label(date(2026, 12, 28), date(2027, 1, 3)) == "28 Dec 2026 to 3 Jan 2027"


def test_not_counted_note_wording():
    one = [{"name": "Tom Beck", "reason": "message mentions 'assignment'"}]
    assert not_counted_note([], any_genuine=True) == ""
    assert not_counted_note([], any_genuine=False) == "No other enquiries came in."
    assert not_counted_note(one, any_genuine=True) == "1 other enquiry came in and was not counted: Tom Beck (message mentions 'assignment')."
    assert not_counted_note(one * 2, any_genuine=False).startswith("2 enquiries came in and were not counted: ")
    assert not_counted_note([{"name": "", "reason": "no designation given"}] * 8, any_genuine=False).endswith("No name (no designation given); and 2 more in the enquiries file.")
