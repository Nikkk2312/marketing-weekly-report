"""Build the six slide PowerPoint with python-pptx.

Slides: 1 title, 2 spend and clicks, 3 enquiries in words, 4 campaign table,
5 what changed, 6 next week. Plain layout, one idea per slide.

Everything is sized to stay on the slide. Long tables show the top rows and one
summary row, long names are shortened, and long bullet lists drop a font size.
The full detail is always in report.md.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from .definitions import source_name
from .errors import InputError
from .metrics import fmt_int

INK = RGBColor(0x22, 0x22, 0x22)
MUTED = RGBColor(0x66, 0x66, 0x66)
ACCENT = RGBColor(0x1F, 0x4D, 0x7A)
HEADER_FILL = RGBColor(0xE8, 0xEE, 0xF5)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
SLIDE_H_IN = 7.5
BOTTOM_MARGIN_IN = 0.4
TEXT_WIDTH_IN = 12.0

MAX_ENQUIRY_ROWS = 7  # then a line saying how many more are in report.md
ROOMY_ROWS = 8  # up to this many rows a table keeps the larger type
CAMPAIGN_TABLE_TOP_IN = 1.8
CAMPAIGN_NAME_CHARS = {13: 58, 12: 62}  # characters of a campaign name that fit on one line of its column, by type size


def shorten(text, limit: int, keep_end: bool = False) -> str:
    """Cut a long text to limit characters. keep_end keeps the start and the end of a name and cuts the middle."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    if not keep_end:
        return text[: limit - 3].rstrip(" ,;:-") + "..."
    tail = max(8, limit // 3)
    head = limit - tail - 5
    return f"{text[:head].rstrip()} ... {text[-tail:].lstrip()}"


def fit_lines(lines: list[str], height_in: float, sizes=(18, 16, 14, 12), width_in: float = TEXT_WIDTH_IN) -> tuple[int, list[str]]:
    """Pick the largest type size at which the lines fit in the space. Returns (size, lines to show).

    The width of a line of text is estimated from its length, on the safe
    side. If the list is still too long at the smallest size the last lines
    are replaced by one line pointing at report.md.
    """
    lines = [" ".join(str(line).split()) for line in lines]

    def height(size: int, shown: list[str]) -> float:
        per_line = max(20, int(width_in * 72 / (0.52 * size)))
        text_lines = sum(max(1, -(-len(line) // per_line)) for line in shown)
        return (text_lines * size * 1.2 + len(shown) * 10) / 72

    for size in sizes:
        if height(size, lines) <= height_in:
            return size, lines
    size = sizes[-1]
    shown = list(lines)
    more = "More in report.md."
    while len(shown) > 1 and height(size, shown + [more]) > height_in:
        shown.pop()
    return size, shown + [more]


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


def _bullets(slide, top_in: float, lines, sizes=(18, 16, 14, 12)):
    """A list of lines under each other, in the largest type that keeps them on the slide."""
    height_in = SLIDE_H_IN - BOTTOM_MARGIN_IN - top_in
    size, shown = fit_lines(lines, height_in, sizes)
    box = slide.shapes.add_textbox(Inches(0.6), Inches(top_in), Inches(TEXT_WIDTH_IN), Inches(height_in))
    frame = box.text_frame
    frame.word_wrap = True
    for index, line in enumerate(shown):
        para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        para.text = line
        para.font.size = Pt(size)
        para.font.color.rgb = INK
        para.space_after = Pt(10)
    return box


def _title(slide, text, subtitle=None):
    _text(slide, Inches(0.6), Inches(0.4), Inches(12), Inches(0.8), text, size=30, bold=True, colour=ACCENT)
    if subtitle:
        _text(slide, Inches(0.6), Inches(1.1), Inches(12), Inches(0.5), shorten(subtitle, 150), size=14, colour=MUTED)


def _table(slide, top_in: float, headers, rows, col_widths, size=13, row_height_in=0.4) -> float:
    """Draw a table 12 inches wide. Returns where it ends, in inches from the top of the slide."""
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(0.6), Inches(top_in), Inches(TEXT_WIDTH_IN), Inches(row_height_in) * (len(rows) + 1))
    table = shape.table
    for index in range(len(rows) + 1):
        table.rows[index].height = Inches(row_height_in)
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
    for col, w in enumerate(col_widths):
        table.columns[col].width = Inches(w)
    return top_in + row_height_in * (len(rows) + 1)


def campaign_rows_for_slide(report: dict) -> tuple[list[list[str]], int, float]:
    """The campaign table as the slide shows it. Returns (rows, type size, row height in inches).

    Campaigns come biggest spender first. As many as fit on the slide are
    shown, a long name taking two lines, and the rest are added up in one
    "Other campaigns" row. report.md always lists every campaign.
    """
    money, pct = report["fmt_money"], report["pct"]
    campaigns = report["campaigns"]
    size, row_height = (13, 0.4) if len(campaigns) <= ROOMY_ROWS else (12, 0.36)
    per_line = CAMPAIGN_NAME_CHARS[size]
    second_line = size * 1.2 / 72
    room = SLIDE_H_IN - BOTTOM_MARGIN_IN - CAMPAIGN_TABLE_TOP_IN - row_height  # under the header row

    names = [shorten(c["campaign"], 2 * per_line - 4, keep_end=True) for c in campaigns]
    heights = [row_height + (second_line if len(name) > per_line else 0) for name in names]
    shown = len(campaigns)
    while shown and sum(heights[:shown]) + (row_height if shown < len(campaigns) else 0) > room:
        shown -= 1
    if shown == len(campaigns) - 1 and sum(heights) <= room:
        shown = len(campaigns)

    rows = [[names[i], report["platform_name"](c["platform"]), money(c["spend"]), fmt_int(c["clicks"]),
             report["fmt_cpc"](c["cpc"]) if c["clicks"] else "n/a", pct(c["spend"], c["last_spend"])] for i, c in enumerate(campaigns[:shown])]
    rest = campaigns[shown:]
    if rest:
        spend, clicks, last_spend = (sum(c[key] for c in rest) for key in ("spend", "clicks", "last_spend"))
        rows.append([f"Other {len(rest)} {'campaign' if len(rest) == 1 else 'campaigns'} (listed in report.md)", "", money(spend), fmt_int(clicks),
                     report["fmt_cpc"](spend / clicks) if clicks else "n/a", pct(spend, last_spend)])
    return rows, size, row_height


def build_presentation(report: dict):
    """report is the dict assembled by cli.build_report. Returns the python-pptx Presentation."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    d = report["definitions"]
    money = report["fmt_money"]

    # The blank template carries its maker's name and a 2013 date in the file properties. Say what this file is instead.
    properties = prs.core_properties
    properties.title = f"Weekly marketing report, {report['week_label']}"
    properties.author = properties.last_modified_by = "marketing-weekly-report"
    properties.comments = ""
    properties.created = properties.modified = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    # 1 Title
    s = _slide(prs)
    _text(s, Inches(0.6), Inches(2.4), Inches(12), Inches(1), "Weekly marketing report", size=40, bold=True, colour=ACCENT)
    _text(s, Inches(0.6), Inches(3.4), Inches(12), Inches(0.6), report["week_label"], size=22)
    _text(s, Inches(0.6), Inches(4.1), Inches(12), Inches(0.5), shorten(report["brand_line"], 150), size=14, colour=MUTED)

    # 2 Spend and clicks
    s = _slide(prs)
    _title(s, "Spend and clicks", f"This week against last week, {d['currency']}, campaigns in scope only")
    rows = []
    for platform, now, before in report["platform_rows"]:
        rows.append([platform, money(now["spend"]), money(before["spend"]), report["pct"](now["spend"], before["spend"]),
                     fmt_int(now["clicks"]), fmt_int(before["clicks"]), report["pct"](now["clicks"], before["clicks"]),
                     fmt_int(now["impressions"]), fmt_int(before["impressions"])])
    end = 1.7
    if rows:
        end = _table(s, 1.8, ["Platform", "Spend", "Last week", "Change", "Clicks", "Last week", "Change", "Impressions", "Last week"], rows,
                     col_widths=[1.8, 1.3, 1.3, 1.0, 1.2, 1.2, 1.0, 1.6, 1.6])
    _bullets(s, end + 0.25, report["spend_lines"], sizes=(16, 14, 12))

    # 3 Enquiries
    s = _slide(prs)
    _title(s, "Genuine enquiries", "Website and ads together. Genuine means a buyer role asking about what we sell.")
    _text(s, Inches(0.6), Inches(1.8), Inches(12), Inches(0.7), report["enquiry_sentence"], size=22, bold=True)
    genuine = report["genuine_this_week"]
    end = 2.6
    notes = []
    if genuine:
        shown = genuine[:MAX_ENQUIRY_ROWS]
        rows = [[e["date"].isoformat(), shorten(e["name"], 26), shorten(e["company"], 33), shorten(e["designation"], 36), shorten(source_name(e["source"], d), 21)] for e in shown]
        size, row_height = (13, 0.4) if len(rows) <= 5 else (12, 0.36)
        end = _table(s, 2.7, ["Date", "Name", "Company", "Designation", "Source"], rows, col_widths=[1.4, 2.4, 3.0, 3.2, 2.0], size=size, row_height_in=row_height)
        if len(genuine) > len(shown):
            notes.append(f"{len(genuine) - len(shown)} more genuine enquiries are listed in report.md.")
    if report["not_genuine_note"]:
        notes.append(report["not_genuine_note"])
    if notes:
        top = end + 0.2
        size, shown_notes = fit_lines(notes, SLIDE_H_IN - BOTTOM_MARGIN_IN - top, sizes=(16, 14, 12) if not genuine else (14, 12))
        box = s.shapes.add_textbox(Inches(0.6), Inches(top), Inches(TEXT_WIDTH_IN), Inches(SLIDE_H_IN - BOTTOM_MARGIN_IN - top))
        box.text_frame.word_wrap = True
        for index, line in enumerate(shown_notes):
            para = box.text_frame.paragraphs[0] if index == 0 else box.text_frame.add_paragraph()
            para.text = line
            para.font.size = Pt(size)
            para.font.color.rgb = MUTED
            para.space_after = Pt(10)

    # 4 Campaign table
    s = _slide(prs)
    _title(s, "Campaigns", "Spend, clicks and cost per click this week, with the spend change against last week")
    rows, size, row_height = campaign_rows_for_slide(report)
    if rows:
        _table(s, CAMPAIGN_TABLE_TOP_IN, ["Campaign", "Platform", "Spend", "Clicks", "CPC", "Spend change"], rows, col_widths=[5.4, 1.5, 1.4, 1.1, 1.2, 1.4], size=size, row_height_in=row_height)
    else:
        _text(s, Inches(0.6), Inches(1.8), Inches(12), Inches(0.6), "No campaign in scope had spend this week or last week.", size=16)

    # 5 What changed
    s = _slide(prs)
    _title(s, "What changed", report.get("what_changed_source", ""))
    _bullets(s, 1.8, report["what_changed"])

    # 6 Next week
    s = _slide(prs)
    _title(s, "Next week")
    _bullets(s, 1.6, report["next_week"])
    return prs


def build_deck(report: dict, path: str | Path) -> Path:
    """Write the deck to path and return the path."""
    prs = build_presentation(report)
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(path))
    except OSError as error:
        raise InputError(f"Could not write {path.as_posix()}: {error.strerror or error}. If the deck is open in PowerPoint, close it and run again.") from None
    return path
