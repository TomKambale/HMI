"""Details files: CSV, JSON or Excel files that describe the icons uploaded with them.

JSON may be a list of objects, an object holding such a list, or file names mapped to objects.
"""

import csv
import io
import json
from pathlib import PurePosixPath

from django.core.files.base import ContentFile

from services import bulk_import
from services.spreadsheets import SpreadsheetError, read_rows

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
            headings, rows = read_rows(ContentFile(data), MAX_ROWS)
        else:
            text = _decode(data)
            headings, rows = _read_csv(text) if suffix == ".csv" else _read_json(text)
    except SpreadsheetError as error:
        raise FileRejected(str(error)) from error
    if len(rows) > MAX_ROWS:
        raise FileRejected(f"The details file has more than {MAX_ROWS:,} rows.")
    try:
        matched, _ = bulk_import.match_columns(spec, headings, rows)
    except SpreadsheetError:
        return None
    return matched


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")  # what Excel writes on Windows


def _read_csv(text):
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    try:
        lines = [row for row in csv.reader(io.StringIO(text), dialect) if any(row)]
    except csv.Error as error:
        raise FileRejected("The CSV file is damaged and can't be read.") from error
    if not lines:
        return [], []
    headings = lines[0]
    padded = [row + [""] * (len(headings) - len(row)) for row in lines[1:]]
    return headings, [(number, [v.strip() for v in row]) for number, row in enumerate(padded, 2)]


def _read_json(text):
    try:
        content = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise FileRejected("The JSON file is damaged and can't be read.") from error
    objects = _find_objects(content)
    headings = list(dict.fromkeys(key for item in objects for key in item))
    rows = [
        (number, [_text(item.get(heading)) for heading in headings])
        for number, item in enumerate(objects, 1)
    ]
    return headings, rows


def _find_objects(content):
    if isinstance(content, dict):
        for value in content.values():
            if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
                return value
        if content and all(isinstance(value, dict) for value in content.values()):
            return [{"file": key, **value} for key, value in content.items()]
        return []
    if isinstance(content, list):
        return [item for item in content if isinstance(item, dict)]
    return []


def _text(value):
    if value is None or isinstance(value, dict):
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return "; ".join(_text(item) for item in value)
    return str(value).strip()
