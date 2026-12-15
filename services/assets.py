"""Describing, approving and removing library assets.

Approval says the drawing is right for its concept. It is separate from licensing: an approved
asset may still not be cleared for a use (see services.licensing).

The concept and the decision can carry over to the other designs of the same icon (see
services.families). Nothing else does: each file has its own licence, source and tags.
"""

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum

from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.assets.models import ApprovalRecord, Asset, AssetVariant, ConceptAlias, IconConcept
from apps.core.text import normalise
from apps.licensing.models import AssetLicence

from . import audit, families, licensing, records
from .asset_import.names import STANDARD

Status = Asset.Status
_ACTIONS = {
    Status.APPROVED: audit.Action.APPROVE,
    Status.REJECTED: audit.Action.REJECT,
    Status.PENDING: audit.Action.REOPEN,
}


AUTOMATIC = "Approved automatically"
CONCEPT_CHANGED = "The concept or design was changed."


class Others(Enum):
    """What choosing a concept does to the other designs of the icon."""

    LEAVE = "leave"
    FILL = "fill"  # give it to those without a concept
    FOLLOW = "follow"  # and change those that had the same concept as this one


@dataclass(frozen=True)
class Decision:
    changed: int = 0
    others: int = 0  # other designs that followed
    skipped: int = 0  # for having no concept


# ---- concepts ----


def get_variant(concept, design):
    """The concept's variant with this design name, created if it's new."""
    design = design.strip() if normalise(design or "") else STANDARD
    variant, _ = AssetVariant.objects.get_or_create(
        concept=concept, normalised_name=normalise(design), defaults={"name": design}
    )
    return variant


def _get_variants(pairs):
    """{(concept id, normalised design): variant} for many (concept, design) pairs at once."""
    concepts = {concept.pk: concept for concept, _ in pairs}
    wanted = {(concept.pk, normalise(design)): design for concept, design in pairs}

    def load():
        found = AssetVariant.objects.filter(concept__in=concepts)
        return {(variant.concept_id, variant.normalised_name): variant for variant in found}

    missing = wanted.keys() - load().keys()
    AssetVariant.objects.bulk_create(
        [
            AssetVariant(concept_id=concept, normalised_name=key, name=wanted[concept, key])
            for concept, key in sorted(missing)
        ],
        ignore_conflicts=True,  # someone else may have added it a moment ago
    )
    variants = load()
    for variant in variants.values():
        variant.concept = concepts[variant.concept_id]
    return variants


def _give_concepts(choices, actor):
    """Apply (asset, concept, design) choices. An approved asset that changes is reopened.

    Returns the assets that changed.
    """
    variants = _get_variants([(concept, design) for _, concept, design in choices])
    changed, reopened, entries = [], [], []
    for asset, concept, design in choices:
        variant = variants[concept.pk, normalise(design)]
        if asset.variant_id == variant.pk:
            continue
        entries.append((asset, {"Concept": [_text(asset.variant), str(variant)]}))
        asset.variant = variant
        asset.updated_at = timezone.now()
        if asset.status == Status.APPROVED:
            asset.status = Status.PENDING
            reopened.append(asset)
        changed.append(asset)
    Asset.objects.bulk_update(changed, ["variant", "status", "updated_at"], batch_size=1000)
    audit.record_each(actor, audit.Action.UPDATE, entries)
    _log_decisions(reopened, Status.PENDING, actor, CONCEPT_CHANGED)
    return changed


def _text(value):
    return str(value) if value else None


def _spread_concepts(assets, concepts_before, actor, others):
    """Give the other designs of these assets' icons the same concept.

    `concepts_before` is {asset id: the concept id it had}. Another design that was given a
    different concept on purpose is left alone, and so is a family whose files in `assets`
    disagree. Returns the assets that changed.
    """
    if others == Others.LEAVE:
        return []
    picked = defaultdict(list)
    for asset in assets:
        if asset.variant_id:
            picked[asset.family].append(asset)
    choices = []
    for family, files in families.members(sum(picked.values(), []), lock=True).items():
        chosen = {asset.pk for asset in picked[family]}
        concepts = {asset.variant.concept for asset in picked[family]}
        if len(concepts) != 1:
            continue
        follows = {None}
        if others == Others.FOLLOW:
            follows |= {concepts_before[pk] for pk in chosen}
        choices += [
            (asset, *concepts, families.design_of(asset))
            for asset in files
            if asset.pk not in chosen and families.concept_id(asset) in follows
        ]
    return _give_concepts(choices, actor)


