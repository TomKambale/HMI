"""Details files: CSV, JSON or Excel files that describe the icons uploaded with them.

JSON may be a list of objects, an object holding such a list, or file names mapped to objects.
"""

from pathlib import PurePosixPath

from django.core.files.base import ContentFile

from services import bulk_import, text_tables
from services.spreadsheets import SpreadsheetError, pad, read_table

from .errors import FileRejected

EXTENSIONS = {".csv", ".json", ".xlsx"}
MAX_ROWS = 20_000


def is_candidate(path):
    return PurePosixPath(path).suffix.lower() in EXTENSIONS


def parse(path, data, spec):
    """Return rows for `spec`, or None if the file isn't about icons.

    Icon packs are full of unrelated JSON and CSV files, so a file without a recognisable
    file-name column is simply not a details file.
    """
    suffix = PurePosixPath(path).suffix.lower()
    try:
        if suffix == ".xlsx":
            table = read_table(ContentFile(data), MAX_ROWS)
        else:
            read = text_tables.read_csv if suffix == ".csv" else text_tables.read_json
            table = read(text_tables.decode(data))
    except SpreadsheetError as error:
        raise FileRejected(str(error)) from error
    if not table:
        return None
    headings = table[0][1]
    rows = [(number, pad(values, len(headings))) for number, values in table[1:]]
    if len(rows) > MAX_ROWS:
        raise FileRejected(f"The details file has more than {MAX_ROWS:,} rows.")
    try:
        matched, _ = bulk_import.match_columns(spec, headings, rows)
    except SpreadsheetError:
        return None
    return matched
