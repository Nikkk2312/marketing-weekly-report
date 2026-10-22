from datetime import date
from pathlib import Path

from pptx import Presentation

from weekly_report.cli import build_report, main
from weekly_report.loaders import detect_date_format, load_enquiries, load_platform_csv, parse_number
from tests.conftest import ROOT

SAMPLES = ROOT / "samples"


def test_google_export_with_title_rows_and_total_row():
    rows = load_platform_csv(SAMPLES / "google_ads.csv", "google")
    assert rows and all(r["platform"] == "google" for r in rows)
    assert not any(r["campaign"].lower().startswith("total") for r in rows)
    assert isinstance(rows[0]["date"], date)


def test_linkedin_export_dates_are_month_first():
    rows = load_platform_csv(SAMPLES / "linkedin.csv", "linkedin")
    dates = sorted({r["date"] for r in rows})
    assert dates[0] == date(2026, 9, 21) and dates[-1] == date(2026, 10, 18)


def test_date_format_detection():
    assert detect_date_format(["10/05/2026", "10/18/2026"]) == "%m/%d/%Y"
    assert detect_date_format(["05/10/2026", "18/10/2026"]) == "%d/%m/%Y"
    assert detect_date_format(["2026-10-05"]) is None


def test_numbers_with_commas_and_symbols():
    assert parse_number("1,234.50") == 1234.5
    assert parse_number("$99") == 99
    assert parse_number("--") == 0


def test_enquiries_csv_loads():
    rows = load_enquiries(SAMPLES / "enquiries.csv")
    assert len(rows) == 15
    assert set(rows[0]) >= {"date", "name", "company", "designation", "message", "source"}


def _report(definitions, week_ending):
    google = load_platform_csv(SAMPLES / "google_ads.csv", "google")
    linkedin = load_platform_csv(SAMPLES / "linkedin.csv", "linkedin")
    return build_report(google, linkedin, load_enquiries(SAMPLES / "enquiries.csv"), definitions, week_ending)


def test_week_with_no_genuine_enquiries_is_said_in_words(definitions):
    report = _report(definitions, date(2026, 10, 4))
    assert report["enquiry_sentence"].startswith("No genuine enquiries this week")
    assert report["genuine_this_week"] == []


def test_week_with_enquiries_lists_them(definitions):
    report = _report(definitions, date(2026, 10, 18))
    assert report["enquiry_sentence"] == "3 genuine enquiries this week, 2 last week."
    assert [e["name"] for e in report["genuine_this_week"]] == ["Omar Haddad", "Chloe Martin", "Hannah Weiss"]


def test_cli_builds_six_slides_and_markdown(tmp_path: Path):
    code = main(["build", "--google", str(SAMPLES / "google_ads.csv"), "--linkedin", str(SAMPLES / "linkedin.csv"),
                 "--enquiries", str(SAMPLES / "enquiries.csv"), "--week-ending", "2026-10-18", "--out", str(tmp_path)])
    assert code == 0
    deck = Presentation(str(tmp_path / "weekly-report-2026-10-18.pptx"))
    assert len(deck.slides) == 6
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "## What changed" in md and "3 genuine enquiries" in md