@transaction.atomic
def save_asset(form, actor, note=None, others=Others.FILL):
    """Save an AssetForm. Saying an approved asset shows something else reopens its review."""
    asset, data = form.instance, form.cleaned_data
    before, concept_before = asset.variant_id, families.concept_id(asset)
    asset.variant = get_variant(data["concept"], data["design"]) if data["concept"] else None
    reopened = asset.status == Status.APPROVED and asset.variant_id != before
    if reopened:
        asset.status = Status.PENDING
    records.save_form(form, actor, note=note)
    licensing.set_asset_licence(asset, data["licence"], data["evidence"])
    if reopened:
        _log_decisions([asset], Status.PENDING, actor, CONCEPT_CHANGED)
    if asset.variant_id:
        _spread_concepts([asset], {asset.pk: concept_before}, actor, others)
    return asset


# ---- decisions ----


@transaction.atomic
def set_status(assets, status, actor, comment="", follow=False):
    """Approve, reject or reopen, and with `follow` do the same to the icons' other designs.

    Another design only follows if it has the same concept and was at the same stage, so
    approving one file never revives a rejected one. Rejecting an approved file is about that
    drawing alone.
    """
    selected = (
        Asset.objects.select_for_update(of=("self",))
        .filter(pk__in=assets)
        .exclude(status=status)
        .select_related("variant__concept")
        .order_by("pk")
    )
    found = list(selected)
    if follow and status == Status.APPROVED and _spread_concepts(found, {}, actor, Others.FILL):
        found = list(selected.all())
    chosen = [a for a in found if a.variant_id or status != Status.APPROVED]
    followers = _followers(chosen, status) if follow else []
    Asset.objects.filter(pk__in=[a.pk for a in [*chosen, *(a for a, _ in followers)]]).update(
        status=status, updated_at=timezone.now()
    )
    _log_decisions(chosen, status, actor, comment)
    done = "Returned to review" if status == Status.PENDING else Status(status).label
    by_comment = defaultdict(list)
    for asset, leader in followers:
        reason = f"{done} with its {families.design_of(leader)} design. {comment}".strip()
        by_comment[reason[:500]].append(asset)
    for reason, group in by_comment.items():
        _log_decisions(group, status, actor, reason)
    return Decision(len(chosen), len(followers), len(found) - len(chosen))


def _followers(chosen, status):
    """[(another design, the chosen asset it follows)]"""
    leaders = {}
    for asset in chosen:
        if not (status == Status.REJECTED and asset.status == Status.APPROVED):
            key = (asset.family, asset.status, families.concept_id(asset))
            leaders.setdefault(key, asset)
    picked = {asset.pk for asset in chosen}
    followers = []
    for family, files in families.members(chosen, lock=True).items():
        for asset in files:
            leader = leaders.get((family, asset.status, families.concept_id(asset)))
            if leader and asset.pk not in picked:
                followers.append((asset, leader))
    return followers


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
def edit_many(
    assets,
    actor,
    *,
    concept,
    design,
    source,
    licence,
    vehicle_types,
    tags,
    others=Others.LEAVE,
):
    """Apply the filled-in values to every asset. Empty values change nothing.

    Vehicle types and tags are added to what each asset already has. An empty design keeps
    each asset's own. Returns (assets changed, other designs given the concept).
    """
    found = list(
        Asset.objects.select_for_update(of=("self",))
        .filter(pk__in=assets)
        .select_related("variant__concept")
    )
    ids = [asset.pk for asset in found]
    queryset = Asset.objects.filter(pk__in=ids)
    changes = {}
    followed = []
    if concept:
        before = {asset.pk: families.concept_id(asset) for asset in found}
        design = design.strip() if normalise(design) else ""
        _give_concepts([(a, concept, design or families.design_of(a)) for a in found], actor)
        followed = _spread_concepts(found, before, actor, others)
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
    if changes:
        queryset.update(updated_at=timezone.now())
        audit.record_many(actor, audit.Action.UPDATE, found, changes)
    return (len(found) if changes or concept else 0), len(followed)


