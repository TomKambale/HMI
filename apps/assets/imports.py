"""Spreadsheet layouts for concepts and for describing assets in bulk."""

from dataclasses import replace

from apps.core.text import normalise
from apps.licensing.models import AssetSource, Licence
from apps.taxonomy.imports import ACTIVE
from apps.taxonomy.models import Category, CategoryAlias, Tag, VehicleType
from services import assets
from services.bulk_import import (
    Column,
    ImportSpec,
    RowError,
    alias_names,
    related,
    related_list,
)

from .forms import AssetForm, ConceptForm
from .models import Asset, ConceptAlias, IconConcept


def _names(manager):
    return "; ".join(item.name for item in manager.all())


def _by_name_or_alias(model, alias_model, owner, what):
    by_name = related(model, what)

    def convert(text, instance=None):
        alias = alias_model.objects.filter(normalised_name=normalise(text)).first()
        return getattr(alias, f"{owner}_id") if alias else by_name(text)

    return convert


def _by_label(model, what):
    """Find a record by the text it is shown as, ignoring case and punctuation."""

    def convert(text, instance=None):
        matches = [
            item.pk for item in model.objects.all() if normalise(str(item)) == normalise(text)
        ]
        if len(matches) != 1:
            raise RowError(f"there is no {what} called “{text}”.")
        return matches[0]

    return convert


_VEHICLES = Column(
    "vehicle_types",
    "Vehicle types",
    "Separate with semicolons. Leave empty if it applies to any vehicle.",
    example="Motorcycle; ATV",
    also_accept=("Vehicle type", "Vehicles"),
    convert=related_list(VehicleType, "vehicle type"),
    export=lambda obj: _names(obj.vehicle_types),
)
_TAGS = Column(
    "tags",
    "Tags",
    "Separate with semicolons. Each must already exist.",
    also_accept=("Tag", "Keywords"),
    convert=related_list(Tag, "tag"),
    export=lambda obj: _names(obj.tags),
)

CONCEPTS = ImportSpec(
    form_class=ConceptForm,
    key_field="name",
    key_lookup="normalised_name",
    columns=(
        Column(
            "name",
            "Name",
            "What the symbol means, not what it looks like.",
            example="ABS warning",
            required=True,
            also_accept=("Concept", "Icon", "Icon name"),
        ),
        Column(
            "category",
            "Category",
            "A category's name or one of its other names.",
            example="Braking system",
            required=True,
            convert=_by_name_or_alias(Category, CategoryAlias, "category", "category"),
            export=lambda obj: obj.category.name,
        ),
        Column(
            "function",
            "Function",
            "What it tells the driver or rider.",
            example="Anti-lock braking has a fault",
        ),
        Column("description", "Description", "Anything else worth knowing."),
        Column(
            "aliases",
            "Other names",
            "Separate with semicolons. Only names that always mean exactly this.",
            example="ABS light; ABS fault",
            also_accept=("Aliases", "Alias", "Synonyms"),
            convert=alias_names,
            export=lambda obj: _names(obj.aliases),
        ),
        _VEHICLES,
        _TAGS,
        ACTIVE,
    ),
)


def _find_asset(cells):
    text = cells.get("id", "")
    is_number = text.isascii() and text.isdigit() and len(text) < 19
    return Asset.objects.filter(pk=int(text)).first() if is_number else None


_DETAILS = (
    Column("name", "Name", "How the icon is listed in the library.", also_accept=("Title",)),
    Column(
        "concept",
        "Concept",
        "The name, or another name, of an existing concept. The icon's other designs get it too, if"
        " they have none.",
        example="ABS warning",
        convert=_by_name_or_alias(IconConcept, ConceptAlias, "concept", "concept"),
        export=lambda obj: obj.concept.name if obj.concept else "",
    ),
    Column(
        "design",
        "Design",
        "Which drawing of the concept this is. Left empty, it is worked out from the file name.",
        example="Line",
        also_accept=("Variant", "Style"),
        export=lambda obj: obj.variant.name if obj.variant else "",
    ),
    Column("description", "Description", "What the drawing looks like."),
    _VEHICLES,
    _TAGS,
    Column(
        "source",
        "Source",
        "The name of an existing source.",
        convert=_by_label(AssetSource, "source"),
        export=lambda obj: str(obj.source or ""),
    ),
    Column(
        "licence",
        "Licence",
        "The name and version of an existing licence. It still has to be verified.",
        also_accept=("License",),
        convert=_by_label(Licence, "licence"),
        export=lambda obj: str(obj.licence_link.licence) if obj.licence_link else "",
    ),
    Column(
        "evidence",
        "Licence evidence",
        "How you know the licence covers this icon.",
        export=lambda obj: obj.licence_link.evidence if obj.licence_link else "",
    ),
    Column("notes", "Notes", "For your own use."),
)

# Exported from the asset list, filled in, and uploaded again.
ASSETS = ImportSpec(
    form_class=AssetForm,
    key_field="id",
    find=_find_asset,
    update_only=True,
    save=assets.save_asset,
    columns=(
        Column(
            "id",
            "Asset ID",
            "From an export. Don't change it.",
            example="42",
            required=True,
            also_accept=("ID",),
        ),
        *_DETAILS,
    ),
)

# A details file inside an upload, which knows icons by file name instead.
MANIFEST = replace(
    ASSETS,
    key_field="file",
    find=None,
    columns=(
        Column(
            "file",
            "File",
            "The icon's file name, with its folder if several share a name.",
            example="brakes/abs-outline.svg",
            required=True,
            also_accept=("File name", "Filename", "Path"),
        ),
        *_DETAILS,
    ),
)
