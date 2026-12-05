"""Read Google Ads and LinkedIn Campaign Manager CSV exports into one shape.

Every row becomes {platform, campaign, date, impressions, clicks, cost, conversions}.
The raw export works without renaming or re-saving anything:

- any encoding the platforms use: UTF-8, UTF-8 with a mark, UTF-16 (LinkedIn,
  and the Google Ads "Excel .csv" download) or the Windows code page
- commas, semicolons or tabs between columns
- title lines above the header and total rows below the data
- money written as 1,234.50 or 1.234,50, with or without a currency sign
- dates as 2026-10-18, 18/10/2026, 10/18/2026, 18 Oct 2026 or with a time

Anything the reader cannot use is reported in a note. Nothing is dropped silently.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

from .errors import InputError

ALIASES = {
    "campaign": ["campaign", "campaign name", "campaign_name"],
    "date": ["date", "day", "start date (in utc)", "start date", "report date"],
    "impressions": ["impressions", "impr.", "impr", "searches"],
    "clicks": ["clicks", "link clicks"],
    "cost": ["cost", "spend", "total spent", "amount spent", "cost (usd)", "cost (inr)", "spend (usd)"],
    "conversions": ["conversions", "conv.", "leads", "results", "all conv."],
}
# "Cost (EUR)", "Total Spent (GBP)" and the like, whatever the currency.
COST_WITH_CURRENCY = re.compile(r"^(cost|spend|total spent|amount spent)\s*\(.+\)$")

ENQUIRY_COLUMNS = ("date", "name", "company", "designation", "message", "source")
ENQUIRY_ALIASES = {
    "date": ["date", "submitted", "submitted at", "date submitted", "timestamp", "created", "created at"],
    "name": ["name", "full name", "contact", "contact name"],
    "company": ["company", "company name", "organisation", "organization"],
    "designation": ["designation", "job title", "title", "role", "position"],
    "message": ["message", "comments", "comment", "enquiry", "inquiry", "notes"],
    "source": ["source", "lead source", "utm_source", "channel"],
}

PLATFORM_LABELS = {"google": "Google Ads", "linkedin": "LinkedIn"}

# Kept for callers that used the old name. The reader itself uses date_order().
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%b %d, %Y", "%d %b %Y", "%Y/%m/%d")
TEXT_DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%b %d %Y", "%B %d %Y", "%Y%m%d")
NUMERIC_DATE = re.compile(r"^(\d{1,4})([/.\-])(\d{1,2})\2(\d{1,4})$")
TIME_AT_THE_END = re.compile(r"[T ,]+\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\s*([AaPp]\.?[Mm]\.?)?\s*(Z|UTC|GMT|[+-]\d{2}:?\d{2})?$")
BLANK_CELLS = ("", "-", "--", chr(0x2013), chr(0x2014))  # what the platforms write for "nothing"


# ---- reading the file ------------------------------------------------------------


def read_text(path: str | Path, label: str) -> str:
    """Return the text of a CSV, whatever encoding it was saved in."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise InputError(f"{label} file not found: {path.as_posix()}") from None
    except OSError as error:
        raise InputError(f"Could not read the {label} file {path.as_posix()}: {error.strerror or error}. Give the path to a CSV file.") from None
    if raw[:4] == b"PK\x03\x04":
        raise InputError(f"{path.name} is an Excel workbook, not a CSV. Open it in Excel and use Save As, CSV.")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", errors="replace")
    if raw and raw.count(b"\x00") > len(raw) // 4:  # UTF-16 saved without a mark
        return raw.decode("utf-16-le", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _delimiter(header_line: str) -> str:
    bare = re.sub(r'"[^"]*"', "", header_line)
    counts = {mark: bare.count(mark) for mark in ("\t", ";", ",")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def _clean_header(text: str) -> str:
    return " ".join((text or "").replace(chr(0xFEFF), "").split())


def _first_line_with_text(lines: list[str]) -> int:
    return next((index for index, line in enumerate(lines) if line.strip()), 0)


def _find_header(lines: list[str]) -> int:
    """Exports put a title, a date range and sometimes blank lines above the header. Find the real header row."""
    for index, line in enumerate(lines[:40]):
        lowered = line.lower()
        has_columns = len(re.findall(r"[\t;,]", line)) >= 2  # a title such as "Campaign cost report" has none
        if has_columns and "campaign" in lowered and any(word in lowered for word in ("click", "impr", "cost", "spent", "spend")):
            return index
    return _first_line_with_text(lines)


def _read_table(text: str, find_header, name: str) -> tuple[list[str], list[dict]]:
    """Return (header names, rows as dicts). Blank lines are skipped."""
    lines = re.split(r"\r\n|\n|\r", text)  # not splitlines(): that also breaks on rare marks inside a cell
    if not any(line.strip() for line in lines):
        raise InputError(f"{name} is empty.")
    start = find_header(lines)
    try:
        body = io.StringIO(chr(10).join(lines[start:]), newline="")  # a quoted cell may run over several lines
        table = list(csv.reader(body, delimiter=_delimiter(lines[start])))
    except csv.Error as error:
        raise InputError(f"{name} could not be read as a CSV: {error}") from None
    header = [_clean_header(cell) for cell in table[0]]
    rows = [dict(zip(header, cells)) for cells in table[1:] if any(cell.strip() for cell in cells)]
    return header, rows


def _match_columns(header: list[str], aliases: dict[str, list[str]]) -> dict[str, str]:
    """Map our field names to the column names in the file. Case and extra spaces do not matter."""
    lowered: dict[str, str] = {}
    for column in header:
        lowered.setdefault(column.lower(), column)
    mapping = {}
    for field, names in aliases.items():
        for name in names:
            if name in lowered:
                mapping[field] = lowered[name]
                break
    return mapping


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


# ---- dates -------------------------------------------------------------------------


def _without_time(text) -> str:
    """'2026-10-13 14:22', '2026-10-13T14:22:10Z' and '10/13/2026 2:22 PM' all keep only the date."""
    text = str(text or "").strip().strip('"').strip()
    return TIME_AT_THE_END.sub("", text).strip().rstrip(",")


def parse_date(text, day_first: bool = True) -> date | None:
    """Read one date. day_first decides how 05/10/2026 is read; it does not matter for 2026-10-05."""
    token = _without_time(text)
    if not token:
        return None
    match = NUMERIC_DATE.match(token)
    if match:
        first, _, second, third = match.groups()
        try:
            if len(first) == 4:
                return date(int(first), int(second), int(third))
            if len(first) > 2 or len(third) not in (2, 4):
                return None
            year = int(third) + (2000 if len(third) == 2 else 0)
            day, month = (int(first), int(second)) if day_first else (int(second), int(first))
        except ValueError:
            return None
        for d, m in ((day, month), (month, day)):  # 13/10 in a month first file can only be 13 Oct
            try:
                return date(year, m, d)
            except ValueError:
                continue
        return None
    for fmt in TEXT_DATE_FORMATS:
        try:
            return datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    return None


def detect_date_format(values: list[str]) -> str | None:
    """Work out whether slash dates in a file are day first or month first.

    Looks at every value: if any first part is over 12 the file is day first,
    if any second part is over 12 it is month first. Returns None when the
    file has no slash dates or they are all ambiguous.
    """
    day_first = month_first = False
    for value in values:
        parts = (value or "").strip().split("/")
        if len(parts) != 3:
            continue
        try:
            first, second = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if first > 12:
            day_first = True
        if second > 12:
            month_first = True
    if month_first and not day_first:
        return "%m/%d/%Y"
    if day_first:
        return "%d/%m/%Y"
    return None


def date_order(values: list[str], near: date | None = None, daily: bool = False) -> tuple[bool, str]:
    """Decide whether dates like 05/10/2026 in one file are day first. Returns (day_first, how we know).

    how is one of:
      "none"         no such dates in the file
      "proved"       a value such as 18/10 or 10/18 can only be read one way
      "mixed"        the file proves both, so it is not consistent
      "consecutive"  daily export: one reading gives days in a row, the other is months apart
      "nearest"      one reading is much closer to the report week
      "default"      nothing to go on, so day first
    """
    pairs = []
    for value in values:
        match = NUMERIC_DATE.match(_without_time(value))
        if match and len(match.group(1)) <= 2:
            pairs.append((int(match.group(1)), int(match.group(3))))
    if not pairs:
        return True, "none"
    day_proved = any(first > 12 for first, _ in pairs)
    month_proved = any(second > 12 for _, second in pairs)
    if day_proved and month_proved:
        return True, "mixed"
    if day_proved or month_proved:
        return day_proved, "proved"
    if all(first == second for first, second in pairs):
        return True, "none"  # 05/05 reads the same both ways
    as_day_first = sorted({d for d in (parse_date(v, True) for v in values) if d})
    as_month_first = sorted({d for d in (parse_date(v, False) for v in values) if d})
    if daily and len(as_day_first) > 1 and len(as_month_first) > 1:
        day_span = (as_day_first[-1] - as_day_first[0]).days
        month_span = (as_month_first[-1] - as_month_first[0]).days
        if day_span * 2 <= month_span:
            return True, "consecutive"
        if month_span * 2 <= day_span:
            return False, "consecutive"
    if near is not None and as_day_first and as_month_first:
        day_gap = min(abs((d - near).days) for d in as_day_first)
        month_gap = min(abs((d - near).days) for d in as_month_first)
        if day_gap != month_gap:
            return day_gap < month_gap, "nearest"
    return True, "default"


def _short_date(when: date) -> str:
    return f"{when.day} {when.strftime('%b %Y')}"


def _date_order_note(name: str, values: list[str], day_first: bool, how: str) -> str | None:
    if how in ("none", "proved"):
        return None
    if how == "mixed":
        return f"{name}: some dates are written day first and some month first. Each was read the only way that makes a real date. Check the file, or write dates as YYYY-MM-DD."
    example = next((v for v in values if NUMERIC_DATE.match(_without_time(v)) and parse_date(v, True) != parse_date(v, False)), None)
    if example is None:
        return None
    read_as = _short_date(parse_date(example, day_first))
    why = {
        "consecutive": "because that gives days in a row",
        "nearest": "because that is closest to the report week",
        "default": "because nothing in the file says otherwise",
    }[how]
    order = "day first" if day_first else "month first"
    return f"{name}: dates such as {_without_time(example)} can be read two ways. Read {order} ({read_as}) {why}. If that is wrong, write the dates as YYYY-MM-DD."


# ---- numbers -----------------------------------------------------------------------


def _bare_number(text) -> tuple[str, bool] | None:
    """Strip currency signs, currency codes and spaces. Returns (digits with separators, is negative), or None."""
    cleaned = "".join(ch for ch in str(text) if unicodedata.category(ch) != "Sc" and not ch.isspace() and ch not in "'%" + chr(0x2019))
    cleaned = re.sub(r"^[A-Za-z]{1,3}\.?(?=[\d(.,-])", "", cleaned)  # Rs.1,234 INR1234 US$12 (the $ is already gone)
    cleaned = re.sub(r"(?<=[\d)])[A-Za-z]{2,3}\.?$", "", cleaned)  # 1,234.50EUR, but not 1.5K: that is left unreadable
    negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        negative, cleaned = True, cleaned[1:-1]
    if cleaned.startswith("-") or cleaned.endswith("-"):
        negative, cleaned = True, cleaned.strip("-")
    if not re.fullmatch(r"[\d.,]*\d[\d.,]*", cleaned):
        return None
    return cleaned, negative


def decimal_mark(values: list) -> str:
    """Work out whether the numbers in one file use a comma for decimals (1.234,50). Returns "," or "."."""
    comma = dot = 0
    for value in values:
        bare = _bare_number(value)
        if bare is None:
            continue
        digits = bare[0]
        last_comma, last_dot = digits.rfind(","), digits.rfind(".")
        if last_comma >= 0 and last_dot >= 0:
            if last_comma > last_dot:
                comma += 1
            else:
                dot += 1
        elif last_comma >= 0:
            if digits.count(",") == 1 and len(digits) - last_comma - 1 in (1, 2):
                comma += 1  # 12,5 or 1234,50
        elif last_dot >= 0:
            if digits.count(".") > 1:
                comma += 1  # 1.234.567: the dots are thousands
            elif len(digits) - last_dot - 1 != 3:
                dot += 1  # 12.5 or 1234.50
    return "," if comma and not dot else "."


def read_number(text, decimal: str = ".") -> float | None:
    """Read one number. Blank and "--" are 0. Returns None when the cell is not a number at all."""
    if text is None or str(text).strip() in BLANK_CELLS:
        return 0.0
    bare = _bare_number(text)
    if bare is None:
        return None
    digits, negative = bare
    if decimal == ",":
        digits = digits.replace(".", "")
        digits = digits.replace(",", ".") if digits.count(",") == 1 else digits.replace(",", "")
    else:
        digits = digits.replace(",", "")
        if digits.count(".") > 1:
            digits = digits.replace(".", "")
    try:
        value = float(digits)
    except ValueError:
        return None
    return -value if negative else value


def parse_number(text, decimal: str = ".") -> float:
    """Like read_number, but a cell that is not a number counts as 0."""
    value = read_number(text, decimal)
    return 0.0 if value is None else value


# ---- the two loaders ---------------------------------------------------------------


def _is_total_row(campaign: str, date_text: str) -> bool:
    """Google Ads ends the export with rows like "Total: Account". A real campaign called "Total Care" has a date."""
    lowered = campaign.lower()
    return lowered.startswith("total:") or (lowered.startswith("total") and date_text in BLANK_CELLS)


def _bad_dates_note(name: str, bad_dates: list[str]) -> str:
    one = len(bad_dates) == 1
    first = f"'{bad_dates[0]}'" if bad_dates[0] else "blank"
    return f"{name}: {len(bad_dates)} {'row has' if one else 'rows have'} a date that could not be read (first: {first}) and {'was' if one else 'were'} left out."


def load_platform_csv(path: str | Path, platform: str, near: date | None = None, notes: list[str] | None = None) -> list[dict]:
    """Read one export. Total rows are skipped. Rows without a usable date are left out and counted in a note.

    near is a date in or near the report week. It is only used to settle dates
    that can be read two ways. notes collects one line for everything the
    person running the tool should know about.
    """
    notes = notes if notes is not None else []
    name = Path(path).name
    label = PLATFORM_LABELS.get(platform, platform)
    header, raws = _read_table(read_text(path, label), _find_header, name)
    mapping = _match_columns(header, ALIASES)
    if "cost" not in mapping:
        with_currency = [column for column in header if COST_WITH_CURRENCY.match(column.lower())]
        if with_currency:
            mapping["cost"] = with_currency[0]
    words = {"campaign": "the campaign name", "date": "the day", "clicks": "clicks", "cost": "cost or spend"}
    missing = [words[field] for field in words if field not in mapping]
    if missing:
        message = f"{name}: could not find a column for {_and(missing)}. Columns found: {', '.join(c for c in header if c) or 'none'}."
        if "date" not in mapping:
            message += " The export needs one row per campaign per day: in Google Ads add the Day segment before you download, in LinkedIn choose the daily time breakdown."
        raise InputError(message)

    number_fields = [field for field in ("impressions", "clicks", "cost", "conversions") if field in mapping]
    mark = decimal_mark([raw.get(mapping[field], "") for raw in raws for field in number_fields])
    date_values = [raw.get(mapping["date"]) or "" for raw in raws]
    day_first, how = date_order(date_values, near, daily=True)
    note = _date_order_note(name, date_values, day_first, how)
    if note:
        notes.append(note)

    rows, bad_dates, bad_numbers = [], [], {}
    for raw in raws:
        campaign = (raw.get(mapping["campaign"]) or "").strip()
        date_text = (raw.get(mapping["date"]) or "").strip()
        if campaign in BLANK_CELLS or _is_total_row(campaign, date_text):
            continue
        when = parse_date(date_text, day_first)
        if when is None:
            bad_dates.append(date_text)
            continue
        row = {"platform": platform, "campaign": campaign, "date": when}
        for field in ("impressions", "clicks", "cost", "conversions"):
            cell = raw.get(mapping[field]) if field in mapping else None
            value = read_number(cell, mark)
            if value is None:
                bad_numbers.setdefault(mapping[field], []).append(str(cell).strip())
                value = 0.0
            row[field] = value
        rows.append(row)

    if bad_dates:
        notes.append(_bad_dates_note(name, bad_dates))
    for column, cells in bad_numbers.items():
        notes.append(f"{name}: {len(cells)} {'cell' if len(cells) == 1 else 'cells'} in the {column} column {'is' if len(cells) == 1 else 'are'} not a number (first: '{cells[0]}'). Counted as 0.")
    if not rows:
        notes.append(f"{name}: no rows with a campaign and a date were found.")
    return rows


def load_enquiries(path: str | Path, near: date | None = None, notes: list[str] | None = None) -> list[dict]:
    """Read the enquiries CSV the user maintains: date, name, company, designation, message, source."""
    notes = notes if notes is not None else []
    name = Path(path).name
    header, raws = _read_table(read_text(path, "Enquiries"), _first_line_with_text, name)
    mapping = _match_columns(header, ENQUIRY_ALIASES)
    missing = [column for column in ENQUIRY_COLUMNS if column not in mapping]
    if missing:
        raise InputError(
            f"{name} is missing {'the column' if len(missing) == 1 else 'the columns'} {_and(missing)}. "
            f"It needs date, name, company, designation, message and source. Columns found: {', '.join(c for c in header if c) or 'none'}."
        )
    date_values = [raw.get(mapping["date"]) or "" for raw in raws]
    day_first, how = date_order(date_values, near)
    note = _date_order_note(name, date_values, day_first, how)
    if note:
        notes.append(note)

    rows, bad_dates = [], []
    for raw in raws:
        row = {column: " ".join((raw.get(mapping[column]) or "").split()) for column in ENQUIRY_COLUMNS}
        when = parse_date(raw.get(mapping["date"]), day_first)
        if when is None:
            bad_dates.append(row["date"])
            continue
        row["date"] = when
        rows.append(row)
    if bad_dates:
        notes.append(_bad_dates_note(name, bad_dates))
    return rows
