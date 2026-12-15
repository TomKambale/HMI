"""Reading CSV, JSON and plain text as tables.

Every reader returns [(row number, [text, ...]), ...] with any headings as an ordinary first row,
the same as spreadsheets.read_table.
"""

import codecs
import csv
import io
import json
import re

from .spreadsheets import SpreadsheetError

DELIMITERS = ",;\t"
# "- ABS", "* ABS", "1. ABS" and "1) ABS" are all just ABS.
_BULLET = re.compile(r"^\s*(?:[-*•–]\s+|\d{1,4}[.)]\s+)")


def decode(data):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace")  # Excel's "Unicode Text"
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")  # what Excel writes on Windows


def clean(text):
    """Drop what PostgreSQL can't store: null characters and broken Unicode."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode().strip()


def read_csv(text):
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    rows, line = [], 1
    try:
        for values in reader:
            cells = [clean(value) for value in values]
            if any(cells):
                rows.append((line, cells))
            line = reader.line_num + 1  # where the next row starts, as editors count it
    except csv.Error as error:
        raise SpreadsheetError("The CSV file is damaged and can't be read.") from error
    return rows


def _delimiter(text):
    """The one used on most of the first lines. Notes often contain the others."""
    lines = [line for line in text.splitlines()[:50] if line.strip()][:20]

    def score(delimiter):
        counts = [line.count(delimiter) for line in lines]
        return sum(count > 0 for count in counts), sum(counts)

    return max(DELIMITERS, key=score)  # a comma if none appear


def read_lines(text):
    """One entry per line, ignoring bullets and numbering."""
    names = ((number, clean(_BULLET.sub("", line))) for number, line in _numbered(text))
    return [(number, [name]) for number, name in names if name]


def _numbered(text):
    return enumerate(text.splitlines(), start=1)


def read_json(text, text_heading=None, key_heading="file"):
    """A list of objects, an object holding such a list, or keys mapped to objects.

    Those keys become the `key_heading` column. With `text_heading`, a list of plain strings also
    works and becomes one column.
    """
    try:
        content = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise SpreadsheetError("The JSON file is damaged and can't be read.") from error
    objects = _find_objects(content, text_heading, key_heading)
    headings = list(dict.fromkeys(key for item in objects for key in item))
    if not headings:
        return []
    rows = [
        (number, [_text(item.get(heading)) for heading in headings])
        for number, item in enumerate(objects, 1)
    ]
    return [(0, [clean(heading) for heading in headings]), *rows]


def _find_objects(content, text_heading, key_heading):
    if isinstance(content, dict):
        for value in content.values():
            if isinstance(value, list) and (found := _from_list(value, text_heading)):
                return found
        if content and all(isinstance(value, dict) for value in content.values()):
            return [{key_heading: key, **value} for key, value in content.items()]
        return []
    return _from_list(content, text_heading) if isinstance(content, list) else []


def _from_list(items, text_heading):
    if text_heading and any(isinstance(item, str) for item in items):
        items = [{text_heading: item} if isinstance(item, str) else item for item in items]
    return [item for item in items if isinstance(item, dict)]


def _text(value):
    if value is None or isinstance(value, dict):
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return "; ".join(_text(item) for item in value)
    return clean(str(value))
