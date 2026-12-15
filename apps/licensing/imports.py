"""Excel layouts for licences and sources.

Nothing here can verify a licence. That stays a separate decision by a person.
"""

from services import licensing
from services.bulk_import import Column, ImportSpec, choice

from .forms import AssetSourceForm, LicenceForm
from .models import AssetSource, Licence


def _permission(field, heading, *also_accept):
    return Column(
        field,
        heading,
        "Yes, No or Unknown. Left empty, it stays Unknown.",
        example="Yes",
        also_accept=also_accept,
        convert=choice(Licence.Permission.choices),
        export=lambda obj: getattr(obj, f"get_{field}_display")(),
    )


def _find_licence(cells):
    return Licence.objects.filter(
        name__iexact=cells.get("name", ""), version__iexact=cells.get("version", "")
    ).first()


def _find_source(cells):
    return AssetSource.objects.filter(name__iexact=cells.get("name", "")).first()


LICENCES = ImportSpec(
    form_class=LicenceForm,
    key_field="name",
    also_keyed_by=("version",),
    find=_find_licence,
    save=licensing.save_licence,
    columns=(
        Column(
            "name",
            "Name",
            "Without the version. The same name with another version is another licence.",
            example="CC BY",
            required=True,
            also_accept=("Licence", "License", "Licence name", "License name"),
        ),
        Column(
            "version",
            "Version",
            "Format the cell as text, or Excel shortens 4.0 to 4.",
            example="4.0",
        ),
        Column(
            "url",
            "Licence URL",
            "Where the full terms are.",
            also_accept=("URL", "Link", "License URL"),
        ),
        _permission("commercial_use", "Commercial use", "Commercial"),
        _permission("modification", "Modification", "Modifications"),
        _permission("redistribution", "Redistribution"),
        _permission("attribution_required", "Attribution required", "Attribution"),
        Column("attribution_text", "Attribution text", "The wording the licence asks for."),
        Column(
            "documentation",
            "Supporting documentation",
            "Where the evidence is, such as an order number or file location.",
            also_accept=("Documentation", "Evidence"),
        ),
        Column("notes", "Notes", "Anything worth remembering."),
    ),
)

SOURCES = ImportSpec(
    form_class=AssetSourceForm,
    key_field="name",
    find=_find_source,
    columns=(
        Column(
            "name",
            "Name",
            "The icon set, artist or supplier.",
            example="Tabler Icons",
            required=True,
            also_accept=("Source", "Source name"),
        ),
        Column(
            "source_type",
            "Type",
            "One of: " + ", ".join(AssetSource.Type.labels) + ".",
            example="Open source",
            also_accept=("Source type",),
            convert=choice(AssetSource.Type.choices),
            export=lambda obj: obj.get_source_type_display(),
        ),
        Column(
            "author",
            "Author or organisation",
            "Who made it.",
            also_accept=("Author", "Organisation", "Organization"),
        ),
        Column(
            "url", "Original URL", "Where it came from.", also_accept=("URL", "Link", "Website")
        ),
        Column("notes", "Notes", "Anything worth remembering."),
    ),
)
