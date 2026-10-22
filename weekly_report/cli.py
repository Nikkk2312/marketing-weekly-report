"""Command line entry point.

    python -m weekly_report build --google samples/google_ads.csv --linkedin samples/linkedin.csv \
        --enquiries samples/enquiries.csv --week-ending 2026-10-18 --out out
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

from .deck import build_deck
from .definitions import load_definitions
from .enquiries import classify, enquiries_in_words
from .loaders import load_enquiries, load_platform_csv
from .markdown import build_markdown
from .metrics import campaign_table, change, change_words, fmt_money, last_complete_week, totals, week_bounds

HERE = Path(__file__).resolve().parent.parent
PLATFORM_NAMES = {"google": "Google Ads", "linkedin": "LinkedIn"}


def pct_text(now: float, before: float) -> str:
    value = change(now, before)
    if value is None:
        return "new" if now else "n/a"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.0f}%"


def rule_based_what_changed(report: dict) -> list[str]:
    lines = list(report["spend_lines"])
    lines.append(report["enquiry_sentence"])
    movers = [c for c in report["campaigns"] if c["spend_change"] is not None]
    if movers:
        biggest = max(movers, key=lambda c: abs(c["spend_change"]))
        if abs(biggest["spend_change"]) >= 10:
            direction = "up" if biggest["spend_change"] > 0 else "down"
            lines.append(f"Biggest campaign move: {biggest['campaign']} spend {direction} {abs(biggest['spend_change']):.0f}%.")
    costly = [c for c in report["campaigns"] if c["clicks"] and c["last_clicks"] and c["last_spend"]]
    for c in costly:
        last_cpc = c["last_spend"] / c["last_clicks"]
        if last_cpc and (c["cpc"] - last_cpc) / last_cpc >= 0.25:
            lines.append(f"Cost per click on {c['campaign']} rose from {report['fmt_cpc'](last_cpc)} to {report['fmt_cpc'](c['cpc'])}.")
    return lines


def rule_based_next_week(report: dict) -> list[str]:
    d = report["definitions"]
    lines = list(d.get("next_week") or [])
    for c in report["campaigns"]:
        if c["clicks"] and c["last_clicks"] and c["last_spend"]:
            last_cpc = c["last_spend"] / c["last_clicks"]
            if last_cpc and (c["cpc"] - last_cpc) / last_cpc >= 0.25:
                lines.append(f"Check search terms and bids on {c['campaign']}: cost per click is up a quarter or more.")
    if not report["genuine_this_week"]:
        lines.append("Review the enquiries that were not counted as genuine, in case the rules are too strict.")
    if not lines:
        lines.append("Keep the current campaigns running and review again next week.")
    return lines


def build_report(google_rows, linkedin_rows, enquiries, definitions, week_ending: date, use_ai: bool = False) -> dict:
    this_start, this_end = week_bounds(week_ending)
    last_start, last_end = this_start - timedelta(days=7), this_start - timedelta(days=1)
    rows = google_rows + linkedin_rows
    now = totals(rows, this_start, this_end, definitions)
    before = totals(rows, last_start, last_end, definitions)
    empty = {"spend": 0.0, "clicks": 0.0, "impressions": 0.0, "conversions": 0.0}
    platform_rows = [(PLATFORM_NAMES[p], now.get(p, empty), before.get(p, empty)) for p in ("google", "linkedin") if p in now or p in before]

    judged = classify(enquiries, definitions)
    genuine_now = [e for e in judged if e["genuine"] and this_start <= e["date"] <= this_end]
    genuine_before = [e for e in judged if e["genuine"] and last_start <= e["date"] <= last_end]
    not_genuine_now = [e for e in judged if not e["genuine"] and this_start <= e["date"] <= this_end]
    not_genuine_note = (f"{len(not_genuine_now)} other enquiries came in and were not counted: " + "; ".join(f"{e['name']} ({e['reason']})" for e in not_genuine_now[:6]) + ".") if not_genuine_now else "No other enquiries came in."

    symbol = definitions.get("currency_symbol", "")
    spend_lines = []
    for name, n, b in platform_rows:
        spend_lines.append(change_words(n["spend"], b["spend"], f"{name} spend", money=True, symbol=symbol))
        spend_lines.append(change_words(n["clicks"], b["clicks"], f"{name} clicks"))

    report = {
        "definitions": definitions,
        "week_start": this_start,
        "week_end": this_end,
        "week_label": f"{this_start.strftime('%d %b')} to {this_end.strftime('%d %b %Y')}",
        "brand_line": definitions.get("brand_line", "Prepared with marketing-weekly-report"),
        "fmt_money": lambda v: fmt_money(v, definitions),
        "fmt_cpc": lambda v: fmt_money(v, dict(definitions, rounding=2)),
        "platform_name": lambda key: PLATFORM_NAMES.get(key, key),
        "pct": pct_text,
        "platform_rows": platform_rows,
        "spend_lines": spend_lines,
        "enquiry_sentence": enquiries_in_words(len(genuine_now), len(genuine_before)),
        "genuine_this_week": genuine_now,
        "not_genuine_note": not_genuine_note,
        "campaigns": campaign_table(rows, (this_start, this_end), (last_start, last_end), definitions),
        "all_enquiries": judged,
    }
    report["what_changed"] = rule_based_what_changed(report)
    report["what_changed_source"] = ""
    if use_ai:
        from .ai import draft_what_changed

        drafted = draft_what_changed(report)
        if drafted:
            report["what_changed"], report["what_changed_source"] = drafted
    report["next_week"] = rule_based_next_week(report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="marketing-weekly-report", description="Ad CSV exports in, six slide deck and Markdown out.")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="Build the deck and the Markdown report.")
    build.add_argument("--google", help="Google Ads campaign CSV export")
    build.add_argument("--linkedin", help="LinkedIn Campaign Manager CSV export")
    build.add_argument("--enquiries", required=True, help="enquiries CSV: date, name, company, designation, message, source")
    build.add_argument("--definitions", default=str(HERE / "config" / "definitions.yaml"))
    build.add_argument("--week-ending", default=None, help="any date in the report week, YYYY-MM-DD (default: last complete week)")
    build.add_argument("--out", default="out")
    build.add_argument("--ai", action="store_true", help="draft the what changed slide with Claude or Gemini if a key is set")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.google and not args.linkedin:
        raise SystemExit("Give at least one of --google or --linkedin")
    definitions = load_definitions(args.definitions)
    google_rows = load_platform_csv(args.google, "google") if args.google else []
    linkedin_rows = load_platform_csv(args.linkedin, "linkedin") if args.linkedin else []
    enquiries = load_enquiries(args.enquiries)
    week_ending = date.fromisoformat(args.week_ending) if args.week_ending else last_complete_week(date.today())[1]

    report = build_report(google_rows, linkedin_rows, enquiries, definitions, week_ending, use_ai=args.ai)
    out = Path(args.out)
    stamp = report["week_end"].isoformat()
    deck = build_deck(report, out / f"weekly-report-{stamp}.pptx")
    md = build_markdown(report, out / "report.md")
    print(f"Report for {report['week_label']}")
    for line in report["spend_lines"]:
        print("  " + line)
    print("  " + report["enquiry_sentence"])
    print(f"  wrote {deck} and {md}")
    return 0
