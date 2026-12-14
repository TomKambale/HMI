"""The reference sources named in the project specification, as citations only."""

from django.db import migrations

REFERENCES = [
    ("ISO 2575", "standard", "ISO", "https://www.iso.org/standard/68409.html"),
    (
        "SAE J2402",
        "standard",
        "SAE International",
        "https://saemobilus.sae.org/standards/"
        "j2402_202311-road-vehicles-symbols-controls-indicators-tell-tales",
    ),
    ("BMW Motorrad", "website", "BMW", "https://www.bmw-motorrad.com/"),
    ("Yamaha Motor Europe", "website", "Yamaha", "https://www.yamaha-motor.eu/"),
    ("KTM", "website", "KTM", "https://www.ktm.com/"),
    ("Polaris", "website", "Polaris", "https://www.polaris.com/"),
    ("Can-Am", "website", "BRP", "https://can-am.brp.com/"),
    ("BRP operator guides", "guide", "BRP", "https://operatorsguides.brp.com/"),
]


def load(apps, schema_editor):
    OEMReference = apps.get_model("references", "OEMReference")
    for title, kind, publisher, url in REFERENCES:
        OEMReference.objects.create(title=title, kind=kind, publisher=publisher, url=url)


class Migration(migrations.Migration):
    dependencies = [("references", "0001_initial")]
    # Reversing leaves the rows alone: they may have been edited since.
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
