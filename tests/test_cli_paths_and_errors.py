"""Every command and flag, and one plain line for every mistake a first time user can make."""

import pytest

from tests.conftest import ROOT, SAMPLES, run_cli, slide_texts
from weekly_report.cli import main

GOOGLE, LINKEDIN, ENQUIRIES = SAMPLES / "google_ads.csv", SAMPLES / "linkedin.csv", SAMPLES / "enquiries.csv"
WEEK = ("--week-ending", "2026-10-18")


def expect_error(capsys, *args):
    code, out, err = run_cli(capsys, *args)
    assert code == 2, (out, err)
    assert err.startswith("Error: ") and "Traceback" not in err and len(err.strip().splitlines()) == 1
    return err


# ---- paths that work ---------------------------------------------------------------


def test_demo_builds_the_sample_week(tmp_path, capsys):
    code, out, err = run_cli(capsys, "demo", "--out", tmp_path)
    assert code == 0 and err == ""
    assert out.splitlines() == [
        "Report for 12 Oct to 18 Oct 2026",
        "  Google Ads spend up 19% ($8,092 to $9,663).",
        "  Google Ads clicks up 16% (1,038 to 1,201).",
        "  LinkedIn spend up 23% ($3,298 to $4,065).",
        "  LinkedIn clicks up 23% (319 to 393).",
        "  3 genuine enquiries this week, 2 last week.",
        f"  wrote {tmp_path.as_posix()}/weekly-report-2026-10-18.pptx and {tmp_path.as_posix()}/report.md",
    ]
    assert len(slide_texts(tmp_path / "weekly-report-2026-10-18.pptx")) == 6


