"""Command line entry point.

    python -m weekly_report demo
    python -m weekly_report build --google samples/google_ads.csv --linkedin samples/linkedin.csv \
        --enquiries samples/enquiries.csv --week-ending 2026-10-18 --out out
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from . import __version__
from .deck import build_deck
from .definitions import definition_warnings, load_definitions
from .enquiries import classify, enquiries_in_words
from .errors import InputError
from .loaders import PLATFORM_LABELS, load_enquiries, load_platform_csv
from .markdown import build_markdown
from .metrics import campaign_table, change_words, coverage_notes, cpc_risers, fmt_money, last_complete_week, pct_text, totals, week_bounds, week_label, whole_percent

HERE = Path(__file__).resolve().parent.parent
PLATFORM_NAMES = PLATFORM_LABELS
DEMO_WEEK = "2026-10-18"  # the sample data covers 21 Sep to 18 Oct 2026
MAX_PER_CAMPAIGN_LINES = 3  # so a week with many movers still fits on one slide


def not_counted_note(not_counted: list[dict], any_genuine: bool) -> str:
    """One sentence naming the enquiries that came in this week and were not counted, with the reason for each."""
    if not not_counted:
        return "" if any_genuine else "No other enquiries came in."
    count = len(not_counted)
    names = "; ".join(f"{e['name'] or 'No name'} ({e['reason']})" for e in not_counted[:6])
    more = f"; and {count - 6} more in the enquiries file" if count > 6 else ""
    what = ("other " if any_genuine else "") + ("enquiry" if count == 1 else "enquiries")
    return f"{count} {what} came in and {'was' if count == 1 else 'were'} not counted: {names}{more}."


def rule_based_what_changed(report: dict) -> list[str]:
    lines = list(report["spend_lines"])
    lines.append(report["enquiry_sentence"])
    movers = [c for c in report["campaigns"] if c["spend_change"] is not None]
    if movers:
        biggest = max(movers, key=lambda c: abs(c["spend_change"]))
        if abs(biggest["spend_change"]) >= 10:
            direction = "up" if biggest["spend_change"] > 0 else "down"
            lines.append(f"Biggest campaign move: {biggest['campaign']} spend {direction} {abs(whole_percent(biggest['spend_change']))}%.")
    risers = cpc_risers(report["campaigns"])
    for c, last_cpc in risers[:MAX_PER_CAMPAIGN_LINES]:
        lines.append(f"Cost per click on {c['campaign']} rose from {report['fmt_cpc'](last_cpc)} to {report['fmt_cpc'](c['cpc'])}.")
    if len(risers) > MAX_PER_CAMPAIGN_LINES:
        rest = len(risers) - MAX_PER_CAMPAIGN_LINES
        lines.append(f"Cost per click also rose by a quarter or more on {rest} other {'campaign' if rest == 1 else 'campaigns'}. See the campaign table.")
    return lines


def rule_based_next_week(report: dict) -> list[str]:
    d = report["definitions"]
    lines = list(d.get("next_week") or [])
    risers = cpc_risers(report["campaigns"])
    for c, _ in risers[:MAX_PER_CAMPAIGN_LINES]:
        lines.append(f"Check search terms and bids on {c['campaign']}: cost per click is up a quarter or more.")
    if len(risers) > MAX_PER_CAMPAIGN_LINES:
        rest = len(risers) - MAX_PER_CAMPAIGN_LINES
        lines.append(f"Do the same check on the {rest} other {'campaign' if rest == 1 else 'campaigns'} where cost per click is up a quarter or more.")
    if not report["genuine_this_week"] and report["not_counted_this_week"]:
        lines.append("Review the enquiries that were not counted as genuine, in case the rules are too strict.")
    if not lines:
        lines.append("Keep the current campaigns running and review again next week.")
    return lines


def build_report(google_rows, linkedin_rows, enquiries, definitions, week_ending: date, use_ai: bool = False, platforms=None, notes: list[str] | None = None) -> dict:
    """Work out everything the deck and the Markdown show.

    platforms names the exports that were given ("google", "linkedin"), so a
    platform with nothing to count is said in words. Left out, it is every
    platform that has rows. notes collects lines for the person running the tool.
    """
    notes = notes if notes is not None else []
    this_start, this_end = week_bounds(week_ending)
    last_start, last_end = this_start - timedelta(days=7), this_start - timedelta(days=1)
    by_platform = {"google": google_rows, "linkedin": linkedin_rows}
    if platforms is None:
        platforms = [p for p, platform_rows in by_platform.items() if platform_rows]
    rows = google_rows + linkedin_rows
    now = totals(rows, this_start, this_end, definitions)
    before = totals(rows, last_start, last_end, definitions)
    empty = {"spend": 0.0, "clicks": 0.0, "impressions": 0.0, "conversions": 0.0}
    platform_rows = [(PLATFORM_NAMES[p], now.get(p, empty), before.get(p, empty)) for p in ("google", "linkedin") if p in now or p in before]

    judged = classify(enquiries, definitions)
    judged.sort(key=lambda e: e["date"])  # a stable sort: the file's own order is kept within a day
    genuine_now = [e for e in judged if e["genuine"] and this_start <= e["date"] <= this_end]
    genuine_before = [e for e in judged if e["genuine"] and last_start <= e["date"] <= last_end]
    not_genuine_now = [e for e in judged if not e["genuine"] and this_start <= e["date"] <= this_end]

    def money(value: float) -> str:
        return fmt_money(value, definitions)

    spend_lines = []
    for name, n, b in platform_rows:
        spend_lines.append(change_words(n["spend"], b["spend"], f"{name} spend", money))
        spend_lines.append(change_words(n["clicks"], b["clicks"], f"{name} clicks"))
    for p in ("google", "linkedin"):
        if p in platforms and p not in now and p not in before:
            spend_lines.append(f"{PLATFORM_NAMES[p]} had no spend in scope this week or last week.")

    report = {
        "definitions": definitions,
        "week_start": this_start,
        "week_end": this_end,
        "week_label": week_label(this_start, this_end),
        "brand_line": definitions.get("brand_line") or "Prepared with marketing-weekly-report",
        "fmt_money": money,
        "fmt_cpc": lambda v: fmt_money(v, dict(definitions, rounding=2)),
        "platform_name": lambda key: PLATFORM_NAMES.get(key, key),
        "pct": pct_text,
        "platform_rows": platform_rows,
        "spend_lines": spend_lines,
        "enquiry_sentence": enquiries_in_words(len(genuine_now), len(genuine_before)),
        "genuine_this_week": genuine_now,
        "not_counted_this_week": not_genuine_now,
        "not_genuine_note": not_counted_note(not_genuine_now, bool(genuine_now)),
        "campaigns": campaign_table(rows, (this_start, this_end), (last_start, last_end), definitions),
        "all_enquiries": judged,
    }
    report["what_changed"] = rule_based_what_changed(report)
    report["what_changed_source"] = ""
    if use_ai:
        from .ai import draft_what_changed

        drafted = draft_what_changed(report, notes=notes)
        if drafted:
            report["what_changed"], report["what_changed_source"] = drafted
    report["next_week"] = rule_based_next_week(report)
    return report


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a date. Use YYYY-MM-DD, for example 2026-10-18.") from None


def _default_definitions() -> str:
    """config/definitions.yaml next to the code, or in the folder you run from when the package is installed."""
    beside_code = HERE / "config" / "definitions.yaml"
    return str(beside_code if beside_code.exists() else Path("config") / "definitions.yaml")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="marketing-weekly-report", description="Ad CSV exports in, six slide deck and Markdown out.")
    parser.add_argument("--version", action="version", version=f"marketing-weekly-report {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="Build the deck and the Markdown report from your exports.")
    build.add_argument("--google", help="Google Ads campaign CSV export, one row per campaign per day")
    build.add_argument("--linkedin", help="LinkedIn Campaign Manager CSV export, one row per campaign per day")
    build.add_argument("--enquiries", required=True, help="enquiries CSV: date, name, company, designation, message, source")
    build.add_argument("--definitions", default=None, help="definitions YAML (default: config/definitions.yaml)")
    build.add_argument("--week-ending", type=_iso_date, default=None, help="any date in the report week, YYYY-MM-DD (default: the last complete week)")
    build.add_argument("--out", default="out", help="folder to write to (default: out)")
    build.add_argument("--ai", action="store_true", help="draft the what changed slide with Claude or Gemini if a key is set")

    demo = sub.add_parser("demo", help="Build the report from the sample data that ships with the tool.")
    demo.add_argument("--out", default="out", help="folder to write to (default: out)")
    return parser


def run(google, linkedin, enquiries_path, definitions_path, week_ending: date | None, out, use_ai: bool = False) -> int:
    notes: list[str] = []
    definitions = load_definitions(definitions_path or _default_definitions())
    notes += definition_warnings(definitions)
    if week_ending is None:
        week_ending = last_complete_week(date.today())[1]
    this_week = week_bounds(week_ending)
    last_week = (this_week[0] - timedelta(days=7), this_week[0] - timedelta(days=1))

    out = Path(out)
    if out.exists() and not out.is_dir():
        raise InputError(f"--out must be a folder, and {out.as_posix()} is a file.")

    rows = {"google": [], "linkedin": []}
    for platform, path in (("google", google), ("linkedin", linkedin)):
        if path:
            rows[platform] = load_platform_csv(path, platform, near=this_week[1], notes=notes)
            notes += coverage_notes(rows[platform], Path(path).name, this_week, last_week, definitions)
    enquiries = load_enquiries(enquiries_path, near=this_week[1], notes=notes)

    given = [platform for platform, path in (("google", google), ("linkedin", linkedin)) if path]
    report = build_report(rows["google"], rows["linkedin"], enquiries, definitions, week_ending, use_ai=use_ai, platforms=given, notes=notes)
    deck = build_deck(report, out / f"weekly-report-{report['week_end'].isoformat()}.pptx")
    md = build_markdown(report, out / "report.md")

    print(f"Report for {report['week_label']}")
    for line in report["spend_lines"]:
        print("  " + line)
    print("  " + report["enquiry_sentence"])
    print(f"  wrote {deck.as_posix()} and {md.as_posix()}")
    sys.stdout.flush()  # so the notes come after the summary when both go to one file
    for note in notes:
        print(f"Note: {note}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a rupee or euro sign must not crash an old Windows console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            samples = HERE / "samples"
            if not (samples / "google_ads.csv").exists():
                raise InputError("The sample data is not here. Run the demo from the cloned folder: python -m weekly_report demo")
            return run(samples / "google_ads.csv", samples / "linkedin.csv", samples / "enquiries.csv", HERE / "config" / "definitions.yaml", date.fromisoformat(DEMO_WEEK), args.out)
        if not args.google and not args.linkedin:
            parser.error("give at least one of --google or --linkedin")
        return run(args.google, args.linkedin, args.enquiries, args.definitions, args.week_ending, args.out, use_ai=args.ai)
    except InputError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
