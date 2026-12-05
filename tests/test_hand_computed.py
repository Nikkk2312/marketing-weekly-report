"""A small set of exports where every number in the report can be worked out by hand.

The arithmetic is written out below. The test then checks that the screen
output, report.md and the slides all carry exactly those numbers.

Report week: Mon 12 Oct to Sun 18 Oct 2026. Last week: 5 Oct to 11 Oct.
Scope: campaigns whose name starts with "Search" or "LinkedIn".

Google Ads
  Search - Alpha   this week  13 Oct 1,000.00 + 15 Oct 250.50 = 1,250.50   clicks 40 + 10 = 50   impressions 1,000 + 500 = 1,500
                   last week  6 Oct 500.00                                  clicks 25             impressions 800
                   cost per click 1,250.50 / 50 = 25.01, last week 500 / 25 = 20.00, up 25.05 percent
                   spend change (1,250.50 - 500) / 500 = +150.1 percent
  Search - Beta    this week  12 Oct 49.50     clicks 5    impressions 200
                   last week  11 Oct 100.00    clicks 10   impressions 300
                   cost per click 49.50 / 5 = 9.90, spend change -50.5 percent, shown as -51%
  Brand - Gamma    out of scope, so its 9,999.00 is not counted
  Search - Alpha   4 Oct and 19 Oct are outside both weeks, so not counted
  Total            this week 1,250.50 + 49.50 = 1,300.00   clicks 55   impressions 1,700
                   last week 500 + 100 = 600.00             clicks 35   impressions 1,100
                   spend +116.7 percent, shown as +117%. clicks +57.1 percent, shown as +57%

LinkedIn
  LinkedIn - Delta this week  12 Oct 200.00 + 18 Oct 100.00 = 300.00   clicks 8 + 2 = 10   impressions 3,000
                   last week  5 Oct 300.00                              clicks 10           impressions 3,000
                   no change: 0%. cost per click 30.00

Enquiries this week: two genuine (a director and a head of fleet), one not counted (a student).
Last week: one genuine.
"""

from datetime import date

import pytest

from tests.conftest import run_cli, slide_texts

GOOGLE = """Campaign report
5 Oct 2026 - 19 Oct 2026
Campaign,Day,Impr.,Clicks,Cost,Conversions
Search - Alpha,2026-10-04,100,1,10.00,0
Search - Alpha,2026-10-06,800,25,500.00,0
Search - Beta,2026-10-11,300,10,100.00,0
Search - Beta,2026-10-12,200,5,49.50,0
Search - Alpha,2026-10-13,"1,000",40,"$1,000.00",1
Brand - Gamma,2026-10-14,5000,300,"9,999.00",9
Search - Alpha,2026-10-15,500,10,250.50,0
Search - Alpha,2026-10-19,100,1,10.00,0
Total: Account,,"8,000",392,"11,919.00",10
"""

LINKEDIN = """Campaign Name,Start Date (in UTC),Impressions,Clicks,Total Spent,Leads
LinkedIn - Delta,10/05/2026,3000,10,300.00,0
LinkedIn - Delta,10/12/2026,2000,8,200.00,0
LinkedIn - Delta,10/18/2026,1000,2,100.00,0
"""

ENQUIRIES = """date,name,company,designation,message,source
2026-10-07,Ada Park,Example Haulage,Fleet Director,We want a demo for 80 trucks.,website
2026-10-13,Ben Ortiz,Sample Freight,Director of Operations,Please send a quote for our fleet.,google_ads
2026-10-14,Cara Lin,,Student,Writing an assignment about fleet software.,website
2026-10-16,Dev Rao,Demo Logistics,Head of Fleet,Can we get a trial for 40 vehicles?,linkedin_ads
"""

DEFINITIONS = """brand_line: "Hand computed test"
currency: USD
currency_symbol: "$"
rounding: 0
campaigns_in_scope: ["Search", "LinkedIn"]
genuine_enquiry:
  message_must_mention_any: [fleet, demo, quote, trial, vehicles]
  message_reject_if_any: [assignment, job]
  designation_required: true
  designation_allowlist: [director, head, manager]
next_week:
  - "Send the numbers to sales."
"""


