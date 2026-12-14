"""Starting taxonomy. Ordinary rows: administrators can rename, add or remove any of them."""

from django.db import migrations
from django.utils.text import slugify

from apps.core.text import normalise

# Name: other names commonly used for it in requirement lists.
CATEGORIES = {
    "Engine and powertrain": ["Engine", "Powertrain"],
    "Electrical system": ["Electrical", "Electrics"],
    "Battery and charging": ["Battery", "Charging"],
    "Braking system": ["Brakes", "Brake", "Braking"],
    "Safety and restraints": ["Safety", "Restraints"],
    "Lighting and visibility": ["Lighting", "Lights", "Visibility"],
    "Fuel system": ["Fuel"],
    "Body and doors": ["Body", "Doors"],
    "Wheels and tyres": ["Wheels", "Tyres", "Tires"],
    "Transmission and gears": ["Transmission", "Gears", "Gearbox"],
    "Motorcycle-specific indicators": ["Motorcycle"],
    "Chassis and suspension": ["Chassis", "Suspension"],
    "Powersports indicators": ["Powersports"],
    "EV and hybrid indicators": ["EV", "Hybrid"],
    "Driver and rider assistance": ["Driver assistance", "Rider assistance", "ADAS"],
    "Connectivity and communication": ["Connectivity", "Communication"],
    "Navigation and GPS": ["Navigation", "GPS"],
    "Vehicle information": [],
    "Maintenance and service": ["Maintenance", "Service"],
    "General warnings and status indicators": ["General", "Warnings", "Status"],
}

# Name: parent.
VEHICLE_TYPES = {
    "Automotive": None,
    "Motorcycle": None,
    "Electric vehicle": None,
    "Powersports": None,
    "ATV": "Powersports",
    "Side-by-side": "Powersports",
    "Snowmobile": "Powersports",
    "Personal watercraft": "Powersports",
}

# (term, standard term, kind). Only wording with one plain meaning on a dashboard.
SYNONYMS = [
    ("temp", "temperature", "abbreviation"),
    ("batt", "battery", "abbreviation"),
    ("TPMS", "tyre pressure monitoring system", "abbreviation"),
    ("tire", "tyre", "spelling"),
    ("sidestand", "side stand", "spelling"),
    ("kickstand", "side stand", "term"),
    ("hi beam", "high beam", "spelling"),
    ("main beam", "high beam", "term"),
    ("lo beam", "low beam", "spelling"),
    ("dipped beam", "low beam", "term"),
    ("turn indicator", "turn signal", "term"),
    ("seatbelt", "seat belt", "spelling"),
    ("motorbike", "motorcycle", "term"),
]


def load(apps, schema_editor):
    Category = apps.get_model("taxonomy", "Category")
    CategoryAlias = apps.get_model("taxonomy", "CategoryAlias")
    VehicleType = apps.get_model("taxonomy", "VehicleType")
    TermSynonym = apps.get_model("taxonomy", "TermSynonym")

    for position, (name, aliases) in enumerate(CATEGORIES.items(), start=1):
        category = Category.objects.create(
            name=name,
            normalised_name=normalise(name),
            slug=slugify(name),
            sort_order=position * 10,
        )
        for alias in aliases:
            CategoryAlias.objects.create(
                category=category, name=alias, normalised_name=normalise(alias)
            )

    created = {}
    for name, parent in VEHICLE_TYPES.items():
        created[name] = VehicleType.objects.create(
            name=name,
            normalised_name=normalise(name),
            slug=slugify(name),
            parent=created.get(parent),
        )

    for term, canonical, kind in SYNONYMS:
        TermSynonym.objects.create(
            term=term,
            canonical=canonical,
            kind=kind,
            normalised_term=normalise(term),
            normalised_canonical=normalise(canonical),
        )


class Migration(migrations.Migration):
    dependencies = [("taxonomy", "0001_initial")]
    # Reversing leaves the rows alone: they may have been edited since.
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
