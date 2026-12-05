"""Exports the way the platforms and Excel really write them, not the tidy way a sample file is written."""

from datetime import date, timedelta

import pytest

from tests.conftest import SAMPLES, run_cli
from weekly_report.errors import InputError
from weekly_report.loaders import date_order, decimal_mark, load_enquiries, load_platform_csv, parse_date, parse_number, read_number

DAYS = [date(2026, 10, 5) + timedelta(days=n) for n in range(14)]  # 5 Oct to 18 Oct
RUPEE, EURO, POUND = chr(0x20B9), chr(0x20AC), chr(0xA3)


def spend(rows):
    return round(sum(row["cost"] for row in rows), 2)


def google_file(path, cost_cell, separator=",", encoding="utf-8"):
    lines = ["Campaign report", "5 Oct 2026 - 18 Oct 2026", separator.join(["Campaign", "Day", "Currency code", "Impr.", "Clicks", "Cost", "Conversions"])]
    impressions = "1.500" if separator == ";" else "1500"  # a semicolon file comes from a comma decimal locale, where 1.500 is 1500
    lines += [separator.join(["Search - Fleet", day.isoformat(), "INR", impressions, "50", cost_cell, "0"]) for day in DAYS]
    path.write_bytes(("\n".join(lines) + "\n").encode(encoding))
    return path


# ---- encodings and separators -----------------------------------------------------


def test_linkedin_export_as_campaign_manager_writes_it(tmp_path):
    # UTF-16, tabs between columns, five lines above the header.
    lines = [
        '"Campaign Performance Report (in UTC)"',
        '"Report Start: October 5, 2026, 12:00 AM"',
        '"Report End: October 18, 2026, 11:59 PM"',
        '"Date Generated: October 19, 2026, 6:02 AM"',
        "",
        "\t".join(["Start Date (in UTC)", "Account Name", "Currency", "Campaign Group Name", "Campaign Name", "Total Spent", "Impressions", "Clicks", "Leads"]),
    ]
    lines += ["\t".join([day.strftime("%m/%d/%Y"), "Kestrel Systems", "USD", "Fleet", "LinkedIn - Fleet directors", "100.50", "1000", "10", "0"]) for day in DAYS]
    path = tmp_path / "linkedin.csv"
    path.write_bytes(b"\xff\xfe" + "\r\n".join(lines).encode("utf-16-le"))
    notes = []
    rows = load_platform_csv(path, "linkedin", notes=notes)
    assert len(rows) == 14 and notes == []
    assert rows[0] == {"platform": "linkedin", "campaign": "LinkedIn - Fleet directors", "date": date(2026, 10, 5), "impressions": 1000.0, "clicks": 10.0, "cost": 100.5, "conversions": 0.0}
    assert spend(rows) == 1407.0


def test_google_excel_csv_download_is_utf16_with_tabs(tmp_path):
    lines = ["Campaign report", "5 Oct 2026 - 18 Oct 2026", "\t".join(["Campaign", "Day", "Impr.", "Clicks", "Cost"])]
    lines += ["\t".join(["Search - Fleet", day.isoformat(), "1,500", "50", "1,234.50"]) for day in DAYS]
    path = tmp_path / "google.csv"
    path.write_bytes(b"\xff\xfe" + "\r\n".join(lines).encode("utf-16-le"))
    rows = load_platform_csv(path, "google")
    assert len(rows) == 14 and rows[0]["impressions"] == 1500 and spend(rows) == 17283.0


def test_file_saved_in_the_windows_code_page(tmp_path):
    rows = load_platform_csv(google_file(tmp_path / "g.csv", f'"{POUND}1,234.50"', encoding="cp1252"), "google")
    assert spend(rows) == 17283.0


def test_semicolon_file_with_comma_decimals(tmp_path):
    rows = load_platform_csv(google_file(tmp_path / "g.csv", '"1.234,50"', separator=";"), "google")
    assert spend(rows) == 17283.0 and rows[0]["impressions"] == 1500


def test_enquiries_saved_by_excel_with_semicolons_and_a_mark(tmp_path):
    path = tmp_path / "enquiries.csv"
    path.write_bytes(b"\xef\xbb\xbf" + "Date;Name;Company;Job Title;Message;Lead Source\n13/10/2026;Omar Haddad;Summit Earthworks;Fleet Manager;Need a demo;google_ads\n".encode())
    rows = load_enquiries(path)
    assert rows == [{"date": date(2026, 10, 13), "name": "Omar Haddad", "company": "Summit Earthworks", "designation": "Fleet Manager", "message": "Need a demo", "source": "google_ads"}]


def test_an_excel_workbook_is_named_for_what_it_is(tmp_path):
    path = tmp_path / "export.xlsx"
    path.write_bytes(b"PK\x03\x04 not really a workbook")
    with pytest.raises(InputError, match="Excel workbook, not a CSV"):
        load_platform_csv(path, "google")


# ---- money and numbers ------------------------------------------------------------


