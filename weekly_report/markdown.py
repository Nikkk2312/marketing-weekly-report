"""Write report.md, the same content as the deck in plain Markdown."""

from __future__ import annotations

from pathlib import Path

from .definitions import source_name
from .errors import InputError
from .metrics import fmt_int


def _cell(value) -> str:
    """A pipe or a line break inside a cell would break the table."""
    return " ".join(str(value).split()).replace("|", "\\|")


def _table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(c) for c in row) + " |")
    return "\n".join(lines)


def markdown_text(report: dict) -> str:
    d = report["definitions"]
    money = report["fmt_money"]
    parts = [f"# Weekly marketing report, {report['week_label']}", "", report["brand_line"], ""]

    parts += ["## Spend and clicks", ""]
    rows = [[p, money(n["spend"]), money(b["spend"]), report["pct"](n["spend"], b["spend"]), fmt_int(n["clicks"]), fmt_int(b["clicks"]), report["pct"](n["clicks"], b["clicks"]), fmt_int(n["impressions"]), fmt_int(b["impressions"])]
            for p, n, b in report["platform_rows"]]
    if rows:
        parts.append(_table(["Platform", "Spend", "Last week", "Change", "Clicks", "Last week", "Change", "Impressions", "Last week"], rows))
        parts.append("")
    parts += [f"- {line}" for line in report["spend_lines"]]
    parts.append("")

    parts += ["## Genuine enquiries", "", report["enquiry_sentence"], ""]
    if report["genuine_this_week"]:
        rows = [[e["date"].isoformat(), e["name"], e["company"], e["designation"], source_name(e["source"], d), e["message"]] for e in report["genuine_this_week"]]
        parts.append(_table(["Date", "Name", "Company", "Designation", "Source", "Message"], rows))
        parts.append("")
    if report["not_genuine_note"]:
        parts.append(report["not_genuine_note"])
        parts.append("")

    parts += ["## Campaigns", ""]
    rows = [[c["campaign"], report["platform_name"](c["platform"]), money(c["spend"]), fmt_int(c["clicks"]), report["fmt_cpc"](c["cpc"]) if c["clicks"] else "n/a", report["pct"](c["spend"], c["last_spend"])] for c in report["campaigns"]]
    parts.append(_table(["Campaign", "Platform", "Spend", "Clicks", "CPC", "Spend change"], rows) if rows else "No campaign in scope had spend this week or last week.")
    parts.append("")

    parts += ["## What changed", ""]
    if report.get("what_changed_source"):
        parts.append(f"_{report['what_changed_source']}_")
        parts.append("")
    parts += [f"- {line}" for line in report["what_changed"]]
    parts.append("")
    parts += ["## Next week", ""]
    parts += [f"- {line}" for line in report["next_week"]]
    parts.append("")
    return "\n".join(parts)


def build_markdown(report: dict, path: str | Path) -> Path:
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:  # same bytes on Windows, macOS and Linux
            handle.write(markdown_text(report))
    except OSError as error:
        raise InputError(f"Could not write {path.as_posix()}: {error.strerror or error}. If the file is open in another program, close it and run again.") from None
    return path
