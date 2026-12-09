"""Edit Statistics in Excel, one financial year at a time: download the year's monthly adjustments as a sheet, and read a sheet
back for upload (D257).

The sheet has the same columns as the grid in Settings > Start Years & Statistics: Month, then the figures added to what the memos
give (Working days, Extra appearances, Extra conferences, Extra drafts, Add amount recovered), then the Replace figures. One row per month, April to
March. Reading a sheet only turns it into ``{month: {grid key: text}}``; the caller checks the figures and saves them the same
way as the grid's Save, so a blank count means 0 and a blank Replace means "use the worked-out figure".
"""
import datetime
import io
import re
from decimal import Decimal

from fees.errors import FeesError
from fees.exports.xlsx import Money, _Book
from fees.services.statistics import list_adjustments

#: Largest file accepted for an upload.
MAX_UPLOAD_BYTES = 2 * 1024 * 1024

#: Financial-year months, April to March, and their names.
FY_MONTHS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December")

#: ``(grid key, column heading)`` in the order of the on-screen grid.
COUNT_COLUMNS = (
    ("working_days", "Working days"),
    ("extra_appearances", "Extra appearances"),
    ("extra_conferences", "Extra conferences"),
    ("extra_drafts", "Extra drafts"),
    ("extra_recovered", "Add amount recovered"),
)
OVERRIDE_COLUMNS = (
    ("override_appearances", "Replace appearances"),
    ("override_conferences", "Replace conferences"),
    ("override_drafts", "Replace drafts"),
    ("override_billed", "Replace billed"),
    ("override_received", "Replace received"),
    ("override_received_plus_tds", "Replace received plus tds"),
)
COLUMNS = COUNT_COLUMNS + OVERRIDE_COLUMNS
_MONEY_KEYS = frozenset(("extra_recovered", "override_billed", "override_received", "override_received_plus_tds"))
_WHOLE_KEYS = frozenset(("override_appearances", "override_conferences", "override_drafts"))
_FY_TITLE = re.compile(r"^\d{4}-\d{2}$")


def _fail(message):
    return FeesError("INVALID_UPLOAD", message, status=422)


def _key(text):
    return " ".join(str(text).split()).lower()


_BY_HEADING = {_key(label): key for key, label in COLUMNS}
_BY_MONTH = {}
for _number, _name in enumerate(MONTH_NAMES, start=1):
    _BY_MONTH[_name.lower()] = _number
    _BY_MONTH[_name[:3].lower()] = _number


def file_name(financial_year):
    return f"Edit Statistics {financial_year}.xlsx"


def _shown(key, value):
    """A saved figure as the sheet shows it: whole-number Replace counts without decimals (3, not 3.00)."""
    if value is not None and key in _WHOLE_KEYS and value == value.to_integral_value():
        return int(value)
    return value


def saved_text(profile, financial_year):
    """The year's saved adjustments as ``{month: {grid key: text}}``, the way the grid shows them (blank Replace when none)."""
    out = {}
    for row in list_adjustments(profile, financial_year):
        out[row["month"]] = {key: "" if row.get(key) is None else str(_shown(key, row.get(key))) for key, _label in COLUMNS}
    return out


def export_year(profile, financial_year):
    """``(file name, rewound temporary file)``: one sheet named after the year, a heading row and the twelve months."""
    saved = {row["month"]: row for row in list_adjustments(profile, financial_year)}
    book = _Book()
    sheet = book.sheet(financial_year, [12] + [14] * len(COLUMNS))
    sheet.header(["Month"] + [label for _key_, label in COLUMNS])
    for month in FY_MONTHS:
        row = saved.get(month) or {}
        values = [MONTH_NAMES[month - 1]]
        for key, _label in COUNT_COLUMNS:
            value = row.get(key, 0)
            values.append(Money(value) if key in _MONEY_KEYS else value)
        for key, _label in OVERRIDE_COLUMNS:
            value = _shown(key, row.get(key))
            values.append(Money(value) if key in _MONEY_KEYS and value is not None else value)
        sheet.row(values)
    return file_name(financial_year), book.save()


