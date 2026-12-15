"""Group the files that are designs of one icon, and tell their designs apart.

The app used not to recognise "line" and "color" folders. Both ended up under the design
"Standard", and "grid-2x2" was read as "Grid" at a size of 2x2. This puts right only what the
file's own path says. Concepts and approvals stay as they are.

The naming rules are copied here so that later changes to them can't change this migration.
"""

import re
from collections import defaultdict
from pathlib import PurePosixPath

from django.db import migrations, models

DESIGNS = {
    "outline": "Outline",
    "outlined": "Outline",
    "filled": "Filled",
    "fill": "Filled",
    "solid": "Solid",
}
FOLDER_DESIGNS = DESIGNS | {
    "line": "Line",
    "color": "Colour",
    "colour": "Colour",
    "colored": "Colour",
    "coloured": "Colour",
    "duotone": "Duotone",
}
NEW_DESIGNS = {"Line", "Colour", "Duotone"}
SIZE = re.compile(r"^(\d+(px|dp|pt)|\d{2,}x\d{2,}(px)?|\d+x)$", re.I)
NOISE = {"icon", "icons", "ic", "ico"}
PACK_NOISE = NOISE | {"all", "svg", "svgs", "png", "pngs", "jpg", "jpeg", "webp", "gif"}


def words_of(text):
    return [word for word in re.split(r"[\W_]+", text) if word]


def read_folder(folder):
    words = [w for w in words_of(folder.lower()) if w not in PACK_NOISE and not SIZE.match(w)]
    design = FOLDER_DESIGNS.get(words[-1]) if words else None
    return (words[:-1] if design else words), design


def read(path):
    """(words naming the icon, its design or None, words naming each folder's pack)"""
    path = PurePosixPath(path)
    folders = list(path.parts[:-1])
    stem = re.sub(r"@\d+x$", "", path.stem)
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])", " ", stem)
    words = words_of(stem)
    words = [w for w in words if not SIZE.match(w) and w.lower() not in NOISE] or words
    exact = [FOLDER_DESIGNS[f.lower()] for f in folders if f.lower() in FOLDER_DESIGNS]
    ending = [design for _, design in map(read_folder, folders) if design]
    design = (exact or ending or [None])[-1]
    last = DESIGNS.get(words[-1].lower()) if len(words) > 1 else None
    if last and design in (None, last):
        words, design = words[:-1], last
    return words, design, [pack for pack, _ in map(read_folder, folders) if pack]


def family_of(asset, job_id):
    words, _, packs = read(asset.original_name)
    if packs:
        parts = [" ".join(pack) for pack in packs]
    elif job_id:
        parts = [f"upload {job_id}"]
    else:
        return f"file:{asset.sha256}"  # the record of its upload was deleted
    return "/".join([*parts, " ".join(words)]).lower()[-500:]


def group_files(apps, schema_editor):
    Asset = apps.get_model("assets", "Asset")
    Variant = apps.get_model("assets", "AssetVariant")
    ImportItem = apps.get_model("assets", "ImportItem")
    jobs = dict(
        ImportItem.objects.filter(outcome="added", asset__isnull=False).values_list(
            "asset_id", "job_id"
        )
    )
    entries, mixed = [], defaultdict(list)
    assets = list(Asset.objects.select_related("variant").order_by("pk"))
    for asset in assets:
        asset.family = family_of(asset, jobs.get(asset.pk))
        words, design, _ = read(asset.original_name)
        name = " ".join(words)[:120]
        without_grid = re.sub(r"\s\b\dx\d\b", "", name, flags=re.I)
        if name != without_grid and asset.name.lower() == without_grid.lower():
            new = name[0].upper() + name[1:]
            entries.append((asset, {"Name": [asset.name, new]}))
            asset.name = new
        if asset.variant_id and asset.variant.normalised_name == "standard":
            mixed[asset.variant].append((asset, design if design in NEW_DESIGNS else None))
    for variant, files in mixed.items():
        designs = {design for _, design in files}
        for design in sorted(designs - {None}):
            target = Variant.objects.filter(
                concept=variant.concept_id, normalised_name=design.lower()
            ).first()
            if target is None and None not in designs and variant.normalised_name == "standard":
                # Every file in it has a better name, so it becomes the first of them.
                variant.name, variant.normalised_name = design, design.lower()
                variant.save()
                target = variant
            elif target is None:
                target = Variant.objects.create(
                    concept_id=variant.concept_id, name=design, normalised_name=design.lower()
                )
            for asset, its_design in files:
                if its_design == design:
                    asset.variant = target
                    entries.append((asset, {"Design": ["Standard", design]}))
    Asset.objects.bulk_update(assets, ["family", "name", "variant"], batch_size=500)
    if entries:
        content_type, _ = apps.get_model("contenttypes", "ContentType").objects.get_or_create(
            app_label="assets", model="asset"
        )
        AuditLog = apps.get_model("core", "AuditLog")
        AuditLog.objects.bulk_create(
            [
                AuditLog(
                    actor_name="system",
                    action="update",
                    content_type=content_type,
                    object_id=asset.pk,
                    object_repr=asset.name[:200],
                    changes=changes,
                )
                for asset, changes in entries
            ],
            batch_size=1000,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("assets", "0001_initial"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("core", "0003_auditlog_project_id_alter_auditlog_action_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="assetvariant",
            name="name",
            field=models.CharField(
                help_text="Such as Line, Solid or Colour.", max_length=120, verbose_name="design"
            ),
        ),
        migrations.AddField(
            model_name="asset",
            name="family",
            field=models.CharField(default="", editable=False, max_length=500),
            preserve_default=False,
        ),
        migrations.AddIndex(
            model_name="asset",
            index=models.Index(fields=["family", "id"], name="assets_asse_family_99c9dd_idx"),
        ),
        # After the index, which Postgres won't build while rows have unchecked changes.
        migrations.RunPython(group_files, migrations.RunPython.noop, elidable=True),
    ]