@pytest.mark.parametrize("cell", [f'"{RUPEE}1,234.50"', '"Rs.1,234.50"', '"Rs 1,234.50"', '"INR 1,234.50"', '"$1,234.50"', '"1,234.50 USD"', "1234.5"])
def test_currency_signs_and_codes_do_not_turn_spend_into_zero(tmp_path, cell):
    notes = []
    rows = load_platform_csv(google_file(tmp_path / "g.csv", cell), "google", notes=notes)
    assert spend(rows) == 17283.0 and notes == []


def test_euro_sign_with_comma_decimals(tmp_path):
    rows = load_platform_csv(google_file(tmp_path / "g.csv", f'"{EURO} 1.234,50"', separator=";"), "google")
    assert spend(rows) == 17283.0


def test_single_numbers():
    assert parse_number("1,234.50") == 1234.5 and parse_number("$99") == 99 and parse_number("--") == 0 and parse_number("") == 0
    assert read_number("1,23,456.78") == 123456.78  # Indian grouping
    assert read_number("(12.50)") == -12.5 and read_number("-12.50") == -12.5
    assert read_number("1 234,50", ",") == 1234.5 and read_number("1.234.567", ",") == 1234567
    assert read_number("4.5%") == 4.5
    assert read_number("n/a") is None and read_number("1.5K") is None and read_number("abc") is None


def test_decimal_mark_is_decided_once_for_the_whole_file():
    assert decimal_mark(["1.234,50", "12", "1.201"]) == ","
    assert decimal_mark(["1,234.50", "12", "1,201"]) == "."
    assert decimal_mark(["1,201", "23,591"]) == "."  # thousands only: nothing proves a comma decimal
    assert decimal_mark(["1,23,456.50"]) == "."
    assert decimal_mark(["12,5"]) == ","


def test_a_cost_that_is_not_a_number_is_counted_as_zero_and_said(tmp_path):
    notes = []
    rows = load_platform_csv(google_file(tmp_path / "g.csv", "n/a"), "google", notes=notes)
    assert spend(rows) == 0
    assert notes == ["g.csv: 14 cells in the Cost column are not a number (first: 'n/a'). Counted as 0."]


def test_blank_and_dash_cells_are_zero_without_a_note(tmp_path):
    notes = []
    assert spend(load_platform_csv(google_file(tmp_path / "g.csv", " --"), "google", notes=notes)) == 0 and notes == []


def test_cost_column_named_with_its_currency(tmp_path):
    path = tmp_path / "g.csv"
    path.write_text("Campaign,Day,Clicks,Cost (EUR)\nSearch - Fleet,2026-10-12,5,10.00\n", encoding="utf-8")
    assert load_platform_csv(path, "google")[0]["cost"] == 10.0


# ---- rows that are and are not campaigns -------------------------------------------


def test_total_rows_are_skipped_but_a_campaign_called_total_is_kept(tmp_path):
    path = tmp_path / "g.csv"
    path.write_text(
        "Campaign,Day,Impr.,Clicks,Cost\n"
        "Search - Fleet,2026-10-12,100,5,10.00\n"
        "Total Fleet Care - Search,2026-10-12,100,5,50.00\n"
        "Total: Campaigns,,200,10,60.00\n"
        "Total: Account, --,200,10,60.00\n",
        encoding="utf-8",
    )
    notes = []
    rows = load_platform_csv(path, "google", notes=notes)
    assert [row["campaign"] for row in rows] == ["Search - Fleet", "Total Fleet Care - Search"] and notes == []


def test_sample_google_export_still_drops_its_total_row():
    rows = load_platform_csv(SAMPLES / "google_ads.csv", "google")
    assert spend(rows) == 32470.33  # the figure on the file's own "Total: Account" row


def test_rows_with_an_unreadable_date_are_left_out_and_counted(tmp_path):
    path = tmp_path / "g.csv"
    path.write_text("Campaign,Day,Clicks,Cost\nSearch - Fleet,2026-10-12,5,10.00\nSearch - Fleet,last Tuesday,5,10.00\n", encoding="utf-8")
    notes = []
    assert len(load_platform_csv(path, "google", notes=notes)) == 1
    assert notes == ["g.csv: 1 row has a date that could not be read (first: 'last Tuesday') and was left out."]


def test_a_title_line_that_mentions_campaign_cost_is_not_taken_for_the_header(tmp_path):
    path = tmp_path / "g.csv"
    path.write_text("Campaign cost report\nAll time\nCampaign,Day,Clicks,Cost\nSearch - Fleet,2026-10-12,5,10.00\n", encoding="utf-8")
    assert len(load_platform_csv(path, "google")) == 1


# ---- dates -------------------------------------------------------------------------


