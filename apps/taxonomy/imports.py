"""Excel layouts for bulk uploading each taxonomy."""

import re

from apps.core.text import normalise
from services.bulk_import import Column, ImportSpec, RowError, choice, yes_no

from . import forms
from .models import TermSynonym, VehicleType

ACTIVE = Column(
    "is_active",
    "Active",
    "Yes or No. Left empty, new records are active.",
    example="Yes",
    also_accept=("Status", "Enabled"),
    convert=yes_no,
    export=lambda obj: "Yes" if obj.is_active else "No",
)


def _name(example, *also_accept):
    return Column(
        "name",
        "Name",
        "Capital letters, spaces and punctuation are ignored when checking for duplicates.",
        example=example,
        required=True,
        also_accept=also_accept,
    )


def _aliases(text, category):
    names = [name.strip() for name in re.split(r"[;,\n]", text) if name.strip()]
    current = [alias.name for alias in category.aliases.all()] if category else []
    # The same names in a different order aren't a change.
    return "\n".join(current if set(names) == set(current) else names)


def _parent(text, vehicle_type):
    parent = VehicleType.objects.filter(normalised_name=normalise(text)).first()
    if parent is None:
        raise RowError(f"there is no vehicle type called “{text}”, here or in the file.")
    return parent.pk


def _parents_first(rows):
    """Let a file list ATV before the Powersports row it belongs to."""
    by_name = {normalise(row["cells"].get("name", "")): row for row in reversed(rows)}
    ordered, visited = [], set()
    for row in rows:
        chain = []
        while row is not None and row["number"] not in visited:
            visited.add(row["number"])
            chain.append(row)
            row = by_name.get(normalise(row["cells"].get("parent", "")))
        ordered += reversed(chain)
    return ordered


CATEGORIES = ImportSpec(
    form_class=forms.CategoryForm,
    key_field="name",
    key_lookup="normalised_name",
    columns=(
        _name("Braking system", "Category", "Category name"),
        Column("description", "Description", "What belongs in this category."),
        Column(
            "aliases",
            "Other names",
            "Separate with semicolons or commas. Replaces the current list when updating.",
            example="Brakes; Braking",
            also_accept=("Aliases", "Alias", "Also known as"),
            convert=_aliases,
            export=lambda obj: "; ".join(alias.name for alias in obj.aliases.all()),
        ),
        Column(
            "sort_order",
            "Sort order",
            "A whole number. Lower numbers go first.",
            example="40",
            also_accept=("Order",),
        ),
        ACTIVE,
    ),
)

VEHICLE_TYPES = ImportSpec(
    form_class=forms.VehicleTypeForm,
    key_field="name",
    key_lookup="normalised_name",
    order=_parents_first,
    columns=(
        _name("ATV", "Vehicle type", "Type"),
        Column(
            "parent",
            "Part of",
            "The broader type it belongs to. It can be another row in the same file.",
            example="Powersports",
            also_accept=("Parent", "Parent type"),
            convert=_parent,
            export=lambda obj: obj.parent.name if obj.parent else "",
        ),
        ACTIVE,
    ),
)

TAGS = ImportSpec(
    form_class=forms.TagForm,
    key_field="name",
    key_lookup="normalised_name",
    columns=(_name("Outline", "Tag"), ACTIVE),
)

SYNONYMS = ImportSpec(
    form_class=forms.TermSynonymForm,
    key_field="term",
    key_lookup="normalised_term",
    columns=(
        Column(
            "term",
            "Term",
            "What people write.",
            example="temp",
            required=True,
            also_accept=("Synonym", "Abbreviation"),
        ),
        Column(
            "canonical",
            "Standard term",
            "What it means.",
            example="temperature",
            required=True,
            also_accept=("Canonical", "Meaning"),
        ),
        Column(
            "kind",
            "Kind",
            "One of: " + ", ".join(TermSynonym.Kind.labels) + ". Left empty, Alternative term.",
            example="Abbreviation",
            also_accept=("Type",),
            convert=choice(TermSynonym.Kind.choices),
            export=lambda obj: obj.get_kind_display(),
        ),
        Column("notes", "Notes", "Anything worth remembering."),
        ACTIVE,
    ),
)
