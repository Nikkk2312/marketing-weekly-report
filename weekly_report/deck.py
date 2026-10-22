"""Build the six slide PowerPoint with python-pptx.

Slides: 1 title, 2 spend and clicks, 3 enquiries in words, 4 campaign table,
5 what changed, 6 next week. Plain layout, one idea per slide.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

INK = RGBColor(0x22, 0x22, 0x22)
MUTED = RGBColor(0x66, 0x66, 0x66)
ACCENT = RGBColor(0x1F, 0x4D, 0x7A)
HEADER_FILL = RGBColor(0xE8, 0xEE, 0xF5)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def _slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])  # blank


def _text(slide, left, top, width, height, text, size=18, bold=False, colour=INK):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    para = frame.paragraphs[0]
    para.text = text
    para.font.size = Pt(size)
    para.font.bold = bold
    para.font.color.rgb = colour
    return box


def _bullets(slide, left, top, width, height, lines, size=18):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    for index, line in enumerate(lines):
        para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        para.text = line
        para.font.size = Pt(size)
        para.font.color.rgb = INK
        para.space_after = Pt(10)
    return box


def _title(slide, text, subtitle=None):
    _text(slide, Inches(0.6), Inches(0.4), Inches(12), Inches(0.8), text, size=30, bold=True, colour=ACCENT)
    if subtitle:
        _text(slide, Inches(0.6), Inches(1.1), Inches(12), Inches(0.5), subtitle, size=14, colour=MUTED)


def _table(slide, left, top, width, headers, rows, col_widths=None, size=13):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), left, top, width, Inches(0.4) * (len(rows) + 1))
    table = shape.table
    for col, header in enumerate(headers):
        cell = table.cell(0, col)
        cell.text = header
        cell.fill.solid()
        cell.fill.fore_color.rgb = HEADER_FILL
        for para in cell.text_frame.paragraphs:
            para.font.size = Pt(size)
            para.font.bold = True
            para.font.color.rgb = INK
    for r, row in enumerate(rows, start=1):
        for col, value in enumerate(row):
            cell = table.cell(r, col)
            cell.text = str(value)
            for para in cell.text_frame.paragraphs:
                para.font.size = Pt(size)
                para.font.color.rgb = INK
    if col_widths:
        for col, w in enumerate(col_widths):
            table.columns[col].width = Inches(w)
    return shape


def build_deck(report: dict, path: str | Path) -> Path:
    """report is the dict assembled by cli.build_report."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    d = report["definitions"]
    money = report["fmt_money"]

    # 1 Title
    s = _slide(prs)
    _text(s, Inches(0.6), Inches(2.4), Inches(12), Inches(1), "Weekly marketing report", size=40, bold=True, colour=ACCENT)
    _text(s, Inches(0.6), Inches(3.4), Inches(12), Inches(0.6), report["week_label"], size=22)
    _text(s, Inches(0.6), Inches(4.1), Inches(12), Inches(0.5), report["brand_line"], size=14, colour=MUTED)

    # 2 Spend and clicks
    s = _slide(prs)
    _title(s, "Spend and clicks", f"This week against last week, {d['currency']}, campaigns in scope only")
    rows = []
    for platform, now, before in report["platform_rows"]:
        rows.append([platform, money(now["spend"]), money(before["spend"]), report["pct"](now["spend"], before["spend"]),
                     f"{now['clicks']:,.0f}", f"{before['clicks']:,.0f}", report["pct"](now["clicks"], before["clicks"]),
                     f"{now['impressions']:,.0f}", f"{before['impressions']:,.0f}"])
    _table(s, Inches(0.6), Inches(1.8), Inches(12), ["Platform", "Spend", "Last week", "Change", "Clicks", "Last week", "Change", "Impressions", "Last week"], rows,
           col_widths=[1.8, 1.3, 1.3, 1.0, 1.2, 1.2, 1.0, 1.6, 1.6])
    _bullets(s, Inches(0.6), Inches(1.9) + Inches(0.45) * (len(rows) + 1), Inches(12), Inches(2), report["spend_lines"], size=16)

    # 3 Enquiries
    s = _slide(prs)
    _title(s, "Genuine enquiries", "Website and ads together. Genuine means a buyer role asking about what we sell.")
    _text(s, Inches(0.6), Inches(1.8), Inches(12), Inches(0.7), report["enquiry_sentence"], size=22, bold=True)
    if report["genuine_this_week"]:
        rows = [[e["date"].isoformat(), e["name"], e["company"], e["designation"], d["sources"].get(e["source"], e["source"])] for e in report["genuine_this_week"]]
        _table(s, Inches(0.6), Inches(2.7), Inches(12), ["Date", "Name", "Company", "Designation", "Source"], rows, col_widths=[1.4, 2.4, 3.0, 3.2, 2.0])
    else:
        _text(s, Inches(0.6), Inches(2.7), Inches(12), Inches(0.6), report["not_genuine_note"], size=16, colour=MUTED)

    # 4 Campaign table
    s = _slide(prs)
    _title(s, "Campaigns", "Spend, clicks and cost per click this week, with the spend change against last week")
    rows = [[c["campaign"], report["platform_name"](c["platform"]), money(c["spend"]), f"{c['clicks']:,.0f}", report["fmt_cpc"](c["cpc"]) if c["clicks"] else "n/a",
             report["pct"](c["spend"], c["last_spend"])] for c in report["campaigns"]]
    if rows:
        _table(s, Inches(0.6), Inches(1.8), Inches(12), ["Campaign", "Platform", "Spend", "Clicks", "CPC", "Spend change"], rows, col_widths=[4.6, 1.6, 1.5, 1.3, 1.3, 1.7])
    else:
        _text(s, Inches(0.6), Inches(1.8), Inches(12), Inches(0.6), "No campaign in scope had spend this week or last week.", size=16)

    # 5 What changed
    s = _slide(prs)
    _title(s, "What changed", report.get("what_changed_source", ""))
    _bullets(s, Inches(0.6), Inches(1.8), Inches(12), Inches(5), report["what_changed"], size=18)

    # 6 Next week
    s = _slide(prs)
    _title(s, "Next week")
    _bullets(s, Inches(0.6), Inches(1.6), Inches(12), Inches(5), report["next_week"], size=18)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))
    return path