def test_version(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0 and capsys.readouterr().out.startswith("marketing-weekly-report 0.")


@pytest.mark.parametrize("flag, path, name, other", [("--google", GOOGLE, "Google Ads", "LinkedIn"), ("--linkedin", LINKEDIN, "LinkedIn", "Google Ads")])
def test_one_platform_on_its_own(tmp_path, capsys, flag, path, name, other):
    code, out, err = run_cli(capsys, "build", flag, path, "--enquiries", ENQUIRIES, *WEEK, "--out", tmp_path)
    assert code == 0 and err == "" and f"{name} spend up" in out and other not in out
    markdown = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert f"| {name} | $" in markdown and f"| {other} | $" not in markdown  # the platform table has one row


def test_week_ending_takes_any_day_in_the_week(tmp_path, capsys):
    code, out, _ = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--week-ending", "2026-10-14", "--out", tmp_path)
    assert code == 0 and out.startswith("Report for 12 Oct to 18 Oct 2026") and (tmp_path / "weekly-report-2026-10-18.pptx").exists()


def test_week_with_no_genuine_enquiries_lists_who_was_not_counted(tmp_path, capsys):
    code, out, _ = run_cli(capsys, "build", "--google", GOOGLE, "--linkedin", LINKEDIN, "--enquiries", ENQUIRIES, "--week-ending", "2026-10-04", "--out", tmp_path)
    note = "3 enquiries came in and were not counted: Anita Rao (message mentions 'job'); Mark Ellis (designation 'Driver' is not a buyer role); Sunita Iyer (message mentions 'guest post')."
    assert code == 0 and "No genuine enquiries this week. Last week had 1." in out
    assert note in (tmp_path / "report.md").read_text(encoding="utf-8")
    slides = slide_texts(tmp_path / "weekly-report-2026-10-04.pptx")
    assert note in slides[2]
    assert "Review the enquiries that were not counted as genuine" in slides[5]


def test_not_counted_enquiries_are_listed_under_the_genuine_ones(tmp_path, capsys):
    run_cli(capsys, "demo", "--out", tmp_path)
    note = "2 other enquiries came in and were not counted: Ravi Kulkarni (message mentions 'partnership proposal'); Jake Morgan (designation 'Dispatcher' is not a buyer role)."
    assert note in (tmp_path / "report.md").read_text(encoding="utf-8")
    assert note in slide_texts(tmp_path / "weekly-report-2026-10-18.pptx")[2]


def test_enquiries_file_with_a_header_and_nothing_else(tmp_path, capsys):
    empty = tmp_path / "enquiries.csv"
    empty.write_text("date,name,company,designation,message,source\n", encoding="utf-8")
    code, out, err = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", empty, *WEEK, "--out", tmp_path / "out")
    assert code == 0 and "No genuine enquiries this week, and none last week." in out
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "No other enquiries came in." in markdown and "Review the enquiries" not in markdown


def test_custom_definitions_file_changes_what_is_counted(tmp_path, capsys):
    custom = tmp_path / "definitions.yaml"
    custom.write_text('currency_symbol: "$"\ncampaigns_in_scope: ["Brand"]\ngenuine_enquiry:\n  designation_required: false\n', encoding="utf-8")
    code, out, err = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--definitions", custom, *WEEK, "--out", tmp_path / "out")
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert code == 0 and "| Brand - Kestrel | Google Ads |" in markdown and "Search - Fleet" not in markdown
    assert "Prepared with marketing-weekly-report" in markdown


# ---- notes that do not stop a run --------------------------------------------------


def test_week_outside_the_export_is_explained(tmp_path, capsys):
    code, out, err = run_cli(capsys, "build", "--google", GOOGLE, "--linkedin", LINKEDIN, "--enquiries", ENQUIRIES, "--week-ending", "2026-11-29", "--out", tmp_path)
    assert code == 0
    assert "Note: google_ads.csv covers 21 Sep 2026 to 18 Oct 2026. Nothing in it falls in the report week (23 Nov to 29 Nov 2026) or the week before. Pass --week-ending" in err
    assert "Google Ads had no spend in scope this week or last week." in out
    markdown = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "| Platform |" not in markdown  # no table with a header and no rows
    assert "- LinkedIn had no spend in scope this week or last week." in markdown
    assert "No campaign in scope had spend this week or last week." in markdown
    slides = slide_texts(tmp_path / "weekly-report-2026-11-29.pptx")
    assert len(slides) == 6 and "Google Ads had no spend in scope" in slides[1]


def test_no_campaign_in_scope_names_the_campaigns_found(tmp_path, capsys):
    custom = tmp_path / "definitions.yaml"
    custom.write_text('campaigns_in_scope: ["Nothing like this"]\n', encoding="utf-8")
    code, out, err = run_cli(capsys, "build", "--linkedin", LINKEDIN, "--enquiries", ENQUIRIES, "--definitions", custom, *WEEK, "--out", tmp_path / "out")
    assert code == 0
    assert "linkedin.csv: no campaign matches campaigns_in_scope" in err
    assert "LinkedIn - Brand awareness, LinkedIn - Case study retargeting, LinkedIn - Fleet directors" in err


def test_partial_weeks_are_flagged(tmp_path, capsys):
    _, _, err = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--week-ending", "2026-10-25", "--out", tmp_path)
    assert "google_ads.csv ends on 18 Oct 2026, so the report week (19 Oct to 25 Oct 2026) is not complete in it." in err
    _, out, err = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--week-ending", "2026-09-27", "--out", tmp_path)
    assert "google_ads.csv starts on 21 Sep 2026, so last week is not complete in it" in err
    assert "Google Ads spend came to $6,981. Last week was zero, so there is no comparison." in out


def test_a_misspelt_setting_is_pointed_out(tmp_path, capsys):
    custom = tmp_path / "definitions.yaml"
    custom.write_text("campaign_in_scope: [Search]\ngenuine_enquiry:\n  designation_requird: false\n", encoding="utf-8")
    code, _, err = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--definitions", custom, *WEEK, "--out", tmp_path / "out")
    assert code == 0
    assert "a setting the tool does not use: campaign_in_scope. Check the spelling." in err
    assert "genuine_enquiry has a setting the tool does not use: designation_requird." in err


def test_ai_flag_without_a_key_falls_back_and_says_so(tmp_path, capsys):
    code, _, err = run_cli(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, *WEEK, "--out", tmp_path, "--ai")
    assert code == 0
    assert "Note: --ai was passed but neither ANTHROPIC_API_KEY nor GEMINI_API_KEY is set, so the rule based bullets were used." in err
    assert "Drafted by" not in (tmp_path / "report.md").read_text(encoding="utf-8")


# ---- mistakes that stop a run with one plain line ----------------------------------


def test_missing_files(tmp_path, capsys):
    nope = tmp_path / "nope.csv"
    assert "Google Ads file not found" in expect_error(capsys, "build", "--google", nope, "--enquiries", ENQUIRIES)
    assert "LinkedIn file not found" in expect_error(capsys, "build", "--linkedin", nope, "--enquiries", ENQUIRIES)
    assert "Enquiries file not found" in expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", nope)
    assert "Definitions file not found" in expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--definitions", tmp_path / "nope.yaml")


def test_a_folder_where_a_file_belongs(tmp_path, capsys):
    assert "Could not read the Google Ads file" in expect_error(capsys, "build", "--google", tmp_path, "--enquiries", ENQUIRIES)


def test_empty_file(tmp_path, capsys):
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert "empty.csv is empty." in expect_error(capsys, "build", "--google", empty, "--enquiries", ENQUIRIES)
    assert "empty.csv is empty." in expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", empty)


def test_wrong_columns(tmp_path, capsys):
    wrong = tmp_path / "wrong.csv"
    wrong.write_text("Name,Amount\nx,1\n", encoding="utf-8")
    err = expect_error(capsys, "build", "--google", wrong, "--enquiries", ENQUIRIES)
    assert "could not find a column for the campaign name, the day, clicks and cost or spend. Columns found: Name, Amount." in err
    err = expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", wrong)
    assert "wrong.csv is missing the columns date, company, designation, message and source." in err


def test_export_without_a_day_column_says_how_to_get_one(tmp_path, capsys):
    summary = tmp_path / "summary.csv"
    summary.write_text("Campaign,Impr.,Clicks,Cost\nSearch - Fleet,1500,50,1234.50\n", encoding="utf-8")
    err = expect_error(capsys, "build", "--google", summary, "--enquiries", ENQUIRIES)
    assert "could not find a column for the day" in err and "add the Day segment" in err and "daily time breakdown" in err


def test_bad_week_ending(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["build", "--google", str(GOOGLE), "--enquiries", str(ENQUIRIES), "--week-ending", "18/10/2026"])
    assert stop.value.code == 2
    assert "'18/10/2026' is not a date. Use YYYY-MM-DD, for example 2026-10-18." in capsys.readouterr().err


def test_no_platform_given(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["build", "--enquiries", str(ENQUIRIES)])
    assert stop.value.code == 2 and "give at least one of --google or --linkedin" in capsys.readouterr().err


def test_definitions_that_are_not_yaml(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("campaigns_in_scope: [1, 2\n", encoding="utf-8")
    assert "bad.yaml is not valid YAML" in expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--definitions", bad)


def test_definitions_with_the_wrong_kind_of_value(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("rounding: two\nsources: website\ngenuine_enquiry:\n  designation_required: sometimes\n  designation_allowlist: {a: 1}\n", encoding="utf-8")
    err = expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, "--definitions", bad)
    assert "rounding must be a whole number from 0 to 4, got 'two'" in err
    assert "sources must be a list of code: name pairs" in err
    assert "genuine_enquiry.designation_required must be true or false, got 'sometimes'" in err
    assert "genuine_enquiry.designation_allowlist must be a list of words" in err


def test_out_that_is_a_file(tmp_path, capsys):
    taken = tmp_path / "taken"
    taken.write_text("x", encoding="utf-8")
    assert "--out must be a folder" in expect_error(capsys, "build", "--google", GOOGLE, "--enquiries", ENQUIRIES, *WEEK, "--out", taken)


def test_deck_that_cannot_be_written_is_explained(tmp_path, capsys, monkeypatch):
    def locked(self, path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("pptx.presentation.Presentation.save", locked)
    err = expect_error(capsys, "demo", "--out", tmp_path)
    assert "Could not write" in err and "If the deck is open in PowerPoint, close it and run again." in err


def test_demo_uses_the_definitions_file_in_the_repo():
    assert (ROOT / "config" / "definitions.yaml").exists() and (ROOT / "samples" / "linkedin.csv").exists()
