"""Fill a table from an Excel file.

Each record type describes its columns in an ImportSpec. Every row then goes through that type's
normal form, so an import can't create anything the edit page would refuse.

The preview runs the real import inside a transaction and rolls it back. What it shows is
therefore what confirming will do, including rows that depend on each other.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from django.db import models, transaction

from apps.core.text import normalise

from . import audit, records, spreadsheets

# Each row runs the full form checks, about 20 ms, so this keeps a request near ten seconds.
MAX_ROWS = 500


class RowError(Exception):
    """One cell can't be understood. The message is shown next to its row."""


@dataclass(frozen=True)
class Column:
    field: str  # form field this fills
    heading: str
    help: str
    example: str = ""
    required: bool = False
    also_accept: tuple[str, ...] = ()  # other headings people are likely to use
    # Turns cell text into form data. Gets the existing record, or None for a new one.
    convert: Callable = lambda text, instance: text
    # Turns a record into cell content for exports.
    export: Callable | None = None

    def export_value(self, obj):
        value = self.export(obj) if self.export else getattr(obj, self.field)
        return "" if value is None else value


@dataclass(frozen=True)
class ImportSpec:
    form_class: type
    columns: tuple[Column, ...]
    key_field: str  # column that identifies a record
    also_keyed_by: tuple[str, ...] = ()  # more columns, if the first isn't enough
    key_lookup: str = ""  # model field holding its normalised form
    find: Callable | None = None  # or a function from a row's cells to a record or None
    update_only: bool = False  # the records come from elsewhere; a file can only change them
    save: Callable = records.save_form
    # Optionally reorders rows so each one comes after the rows it depends on.
    order: Callable = lambda rows: rows

    @property
    def model(self):
        return self.form_class._meta.model

    def row_name(self, cells):
        """What a row is called in messages."""
        names = (cells.get(field, "") for field in (self.key_field, *self.also_keyed_by))
        return " ".join(name for name in names if name)

    def row_key(self, cells):
        """Two rows with the same key describe the same record."""
        key = tuple(
            normalise(cells.get(field, "")) for field in (self.key_field, *self.also_keyed_by)
        )
        return key if key[0] else None

    def find_record(self, cells):
        if self.find:
            return self.find(cells)
        key = normalise(cells.get(self.key_field, ""))
        return self.model.objects.filter(**{self.key_lookup: key}).first() if key else None


class Outcome(models.TextChoices):
    CREATED = "created", "New"
    UPDATED = "updated", "Update"
    UNCHANGED = "unchanged", "No change"
    SKIPPED = "skipped", "Already exists"
    ERROR = "error", "Problem"


@dataclass
class RowResult:
    number: int
    name: str
    outcome: Outcome
    changes: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    rows: list[RowResult]

    def count(self, outcome):
        return sum(row.outcome == outcome for row in self.rows)

    @property
    def summary(self):
        return [(outcome, self.count(outcome)) for outcome in Outcome if self.count(outcome)]

    @property
    def to_save(self):
        return self.count(Outcome.CREATED) + self.count(Outcome.UPDATED)

    @property
    def problems(self):
        return [row for row in self.rows if row.outcome == Outcome.ERROR]


def read_file(spec, file):
    """Parse an upload into ([{"number": 2, "cells": {field: text}}], ignored headings)."""
    return match_columns(spec, *spreadsheets.read_rows(file, MAX_ROWS))


def match_columns(spec, headings, raw_rows):
    """Turn headings and raw rows from any source into the rows an import works on."""
    known = {
        normalise(name): column
        for column in spec.columns
        for name in (column.heading, *column.also_accept)
    }
    matched, ignored = {}, []
    for position, heading in enumerate(headings):
        column = known.get(normalise(heading))
        if column is None:
            if heading:
                ignored.append(heading)
        elif column.field in matched.values():
            raise spreadsheets.SpreadsheetError(f"“{column.heading}” appears in two columns.")
        else:
            matched[position] = column.field
    missing = [c.heading for c in spec.columns if c.required and c.field not in matched.values()]
    if missing:
        raise spreadsheets.SpreadsheetError(
            "Missing column: " + ", ".join(missing) + ". The first row must hold the headings."
        )
    if not raw_rows:
        raise spreadsheets.SpreadsheetError("There are no rows under the headings.")
    rows = [
        {"number": number, "cells": {name: values[pos] for pos, name in matched.items()}}
        for number, values in raw_rows
    ]
    return rows, ignored


def preview(spec, rows, actor, *, update_existing):
    with transaction.atomic():
        result = _run(spec, rows, actor, update_existing, source="preview")
        transaction.set_rollback(True)
    return result


@transaction.atomic
def run(spec, rows, actor, *, update_existing, source):
    """Save every valid row. Rows with problems are reported and left out."""
    return _run(spec, rows, actor, update_existing, source)


