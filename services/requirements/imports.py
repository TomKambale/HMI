"""Turning an uploaded list into requirements.

`plan` works out what every row would do without saving anything. The preview shows the plan, and
`save` makes a fresh one and stores it, so both always follow the same rules.
"""

from dataclasses import dataclass, field

from django.db import models, transaction
from django.utils import timezone
from django.utils.text import capfirst

from apps.core.text import normalise
from apps.projects.models import Project
from apps.requirements.models import ProjectRequirement, RequirementImport
from services import audit

from . import checks, tables
from .vocabulary import Vocabulary


class ImportChanged(Exception):
    """The upload was already saved, or its settings aren't the ones the person saw."""


class Outcome(models.TextChoices):
    CREATED = "created", "New"
    UPDATED = "updated", "Update"
    UNCHANGED = "unchanged", "No change"
    SKIPPED = "skipped", "Already in the project"
    ERROR = "error", "Problem"


@dataclass
class PlannedRow:
    number: int
    requirement: ProjectRequirement  # as it would be saved
    outcome: Outcome
    changes: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Plan:
    rows: list[PlannedRow]

    def having(self, *outcomes):
        return [row for row in self.rows if row.outcome in outcomes]

    @property
    def summary(self):
        return [(outcome, total) for outcome in Outcome if (total := len(self.having(outcome)))]

    @property
    def problems(self):
        return self.having(Outcome.ERROR)

    @property
    def to_save(self):
        return self.having(Outcome.CREATED, Outcome.UPDATED)


@transaction.atomic
def create_import(project, file_name, file_format, table, actor):
    """Keep an uploaded list, with a first guess at its columns."""
    heading_row = tables.find_heading_row(table, file_format)
    return RequirementImport.objects.create(
        project=project,
        file_name=file_name[-255:],
        file_format=file_format,
        table=table,
        heading_row=heading_row,
        columns=tables.suggest_columns(table, heading_row),
        created_by=actor,
    )


def change_settings(upload, *, heading_row, columns, update_existing):
    """Read the list differently. Choosing other headings starts the columns again."""
    if heading_row != upload.heading_row:
        columns = tables.suggest_columns(upload.table, heading_row)
    new = {"heading_row": heading_row, "columns": columns, "update_existing": update_existing}
    if any(getattr(upload, name) != value for name, value in new.items()):
        for name, value in new.items():
            setattr(upload, name, value)
        upload.revision += 1
        upload.save()


def plan(upload):
    return _Planner(upload).run()


@transaction.atomic
def save(upload_id, revision, actor):
    """Save every usable row of an open upload. Returns the finished upload."""
    upload = RequirementImport.objects.select_for_update().get(pk=upload_id)
    if upload.status != RequirementImport.Status.OPEN or upload.revision != revision:
        raise ImportChanged
    # Two lists saved at once for one project have to see each other's requirements.
    Project.objects.select_for_update().get(pk=upload.project_id)
    result = plan(upload)
    created, updated = result.having(Outcome.CREATED), result.having(Outcome.UPDATED)
    _store(upload.project, created, updated)
    source = {"Imported from": [None, upload.file_name]}
    for action, rows in ((audit.Action.CREATE, created), (audit.Action.UPDATE, updated)):
        audit.record_each(
            actor, action, [(row.requirement, {**row.changes, **source}) for row in rows]
        )
    upload.added, upload.updated = len(created), len(updated)
    upload.unchanged = len(result.having(Outcome.UNCHANGED, Outcome.SKIPPED))
    upload.rejected = len(result.problems)
    upload.problems = [[row.number, str(row.requirement), row.errors] for row in result.problems]
    upload.status = RequirementImport.Status.FINISHED
    upload.save()
    counts = f"{upload.added} added, {upload.updated} updated, {upload.rejected} left out"
    audit.record(actor, audit.Action.IMPORT, upload, {"Requirements": [None, counts]})
    return upload


_STORED = [
    "identifier",
    "name",
    "category",
    "vehicle_type",
    "category_as_written",
    "vehicle_type_as_written",
    "description",
    "notes",
    "issues",
    "is_checked",
    "normalised_identifier",
    "normalised_name",
    "updated_at",
]


def _store(project, created, updated):
    last = project.requirements.aggregate(last=models.Max("position"))["last"] or 0
    for position, row in enumerate(created, start=last + 1):
        row.requirement.position = position
    now = timezone.now()
    for row in updated:
        row.requirement.updated_at = now
    for row in created + updated:
        row.requirement.normalise()
    ProjectRequirement.objects.bulk_create([row.requirement for row in created], batch_size=500)
    ProjectRequirement.objects.bulk_update(
        [row.requirement for row in updated], _STORED, batch_size=500
    )


