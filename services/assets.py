"""Describing, approving and removing library assets.

Approval says the drawing is right for its concept. It is separate from licensing: an approved
asset may still not be cleared for a use (see services.licensing).
"""

from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.assets.models import ApprovalRecord, Asset, AssetVariant, ConceptAlias, IconConcept
from apps.core.text import normalise
from apps.licensing.models import AssetLicence

from . import audit, licensing, records
from .asset_import.names import STANDARD, read_name

Status = Asset.Status
_ACTIONS = {
    Status.APPROVED: audit.Action.APPROVE,
    Status.REJECTED: audit.Action.REJECT,
    Status.PENDING: audit.Action.REOPEN,
}


def get_variant(concept, design):
    """The concept's variant with this design name, created if it's new."""
    design = design.strip() if normalise(design or "") else STANDARD
    variant, _ = AssetVariant.objects.get_or_create(
        concept=concept, normalised_name=normalise(design), defaults={"name": design}
    )
    return variant


@transaction.atomic
def save_asset(form, actor, note=None):
    """Save an AssetForm. Saying an approved asset shows something else reopens its review."""
    asset, data = form.instance, form.cleaned_data
    before = asset.variant_id
    asset.variant = get_variant(data["concept"], data["design"]) if data["concept"] else None
    reopened = asset.status == Status.APPROVED and asset.variant_id != before
    if reopened:
        asset.status = Status.PENDING
    records.save_form(form, actor, note=note)
    licensing.set_asset_licence(asset, data["licence"], data["evidence"])
    if reopened:
        _log_decisions([asset], Status.PENDING, actor, "The concept or design was changed.")
    return asset


@transaction.atomic
def set_status(assets, status, actor, comment=""):
    """Approve, reject or reopen. Returns (changed, skipped for having no concept)."""
    found = list(Asset.objects.select_for_update().filter(pk__in=assets).exclude(status=status))
    chosen = [a for a in found if a.variant_id or status != Status.APPROVED]
    Asset.objects.filter(pk__in=[asset.pk for asset in chosen]).update(
        status=status, updated_at=timezone.now()
    )
    _log_decisions(chosen, status, actor, comment)
    return len(chosen), len(found) - len(chosen)


def _log_decisions(assets, status, actor, comment):
    ApprovalRecord.objects.bulk_create(
        [
            ApprovalRecord(
                asset=asset,
                status=status,
                comment=comment,
                decided_by=actor,
                decided_by_name=actor.get_username(),
            )
            for asset in assets
        ],
        batch_size=1000,
    )
    changes = {"Comment": [None, comment]} if comment else {}
    audit.record_many(actor, _ACTIONS[status], assets, changes)


@transaction.atomic
def edit_many(assets, actor, *, concept, design, source, licence, vehicle_types, tags):
    """Apply the filled-in values to every asset. Empty values change nothing.

    Vehicle types and tags are added to what each asset already has.
    """
    found = list(Asset.objects.select_for_update().filter(pk__in=assets))
    ids = [asset.pk for asset in found]
    queryset = Asset.objects.filter(pk__in=ids)
    changes = {}
    if concept:
        variant = get_variant(concept, design)
        moved = [asset for asset in found if asset.variant_id != variant.pk]
        approved = [asset for asset in moved if asset.status == Status.APPROVED]
        queryset.filter(pk__in=[a.pk for a in approved]).update(status=Status.PENDING)
        queryset.filter(pk__in=[a.pk for a in moved]).update(variant=variant)
        _log_decisions(approved, Status.PENDING, actor, "The concept or design was changed.")
        changes["Concept"] = [None, str(variant)]
    if source:
        queryset.update(source=source)
        changes["Source"] = [None, str(source)]
    if licence:
        # Links already pointing at this licence keep their verification.
        AssetLicence.objects.filter(asset__in=ids).exclude(licence=licence).delete()
        AssetLicence.objects.bulk_create(
            [AssetLicence(asset_id=pk, licence=licence) for pk in ids],
            ignore_conflicts=True,
            batch_size=1000,
        )
        changes["Licence"] = [None, str(licence)]
    for field, label, items in (
        ("vehicle_types", "Vehicle types added", vehicle_types),
        ("tags", "Tags added", tags),
    ):
        if items:
            _add_to_many(field, ids, items)
            changes[label] = [None, "; ".join(str(item) for item in items)]
    if not changes:
        return 0
    queryset.update(updated_at=timezone.now())
    audit.record_many(actor, audit.Action.UPDATE, found, changes)
    return len(found)


def _add_to_many(field, asset_ids, items):
    through = getattr(Asset, field).through
    column = Asset._meta.get_field(field).m2m_reverse_field_name() + "_id"
    through.objects.bulk_create(
        [through(asset_id=pk, **{column: item.pk}) for pk in asset_ids for item in items],
        ignore_conflicts=True,
        batch_size=1000,
    )


@transaction.atomic
def name_concepts(assets, category, actor):
    """Give each unassigned asset a concept named after it.

    A concept or alias with exactly that name is used if there is one, otherwise the concept is
    created. The assets still wait for review. Returns (assets assigned, concepts created).
    """
    assigned = created = 0
    waiting = Asset.objects.select_for_update().filter(pk__in=assets, variant=None)
    for asset in waiting.order_by("pk"):
        key = normalise(asset.name)
        if not key:
            continue
        concept = IconConcept.objects.filter(normalised_name=key).first()
        if concept is None:
            alias = ConceptAlias.objects.filter(normalised_name=key).select_related("concept")
            concept = alias.first().concept if alias else None
        if concept is None:
            concept = IconConcept.objects.create(name=asset.name, category=category)
            audit.record(
                actor, audit.Action.CREATE, concept, {"Named after": [None, asset.original_name]}
            )
            created += 1
        asset.variant = get_variant(concept, read_name(asset.original_name).design)
        asset.save()
        audit.record(actor, audit.Action.UPDATE, asset, {"Concept": [None, str(asset.variant)]})
        assigned += 1
    return assigned, created


@transaction.atomic
def delete_assets(assets, actor):
    """Remove assets and, once that is certain, their files."""
    found = list(Asset.objects.filter(pk__in=assets))
    paths = [f.name for a in found for f in (a.original, a.cleaned, a.thumbnail) if f]
    audit.record_many(actor, audit.Action.DELETE, found)
    Asset.objects.filter(pk__in=[asset.pk for asset in found]).delete()
    transaction.on_commit(lambda: [default_storage.delete(path) for path in paths])
    return len(found)


def delete_asset(asset, actor):
    delete_assets([asset.pk], actor)