def _run(spec, rows, actor, update_existing, source):
    update_existing = update_existing or spec.update_only
    results, first_seen = [], {}
    for row in spec.order(rows):
        name, key = spec.row_name(row["cells"]), spec.row_key(row["cells"])
        if key and key in first_seen:
            error = f"Same as row {first_seen[key]}."
            results.append(RowResult(row["number"], name, Outcome.ERROR, errors=[error]))
            continue
        first_seen[key] = row["number"]
        instance = spec.find_record(row["cells"])
        if instance is None and spec.update_only:
            error = f"There is no {spec.model._meta.verbose_name} “{name}” to update."
            results.append(RowResult(row["number"], name, Outcome.ERROR, errors=[error]))
        elif instance and not update_existing:
            results.append(RowResult(row["number"], name, Outcome.SKIPPED))
        else:
            results.append(import_row(spec, row, instance, actor, source))
    return ImportResult(sorted(results, key=lambda result: result.number))


def import_row(spec, row, instance, actor, source):
    """Apply one row to a record, or to a new one if `instance` is None."""
    number = row["number"]
    name = str(instance) if spec.update_only else spec.row_name(row["cells"])
    data, errors = _current_values(spec, instance), []
    for column in spec.columns:
        text = row["cells"].get(column.field, "")
        if not text:
            continue  # an empty cell never erases anything
        try:
            data[column.field] = column.convert(text, instance)
        except RowError as error:
            errors.append(f"{column.heading}: {error}")

    form = spec.form_class(data, instance=instance)
    headings = {column.field: column.heading for column in spec.columns}
    already_reported = {error.split(":")[0] for error in errors}
    for field_name, messages in form.errors.items():
        heading = headings.get(field_name)
        if heading is None:  # a rule about the record as a whole
            errors += messages
        elif heading not in already_reported:
            errors += [f"{heading}: {message}" for message in messages]
    if errors:
        return RowResult(number, name, Outcome.ERROR, errors=errors)

    if instance and not form.has_changed():
        return RowResult(number, name, Outcome.UNCHANGED)
    changes = audit.form_changes(form)
    spec.save(form, actor, note={"Imported from": [None, source]})
    return RowResult(number, name, Outcome.UPDATED if instance else Outcome.CREATED, changes)


def _current_values(spec, instance):
    """Form data that would leave the record exactly as it is."""
    form = spec.form_class(instance=instance)
    values = {name: form.get_initial_for_field(f, name) for name, f in form.fields.items()}
    return {
        name: [getattr(item, "pk", item) for item in value] if isinstance(value, list) else value
        for name, value in values.items()
        if value is not None
    }


def template_workbook(spec):
    """An empty file with the right headings, plus a sheet explaining each column."""
    notes = [(column.heading, _help_text(column)) for column in spec.columns]
    return spreadsheets.build_template(
        _title(spec), [column.heading for column in spec.columns], notes
    )


def export_workbook(spec, queryset):
    """Current records in the same layout, so the file can be edited and uploaded again."""
    rows = [[column.export_value(obj) for column in spec.columns] for obj in queryset]
    return spreadsheets.build_workbook(
        _title(spec), [column.heading for column in spec.columns], rows
    )


def _title(spec):
    return str(spec.model._meta.verbose_name_plural).capitalize()


def _help_text(column):
    parts = ["Required." if column.required else "Optional.", column.help]
    if column.example:
        parts.append(f"Example: {column.example}")
    return " ".join(parts)


def yes_no(text, instance=None):
    """Convert function for tick-box columns."""
    answer = normalise(text)
    if answer in {"yes", "y", "true", "1", "active"}:
        return True
    if answer in {"no", "n", "false", "0", "inactive"}:
        return False
    raise RowError(f"“{text}” should be Yes or No.")


def alias_names(text, instance=None):
    """Convert function for an "Other names" column."""
    names = [name.strip() for name in re.split(r"[;,\n]", text) if name.strip()]
    current = [alias.name for alias in instance.aliases.all()] if instance else []
    # The same names in a different order aren't a change.
    return "\n".join(current if set(names) == set(current) else names)


def related(model, what):
    """Convert function that finds an active record by its name."""

    def convert(text, instance=None):
        found = model.objects.filter(normalised_name=normalise(text)).first()
        if found is None:
            raise RowError(f"there is no {what} called “{text}”.")
        return found.pk

    return convert


def related_list(model, what):
    """Convert function for several names separated by semicolons or commas."""
    find = related(model, what)

    def convert(text, instance=None):
        return [find(name.strip()) for name in re.split(r"[;,\n]", text) if name.strip()]

    return convert


def choice(choices):
    """Convert function accepting either the label or the stored value of a choice."""
    options = {normalise(str(text)): value for value, label in choices for text in (value, label)}

    def convert(text, instance=None):
        try:
            return options[normalise(text)]
        except KeyError:
            labels = ", ".join(str(label) for _, label in choices)
            raise RowError(f"“{text}” should be one of: {labels}.") from None

    return convert
