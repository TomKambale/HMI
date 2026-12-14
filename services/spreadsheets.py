"""Reading and writing Excel workbooks safely."""

import io
import zipfile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_COLUMNS = 50


class SpreadsheetError(Exception):
    """The file can't be used. The message is written for the person uploading it."""


def read_rows(file, max_rows):
    """Return (headings, [(row number, [text, ...]), ...]) from the first sheet.

    The first row with any content is the heading row. Empty rows are skipped.
    """
    _check_container(file)
    try:
        workbook = load_workbook(file, read_only=True, data_only=True)
    except Exception as error:  # openpyxl raises many unrelated types for damaged files
        raise SpreadsheetError("This Excel file is damaged and can't be read.") from error
    try:
        return _read_sheet(workbook, max_rows)
    except SpreadsheetError:
        raise
    except Exception as error:
        raise SpreadsheetError("This Excel file is damaged and can't be read.") from error
    finally:
        workbook.close()


def _check_container(file):
    if file.size > MAX_FILE_BYTES:
        raise SpreadsheetError(f"The file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB.")
    try:
        with zipfile.ZipFile(file) as archive:
            names = {entry.filename for entry in archive.infolist()}
            unpacked = sum(entry.file_size for entry in archive.infolist())
    except zipfile.BadZipFile as error:
        raise SpreadsheetError(
            "This isn't an Excel .xlsx file. In Excel, use Save As and choose Excel Workbook."
        ) from error
    if "xl/workbook.xml" not in names:
        raise SpreadsheetError("This isn't an Excel .xlsx file.")
    if unpacked > MAX_UNPACKED_BYTES:
        raise SpreadsheetError("The file is too large once unpacked.")
    file.seek(0)


def _read_sheet(workbook, max_rows):
    if not workbook.worksheets:
        raise SpreadsheetError("The workbook has no sheets.")
    headings, rows = None, []
    sheet = workbook.worksheets[0]
    sheet.reset_dimensions()  # the size recorded in the file can be wrong
    for number, cells in enumerate(sheet.iter_rows(), start=1):
        values = [_text(cell, number) for cell in cells]
        while values and not values[-1]:
            values.pop()
        if not values:
            continue
        if len(values) > MAX_COLUMNS:
            raise SpreadsheetError(f"Row {number} has more than {MAX_COLUMNS} columns.")
        if headings is None:
            headings = values
            continue
        if len(rows) == max_rows:
            raise SpreadsheetError(
                f"The sheet has more than {max_rows:,} rows. Split it into smaller files."
            )
        rows.append((number, values + [""] * (len(headings) - len(values))))
    if headings is None:
        raise SpreadsheetError("The first sheet is empty.")
    return headings, rows


def _text(cell, number):
    value = cell.value
    if value is None:
        return ""
    if cell.data_type == "e":
        raise SpreadsheetError(f"Row {number} contains the Excel error {value}. Fix it first.")
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def build_workbook(title, headings, rows, notes=()):
    """Return .xlsx bytes: the data on the first sheet, optional notes on a second."""
    workbook = Workbook()
    _fill(workbook.active, title, headings, rows)
    if notes:
        _fill(workbook.create_sheet(), "How to fill this in", ["Column", "What to enter"], notes)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _fill(sheet, title, headings, rows):
    sheet.title = title[:31]
    widths = [len(heading) for heading in headings]
    for row_number, row in enumerate([headings, *rows], start=1):
        for column, value in enumerate(row, start=1):
            cell = sheet.cell(row_number, column)
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"  # so text starting with "=" never becomes a formula
                widths[column - 1] = max(widths[column - 1], len(value))
    for column, width in enumerate(widths, start=1):
        heading = sheet.cell(1, column)
        heading.font = Font(bold=True)
        heading.fill = PatternFill("solid", start_color="E9EEF5")
        sheet.column_dimensions[get_column_letter(column)].width = min(width + 3, 70)
    sheet.freeze_panes = "A2"