def test_single_dates():
    assert parse_date("2026-10-13") == date(2026, 10, 13)
    assert parse_date("13/10/2026") == parse_date("13-10-2026") == parse_date("13.10.2026") == date(2026, 10, 13)
    assert parse_date("10/13/2026", day_first=False) == date(2026, 10, 13)
    assert parse_date("05/10/2026") == date(2026, 10, 5) and parse_date("05/10/2026", day_first=False) == date(2026, 5, 10)
    assert parse_date("13/10/26") == date(2026, 10, 13)
    assert parse_date("Oct 13, 2026") == parse_date("13 Oct 2026") == parse_date("October 13, 2026") == date(2026, 10, 13)
    assert parse_date("2026-10-13 14:22:10") == parse_date("2026-10-13T14:22:10Z") == parse_date("10/13/2026 2:22 PM", day_first=False) == date(2026, 10, 13)
    assert parse_date("sometime") is None and parse_date("") is None and parse_date("31/02/2026") is None


def test_one_week_linkedin_export_where_every_date_can_be_read_two_ways(tmp_path):
    # 10/05 to 10/11: read day first these would be 10 May, 10 June ... 10 November.
    path = tmp_path / "linkedin.csv"
    week = [day for day in DAYS if day.day <= 11]
    path.write_text("Campaign Name,Start Date (in UTC),Impressions,Clicks,Total Spent\n" + "".join(f"LinkedIn - Fleet,{day.strftime('%m/%d/%Y')},1000,10,100.50\n" for day in week), encoding="utf-8")
    notes = []
    rows = load_platform_csv(path, "linkedin", notes=notes)
    assert [row["date"] for row in rows] == week
    assert notes == ["linkedin.csv: dates such as 10/05/2026 can be read two ways. Read month first (5 Oct 2026) because that gives days in a row. If that is wrong, write the dates as YYYY-MM-DD."]


def test_date_order_rules():
    assert date_order(["2026-10-05"]) == (True, "none")
    assert date_order(["18/10/2026", "05/10/2026"]) == (True, "proved")
    assert date_order(["10/18/2026", "10/05/2026"]) == (False, "proved")
    assert date_order(["18/10/2026", "10/18/2026"]) == (True, "mixed")
    assert date_order(["05/10/2026", "06/10/2026", "07/10/2026"], daily=True) == (True, "consecutive")
    assert date_order(["10/05/2026", "10/06/2026", "10/07/2026"], daily=True) == (False, "consecutive")
    # An enquiries log is not daily, so the report week settles it.
    assert date_order(["10/05/2026", "10/06/2026"], near=date(2026, 10, 11)) == (False, "nearest")
    assert date_order(["05/10/2026", "06/10/2026"], near=date(2026, 10, 11)) == (True, "nearest")
    assert date_order(["05/10/2026"]) == (True, "default")


def test_enquiries_with_a_time_on_the_date_are_not_lost(tmp_path):
    path = tmp_path / "enquiries.csv"
    path.write_text(
        "date,name,company,designation,message,source\n"
        '2026-10-13 14:22:10,Omar Haddad,Summit Earthworks,Fleet Manager,"Need a demo.\nSecond line | with a pipe.",google_ads\n'
        "2026-10-15T09:30:00Z,Chloe Martin,Beacon Field,Director,A quote for trucks please,website\n"
        "sometime last week,No Date,Co,Director,Need a demo,website\n",
        encoding="utf-8",
    )
    notes = []
    rows = load_enquiries(path, notes=notes)
    assert [row["date"] for row in rows] == [date(2026, 10, 13), date(2026, 10, 15)]
    assert rows[0]["message"] == "Need a demo. Second line | with a pipe."
    assert notes == ["enquiries.csv: 1 row has a date that could not be read (first: 'sometime last week') and was left out."]


# ---- the whole run -----------------------------------------------------------------


def test_report_from_a_real_shaped_linkedin_export_and_a_rupee_definitions_file(tmp_path, capsys):
    lines = ['"Campaign Performance Report (in UTC)"', "", "\t".join(["Start Date (in UTC)", "Campaign Name", "Total Spent", "Impressions", "Clicks"])]
    lines += ["\t".join([day.strftime("%m/%d/%Y"), "LinkedIn - Fleet directors", "1,000.50" if day.day > 11 else "500.25", "1000", "10"]) for day in DAYS]
    (tmp_path / "linkedin.csv").write_bytes(b"\xff\xfe" + "\r\n".join(lines).encode("utf-16-le"))
    (tmp_path / "definitions.yaml").write_text(f'currency: INR\ncurrency_symbol: "{RUPEE}"\nrounding: 2\n', encoding="utf-8")
    code, out, err = run_cli(capsys, "build", "--linkedin", tmp_path / "linkedin.csv", "--enquiries", SAMPLES / "enquiries.csv",
                             "--definitions", tmp_path / "definitions.yaml", "--week-ending", "2026-10-18", "--out", tmp_path / "out")
    assert code == 0 and err == ""
    # 7 x 1,000.50 = 7,003.50 this week. 7 x 500.25 = 3,501.75 last week. Exactly double.
    assert f"LinkedIn spend up 100% ({RUPEE}3,501.75 to {RUPEE}7,003.50)." in out
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert f"| LinkedIn | {RUPEE}7,003.50 | {RUPEE}3,501.75 | +100% | 70 | 70 | 0% | 7,000 | 7,000 |" in markdown
