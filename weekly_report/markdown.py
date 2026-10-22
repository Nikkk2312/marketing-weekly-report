"""Write report.md, the same content as the deck in plain Markdown."""

from __future__ import annotations

from pathlib import Path


def _table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def build_markdown(report: dict, path: str | Path) -> Path:
    d = report["definitions"]
    money = report["fmt_money"]
    parts = [f"# Weekly marketing report, {report['week_label']}", "", report["brand_line"], ""]

    parts += ["## Spend and clicks", ""]
    rows = [[p, money(n["spend"]), money(b["spend"]), report["pct"](n["spend"], b["spend"]), f"{n['clicks']:,.0f}", f"{b['clicks']:,.0f}", report["pct"](n["clicks"], b["clicks"]), f"{n['impressions']:,.0f}", f"{b['impressions']:,.0f}"]
            for p, n, b in report["platform_rows"]]
    parts.append(_table(["Platform", "Spend", "Last week", "Change", "Clicks", "Last week", "Change", "Impressions", "Last week"], rows))
    parts.append("")
    parts += [f"- {line}" for line in report["spend_lines"]]
    parts.append("")

    parts += ["## Genuine enquiries", "", report["enquiry_sentence"], ""]
    if report["genuine_this_week"]:
        rows = [[e["date"].isoformat(), e["name"], e["company"], e["designation"], d["sources"].get(e["source"], e["source"]), e["message"]] for e in report["genuine_this_week"]]
        parts.append(_table(["Date", "Name", "Company", "Designation", "Source", "Message"], rows))
    else:
        parts.append(report["not_genuine_note"])
    parts.append("")

    parts += ["## Campaigns", ""]
    rows = [[c["campaign"], report["platform_name"](c["platform"]), money(c["spend"]), f"{c['clicks']:,.0f}", report["fmt_cpc"](c["cpc"]) if c["clicks"] else "n/a", report["pct"](c["spend"], c["last_spend"])] for c in report["campaigns"]]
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

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return path