def _add_to_many(field, asset_ids, items):
    through = getattr(Asset, field).through
    column = Asset._meta.get_field(field).m2m_reverse_field_name() + "_id"
    through.objects.bulk_create(
        [through(asset_id=pk, **{column: item.pk}) for pk in asset_ids for item in items],
        ignore_conflicts=True,
        batch_size=1000,
    )


@transaction.atomic
def name_concepts(assets, category, actor, *, others=Others.LEAVE, approve=False):
    """Give each unassigned asset a concept named after it.

    A concept or alias with exactly that name is used if there is one, otherwise the concept is
    created. An icon whose other designs already have a concept gets that one. The assets wait
    for review unless `approve` is set. Returns (assets assigned, concepts created, Decision).
    """
    selected = Asset.objects.select_for_update(of=("self",)).filter(pk__in=assets)
    unassigned = list(selected.filter(variant=None).order_by("pk"))
    named = {}  # normalised name: concept, filled as we go
    if unassigned:
        concepts = {concept.pk: concept for concept in IconConcept.objects.all()}
        named = {
            alias.normalised_name: concepts[alias.concept_id]
            for alias in ConceptAlias.objects.all()
        } | {concept.normalised_name: concept for concept in concepts.values()}
    in_family = {}  # family: its one concept, if its files agree
    if others != Others.LEAVE:
        for family, files in families.members(unassigned).items():
            known = {asset.variant.concept for asset in files if asset.variant_id}
            if len(known) == 1:
                in_family[family] = known.pop()
    choices, created = [], []
    for asset in unassigned:
        key = normalise(asset.name)
        concept = in_family.get(asset.family) or named.get(key)
        if concept is None:
            if not key:
                continue
            concept = IconConcept.objects.create(name=asset.name, category=category)
            named[key] = concept
            created.append((concept, {"Named after": [None, asset.original_name]}))
        if others != Others.LEAVE:
            in_family.setdefault(asset.family, concept)
        choices.append((asset, concept, families.design_of(asset)))
    audit.record_each(actor, audit.Action.CREATE, created)
    assigned = _give_concepts(choices, actor)
    assigned += _spread_concepts(assigned, dict.fromkeys(a.pk for a in assigned), actor, others)
    decision = Decision()
    if approve:
        waiting = list(selected.filter(status=Status.PENDING).values_list("pk", flat=True))
        decision = set_status(waiting, Status.APPROVED, actor, follow=others != Others.LEAVE)
    return len(assigned), len(created), decision


def inherit(asset, actor):
    """Treat a newly uploaded asset like the other designs of its icon.

    It gets their concept if they agree on one, and their approval if nothing suggests that a
    person should look first. Returns what happened, for the upload's report.
    """
    others = families.others(asset)
    approved = [other for other in others if other.status == Status.APPROVED]
    models = approved or [other for other in others if other.variant_id]
    concepts = {other.variant.concept for other in models}
    if asset.variant_id or len(concepts) != 1:
        return ""
    concept = concepts.pop()
    design, like = families.design_of(asset), families.design_of(models[0])
    _give_concepts([(asset, concept, design)], actor)
    given = f"Given the concept “{concept}”, like its {like} design."
    if not approved:
        return given
    if asset.warnings:
        doubt = "the file has warnings"
    elif any(other.status == Status.REJECTED for other in others):
        doubt = "another design was rejected"
    elif any(_same_kind(asset, other, design) for other in others):
        doubt = f"there is already a {design} design in this format and size"
    elif not actor.has_perm("assets.review_asset"):
        doubt = "you can't approve icons"
    else:
        reason = f"{AUTOMATIC}, because its {like} design was already approved."
        set_status([asset.pk], Status.APPROVED, actor, reason)
        return f"{reason} Concept: “{concept}”."
    return f"{given} It waits for review because {doubt}."


def _same_kind(asset, other, design):
    return (
        normalise(families.design_of(other)) == normalise(design)
        and other.format == asset.format
        and (other.width, other.height) == (asset.width, asset.height)
    )


# ---- removing ----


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