@pytest.fixture
def built(tmp_path, capsys):
    for name, text in (("google.csv", GOOGLE), ("linkedin.csv", LINKEDIN), ("enquiries.csv", ENQUIRIES), ("definitions.yaml", DEFINITIONS)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    code, out, err = run_cli(
        capsys, "build", "--google", tmp_path / "google.csv", "--linkedin", tmp_path / "linkedin.csv", "--enquiries", tmp_path / "enquiries.csv",
        "--definitions", tmp_path / "definitions.yaml", "--week-ending", "2026-10-18", "--out", tmp_path / "out",
    )
    assert code == 0 and err == "", err
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    slides = slide_texts(tmp_path / "out" / "weekly-report-2026-10-18.pptx")
    return out, markdown, slides


SENTENCES = [
    "Google Ads spend up 117% ($600 to $1,300).",
    "Google Ads clicks up 57% (35 to 55).",
    "LinkedIn spend stayed flat week on week ($300).",
    "LinkedIn clicks stayed flat week on week (10).",
]


def test_screen_output(built):
    out, _, _ = built
    assert out.splitlines()[0] == "Report for 12 Oct to 18 Oct 2026"
    for sentence in SENTENCES + ["2 genuine enquiries this week, 1 last week."]:
        assert "  " + sentence in out


def test_markdown_carries_the_hand_computed_numbers(built):
    _, markdown, _ = built
    assert "| Google Ads | $1,300 | $600 | +117% | 55 | 35 | +57% | 1,700 | 1,100 |" in markdown
    assert "| LinkedIn | $300 | $300 | 0% | 10 | 10 | 0% | 3,000 | 3,000 |" in markdown
    # Campaigns, biggest spend first. 1,250.50 rounds up to 1,251 and 49.50 to 50.
    table = [line for line in markdown.splitlines() if line.startswith("| Search") or line.startswith("| LinkedIn -")]
    assert table == [
        "| Search - Alpha | Google Ads | $1,251 | 50 | $25.01 | +150% |",
        "| LinkedIn - Delta | LinkedIn | $300 | 10 | $30.00 | 0% |",
        "| Search - Beta | Google Ads | $50 | 5 | $9.90 | -51% |",
    ]
    assert "Gamma" not in markdown
    for sentence in SENTENCES:
        assert f"- {sentence}" in markdown
    assert "2 genuine enquiries this week, 1 last week." in markdown
    assert "| 2026-10-13 | Ben Ortiz | Sample Freight | Director of Operations | Google Ads | Please send a quote for our fleet. |" in markdown
    assert "| 2026-10-16 | Dev Rao | Demo Logistics | Head of Fleet | LinkedIn | Can we get a trial for 40 vehicles? |" in markdown
    assert "1 other enquiry came in and was not counted: Cara Lin (message mentions 'assignment')." in markdown
    assert "- Biggest campaign move: Search - Alpha spend up 150%." in markdown
    assert "- Cost per click on Search - Alpha rose from $20.00 to $25.01." in markdown
    assert "- Send the numbers to sales." in markdown
    assert "- Check search terms and bids on Search - Alpha: cost per click is up a quarter or more." in markdown


def test_slides_say_the_same_as_the_markdown(built):
    _, _, slides = built
    assert len(slides) == 6
    title, spend, enquiries, campaigns, changed, next_week = slides
    assert "Weekly marketing report" in title and "12 Oct to 18 Oct 2026" in title and "Hand computed test" in title
    assert "Google Ads | $1,300 | $600 | +117% | 55 | 35 | +57% | 1,700 | 1,100" in spend
    assert "LinkedIn | $300 | $300 | 0% | 10 | 10 | 0% | 3,000 | 3,000" in spend
    for sentence in SENTENCES:
        assert sentence in spend and sentence in changed
    assert "2 genuine enquiries this week, 1 last week." in enquiries
    assert "2026-10-13 | Ben Ortiz | Sample Freight | Director of Operations | Google Ads" in enquiries
    assert "2026-10-16 | Dev Rao | Demo Logistics | Head of Fleet | LinkedIn" in enquiries
    assert "Cara Lin (message mentions 'assignment')" in enquiries
    assert "Search - Alpha | Google Ads | $1,251 | 50 | $25.01 | +150%" in campaigns
    assert "LinkedIn - Delta | LinkedIn | $300 | 10 | $30.00 | 0%" in campaigns
    assert "Search - Beta | Google Ads | $50 | 5 | $9.90 | -51%" in campaigns
    assert "Gamma" not in campaigns
    assert "Cost per click on Search - Alpha rose from $20.00 to $25.01." in changed
    assert "Send the numbers to sales." in next_week
    assert "Check search terms and bids on Search - Alpha" in next_week


def test_the_sample_week_matches_an_independent_sum_of_the_csv_files():
    """Add up the sample files with nothing but the csv module and compare with the report."""
    import csv

    from tests.conftest import ROOT, SAMPLES
    from weekly_report.cli import build_report
    from weekly_report.definitions import load_definitions
    from weekly_report.loaders import load_enquiries, load_platform_csv

    scope = ("search - fleet maintenance software", "search - competitor switch", "linkedin - fleet directors", "linkedin - case study retargeting")
    this_week, last_week = (date(2026, 10, 12), date(2026, 10, 18)), (date(2026, 10, 5), date(2026, 10, 11))
    sums = {}

    def add(platform, campaign, when, cost, clicks):
        if not campaign.lower().startswith(scope):
            return
        for label, (start, end) in (("this", this_week), ("last", last_week)):
            if start <= when <= end:
                bucket = sums.setdefault((platform, label), [0.0, 0])
                bucket[0] += float(cost.replace(",", ""))
                bucket[1] += int(clicks.replace(",", ""))

    with open(SAMPLES / "google_ads.csv", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle.read().splitlines()[2:]):
            if row["Day"]:
                add("google", row["Campaign"], date.fromisoformat(row["Day"]), row["Cost"], row["Clicks"])
    with open(SAMPLES / "linkedin.csv", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            month, day, year = (int(part) for part in row["Start Date (in UTC)"].split("/"))
            add("linkedin", row["Campaign Name"], date(year, month, day), row["Total Spent"], row["Clicks"])

    report = build_report(
        load_platform_csv(SAMPLES / "google_ads.csv", "google"), load_platform_csv(SAMPLES / "linkedin.csv", "linkedin"),
        load_enquiries(SAMPLES / "enquiries.csv"), load_definitions(ROOT / "config" / "definitions.yaml"), date(2026, 10, 18),
    )
    got = {name: (now, before) for name, now, before in report["platform_rows"]}
    for platform, name in (("google", "Google Ads"), ("linkedin", "LinkedIn")):
        now, before = got[name]
        assert now["spend"] == pytest.approx(sums[(platform, "this")][0]) and now["clicks"] == sums[(platform, "this")][1]
        assert before["spend"] == pytest.approx(sums[(platform, "last")][0]) and before["clicks"] == sums[(platform, "last")][1]
    assert round(got["Google Ads"][0]["spend"], 2) == 9663.40 and round(got["LinkedIn"][0]["spend"], 2) == 4064.80
