"""Reading a requirement list in any supported format, and working out its columns."""

from dataclasses import dataclass
from pathlib import PurePosixPath

from django.core.files.base import ContentFile

from apps.core.text import normalise
from apps.requirements.models import RequirementImport
from services import spreadsheets, text_tables
from services.spreadsheets import SpreadsheetError

Format = RequirementImport.Format
MAX_ROWS = 2_000
MAX_FILE_BYTES = spreadsheets.MAX_FILE_BYTES
HEADING_SEARCH = 20  # a list may start with a title and some notes


@dataclass(frozen=True)
class Field:
    name: str
    heading: str  # used in templates and exports
    help: str
    example: str
    also_accept: tuple[str, ...] = ()

    @property
    def required(self):
        return self.name == "name"


FIELDS = (
    Field(
        "identifier",
        "Requirement ID",
        "Identifies the requirement when the list is uploaded again.",
        "REQ-003",
        ("ID", "Req ID", "Req", "Req no", "Requirement number", "Requirement no", "Number", "No")
        + ("Ref", "Reference"),
    ),
    Field(
        "name",
        "Required icon",
        "What the icon has to show.",
        "ABS warning",
        ("Icon", "Icon name", "Icon required", "Name", "Requirement", "Requirement name")
        + ("Symbol", "Indicator", "Telltale", "Tell-tale", "Title"),
    ),
    Field(
        "category",
        "Category",
        "A category's name or one of its other names.",
        "Brakes",
        ("Group", "System", "Subsystem"),
    ),
    Field(
        "vehicle_type",
        "Vehicle type",
        "Leave empty to use the project's.",
        "Motorcycle",
        ("Vehicle", "Vehicles"),
    ),
    Field(
        "description",
        "Description",
        "What it tells the driver or rider.",
        "Anti-lock braking has a fault",
        ("Details", "Function", "Purpose", "Meaning"),
    ),
    Field("notes", "Notes", "Anything else.", "", ("Note", "Comment", "Comments", "Remarks")),
)
_FIELD_FOR = {
    normalise(heading): field.name
    for field in FIELDS
    for heading in (field.heading, *field.also_accept)
}
_NAME_HEADING = FIELDS[1].heading


def read_file(file_name, data):
    """Return (format, table). Raises SpreadsheetError with a message for the uploader."""
    suffix = PurePosixPath(file_name).suffix.lower().lstrip(".")
    if suffix == "xls":
        raise SpreadsheetError("This is the old Excel format. Save it as .xlsx and try again.")
    if suffix not in {"xlsx", "csv", "json", "txt"}:
        raise SpreadsheetError("Upload an Excel (.xlsx), CSV, JSON or text (.txt) file.")
    if len(data) > MAX_FILE_BYTES:
        raise SpreadsheetError(f"The file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB.")
    if suffix == "xlsx":
        table = [
            (number, [text_tables.clean(value) for value in values])
            for number, values in spreadsheets.read_table(ContentFile(data), MAX_ROWS)
        ]
    else:
        text = text_tables.decode(data)
        table = {"csv": text_tables.read_csv, "json": _read_json, "txt": _read_text}[suffix](text)
    return Format(suffix), _check(table)


def read_pasted(text):
    """Names one per line, or cells copied from a spreadsheet."""
    return Format.PASTED, _check(_read_text(text))


def _read_json(text):
    return text_tables.read_json(text, text_heading=_NAME_HEADING, key_heading=FIELDS[0].heading)


def _read_text(text):
    lines = [line for line in text.splitlines() if line.strip()]
    tabbed = sum("\t" in line.strip() for line in lines)
    # Excel saves and copies cells as text with tabs between them.
    return text_tables.read_csv(text) if tabbed * 2 > len(lines) else text_tables.read_lines(text)


def _check(table):
    if not table:
        raise SpreadsheetError("There is nothing to read in it.")
    if len(table) > MAX_ROWS + 1:
        raise SpreadsheetError(
            f"The list has more than {MAX_ROWS:,} rows. Split it into smaller files."
        )
    if max(len(values) for _, values in table) > spreadsheets.MAX_COLUMNS:
        raise SpreadsheetError(f"The list has more than {spreadsheets.MAX_COLUMNS} columns.")
    return table


def width(table):
    return max(len(values) for _, values in table)


def _known_fields(values):
    """{field: position} for the headings recognised in a row. The first of each kind wins."""
    found = {}
    for position, value in enumerate(values):
        if field := _FIELD_FOR.get(normalise(value)):
            found.setdefault(field, position)
    return found


def find_heading_row(table, file_format):
    """Position of the heading row, or None if the list seems to have none."""
    if file_format == Format.JSON:
        return 0
    scores = [len(_known_fields(values)) for _, values in table[:HEADING_SEARCH]]
    best = max(scores)
    if best >= 2 or scores[0]:
        return scores.index(best) if best >= 2 else 0
    first = table[0][1]
    # Unknown headings, perhaps in another language. Headings rarely contain numbers.
    if len(first) == width(table) > 1 and not any(map(str.isdigit, "".join(first))):
        return 0
    return None


def suggest_columns(table, heading_row):
    """{field: column position}, as far as it can be told."""
    columns = _known_fields(table[heading_row][1]) if heading_row is not None else {}
    if "name" not in columns and width(table) == 1:
        columns = {"name": 0}
    return columns