class _Planner:
    def __init__(self, upload):
        self.upload = upload
        self.vocabulary = Vocabulary()
        self.existing = list(upload.project.requirements.select_related("category", "vehicle_type"))
        self.by_identifier = {
            r.normalised_identifier: r for r in self.existing if r.normalised_identifier
        }
        self.by_name = {}
        for requirement in self.existing:
            self.by_name.setdefault(requirement.normalised_name, []).append(requirement)
        self.seen_identifiers, self.seen_names = {}, {}
        self.claimed = set()  # existing requirements an earlier row already refers to

    def run(self):
        upload = self.upload
        first = 0 if upload.heading_row is None else upload.heading_row + 1
        rows = [self._row(number, self._cells(values)) for number, values in upload.table[first:]]
        self._warn(rows)
        return Plan(rows)

    def _cells(self, values):
        cells = {
            name: values[position] if position < len(values) else ""
            for name, position in self.upload.columns.items()
        }
        # Only the longer texts may run over several lines.
        return {
            name: text if name in ("description", "notes") else " ".join(text.split())
            for name, text in cells.items()
        }

    def _row(self, number, cells):
        identifier, name = cells.get("identifier", ""), cells.get("name", "")
        errors = self._problems(number, identifier, name)
        existing = None
        if not errors:
            existing, error = self._find(identifier, name)
            errors = [error] if error else []
        if errors:
            shown = ProjectRequirement(
                identifier=identifier[:60],
                name=name[:200],
                category_as_written=cells.get("category", "")[:200],
                vehicle_type_as_written=cells.get("vehicle_type", "")[:200],
            )
            return PlannedRow(number, shown, Outcome.ERROR, errors=errors)
        if existing:
            self.claimed.add(existing.pk)
            if not self.upload.update_existing:
                return PlannedRow(number, existing, Outcome.SKIPPED)
        requirement = existing or ProjectRequirement(project=self.upload.project)
        changes, warnings = self._fill(requirement, cells)
        if existing and not changes:
            return PlannedRow(number, existing, Outcome.UNCHANGED, warnings=warnings)
        checks.recheck(requirement)
        outcome = Outcome.UPDATED if existing else Outcome.CREATED
        return PlannedRow(number, requirement, outcome, changes, warnings=warnings)

    def _problems(self, number, identifier, name):
        """Why a row can't be used, judging by the list alone."""
        key, name_key = normalise(identifier), normalise(name)
        if not name:
            return ["There is no icon name."]
        errors = []
        if not name_key:
            errors.append("The icon name has no letters or numbers.")
        if len(name) > 200:
            errors.append("The icon name is longer than 200 characters.")
        if identifier and not key:
            errors.append("The requirement ID has no letters or numbers.")
        if len(identifier) > 60:
            errors.append("The requirement ID is longer than 60 characters.")
        if errors:
            return errors
        if key and key in self.seen_identifiers:
            return [f"Row {self.seen_identifiers[key]} has the same requirement ID."]
        if not key and name_key in self.seen_names:
            return [
                f"Row {self.seen_names[name_key]} has the same name. If you need both, give them"
                " requirement IDs."
            ]
        if key:
            self.seen_identifiers[key] = number
        self.seen_names.setdefault(name_key, number)
        return []

    def _find(self, identifier, name):
        """The requirement a row refers to, as (requirement or None, problem or None)."""
        same_name = [r for r in self.by_name.get(normalise(name), []) if r.pk not in self.claimed]
        if key := normalise(identifier):
            if found := self.by_identifier.get(key):
                return found, None
            # It may have been listed before it was given an ID.
            unnumbered = [r for r in same_name if not r.normalised_identifier]
            return (unnumbered[0] if len(unnumbered) == 1 else None), None
        if len(same_name) > 1:
            return None, "Several requirements in the project have this name. Add the ID."
        return (same_name[0] if same_name else None), None

    def _fill(self, requirement, cells):
        """Copy a row's filled-in cells. Empty ones never erase anything."""
        changes, warnings = {}, []
        for name in ("identifier", "name", "description", "notes"):
            value, before = cells.get(name, ""), getattr(requirement, name)
            if value and value != before:
                setattr(requirement, name, value)
                label = ProjectRequirement._meta.get_field(name).verbose_name
                changes[capfirst(label)] = [before or None, value]
        for name, find in (
            ("category", self.vocabulary.category),
            ("vehicle_type", self.vocabulary.vehicle_type),
        ):
            if not (text := cells.get(name, "")[:200]):
                continue
            label = name.replace("_", " ").capitalize()
            before, found = getattr(requirement, name), find(text)
            if found == before and found is not None:
                continue
            if found is None and before is not None:
                warnings.append(f"“{text}” isn't a known {label.lower()}, so {before} was kept.")
                continue
            if found is None and getattr(requirement, f"{name}_as_written") == text:
                continue
            setattr(requirement, f"{name}_as_written", text)
            setattr(requirement, name, found)
            changes[label] = [str(before) if before else None, str(found) if found else text]
        return changes, warnings

    def _warn(self, rows):
        """Add what a person should look at, including names used twice."""
        usable = [row for row in rows if row.outcome != Outcome.ERROR]
        in_list = {row.requirement.pk for row in usable if row.requirement.pk}
        totals = {}
        for name in [row.requirement.name for row in usable] + [
            requirement.name for requirement in self.existing if requirement.pk not in in_list
        ]:
            totals[normalise(name)] = totals.get(normalise(name), 0) + 1
        for row in usable:
            if row.outcome == Outcome.SKIPPED or row.requirement.is_checked:
                continue
            row.requirement.shares_name = totals[normalise(row.requirement.name)] > 1
            row.warnings += row.requirement.issue_messages