def _cell_text(value, where):
    """A cell as the text a grid box would hold; a date or a true / false cell is refused."""
    if value is None:
        return ""
    if isinstance(value, bool) or isinstance(value, (datetime.date, datetime.time)):
        raise _fail(f"{where} must be a number.")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        number = Decimal(repr(value))
        return str(int(number)) if number == number.to_integral_value() else format(number, "f")
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value).strip()


def read_year(data, financial_year):
    """Read an uploaded ``.xlsx`` for ``financial_year``: ``{month: {grid key: text}}`` for each month row in the file.

    The sheet named after the year is used, else the first sheet; a first sheet named after ANOTHER year is refused, so a file
    for one year is not loaded into another by mistake. The heading row is the first row starting with "Month". Columns are
    matched by heading (any letter case); a column left out of the file leaves that figure as saved. Months are full or
    three-letter names; a month left out is not changed. Raises ``INVALID_UPLOAD`` (422) on anything it cannot read.
    """
    from openpyxl import load_workbook

    if not data:
        raise _fail("Choose an Excel file to upload.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise _fail("The file is larger than 2 MB.")
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise _fail("The file could not be read as an Excel .xlsx file.") from exc
    try:
        if financial_year in workbook.sheetnames:
            sheet = workbook[financial_year]
        elif workbook.worksheets:
            sheet = workbook.worksheets[0]
            if _FY_TITLE.match(sheet.title.strip()):
                raise _fail(f"This file is for {sheet.title.strip()}, not {financial_year}. Choose {sheet.title.strip()} "
                            "in the year box, or use the file for this year.")
        else:
            raise _fail("The workbook has no sheets.")
        if hasattr(sheet, "reset_dimensions"):
            sheet.reset_dimensions()
        rows = sheet.iter_rows(values_only=True, max_row=200, max_col=40)
        columns = None
        for row in rows:
            if row and row[0] is not None and _key(row[0]) == "month":
                columns = _columns(row)
                break
        if columns is None:
            raise _fail('No heading row was found: the first column of the heading row must say "Month".')
        found = {}
        for row in rows:
            cells = list(row or ())
            month_cell = cells[0] if cells else None
            if month_cell is None or str(month_cell).strip() == "":
                if any(c not in (None, "") for c in cells[1:]):
                    raise _fail("A row has figures but no month.")
                continue
            month = _BY_MONTH.get(_key(month_cell))
            if month is None:
                raise _fail(f'"{str(month_cell).strip()}" is not a month.')
            if month in found:
                raise _fail(f"{MONTH_NAMES[month - 1]} is in the file more than once.")
            name = MONTH_NAMES[month - 1]
            found[month] = {
                key: _cell_text(cells[index] if index < len(cells) else None, f"{name}, {label}")
                for index, (key, label) in columns.items()
            }
        if not found:
            raise _fail("The file has no month rows.")
        return found
    except FeesError:
        raise
    except Exception as exc:
        raise _fail("The file could not be read as an Excel .xlsx file.") from exc
    finally:
        workbook.close()


def _columns(heading_row):
    """``{column index: (grid key, heading)}`` from the heading row; an unknown or repeated heading is refused."""
    columns, seen = {}, set()
    for index, heading in enumerate(heading_row[1:], start=1):
        if heading is None or str(heading).strip() == "":
            continue
        key = _BY_HEADING.get(_key(heading))
        if key is None:
            raise _fail(f'"{str(heading).strip()}" is not a column of Edit Statistics.')
        if key in seen:
            raise _fail(f'"{str(heading).strip()}" is in the heading row more than once.')
        seen.add(key)
        columns[index] = (key, dict(COLUMNS)[key])
    if not columns:
        raise _fail("The heading row has no Edit Statistics columns.")
    return columns
