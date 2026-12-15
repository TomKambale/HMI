"""Which files are designs of one icon, such as its Line, Solid and Colour versions.

`Asset.family` holds the same text for all of them. It is worked out from the file's path on
upload (see asset_import.names.family_key), and people can correct it here.
"""

from collections import defaultdict

from django.db import transaction
from django.db.models import Exists, Min, OuterRef

from apps.assets.models import Asset

from . import audit
from .asset_import.names import read_name


def design_of(asset):
    """The design chosen for a file, or else the one its path suggests."""
    return asset.variant.name if asset.variant_id else read_name(asset.original_name).design


def concept_id(asset):
    return asset.variant.concept_id if asset.variant_id else None


def members(assets, *, lock=False):
    """{family: its files}, for every family these files belong to."""
    found = Asset.objects.filter(family__in={asset.family for asset in assets})
    if lock:
        found = found.select_for_update(of=("self",))
    grouped = defaultdict(list)
    for asset in found.select_related("variant__concept").order_by("pk"):
        grouped[asset.family].append(asset)
    return grouped


def others(asset):
    """The other designs of one icon."""
    return [member for member in members([asset])[asset.family] if member.pk != asset.pk]


def count_others(assets):
    """How many files share a family with these without being one of them."""
    families = assets.order_by().values("family")
    return Asset.objects.filter(family__in=families).exclude(pk__in=assets.order_by()).count()


def add_designs(assets):
    """Set `designs` on each file: the design names its family has."""
    grouped = members(assets)
    for asset in assets:
        asset.designs = sorted({design_of(member) for member in grouped[asset.family]})


def one_each(assets):
    """Only the first file of each family, out of these."""
    firsts = assets.order_by().values("family").annotate(first=Min("pk")).values("first")
    return assets.filter(pk__in=firsts)


# ---- the review queue ----


def waiting():
    """The first file of each icon that has a file awaiting review."""
    pending = Asset.objects.filter(status=Asset.Status.PENDING)
    earlier = pending.filter(family=OuterRef("family"), pk__lt=OuterRef("pk"))
    return pending.filter(~Exists(earlier)).order_by("pk")


def count_waiting():
    """(icons, files) awaiting review."""
    pending = Asset.objects.filter(status=Asset.Status.PENDING)
    return pending.order_by().values("family").distinct().count(), pending.count()


def next_waiting(after):
    """The icon to review after file number `after`, starting again after the last."""
    current = Asset.objects.filter(pk=after).first()
    if current is None:
        return waiting().filter(pk__gt=after).first() or waiting().first()
    position = Asset.objects.filter(family=current.family).aggregate(Min("pk"))["pk__min"]
    elsewhere = waiting().exclude(family=current.family)
    following = elsewhere.filter(pk__gt=position).first() or elsewhere.first()
    if following is None and current.status != Asset.Status.PENDING:
        # Nothing else is left but designs of this icon that were decided separately.
        following = waiting().first()
    return following


# ---- correcting the groups ----


@transaction.atomic
def group(assets, actor):
    """Make these files, and everything already grouped with them, designs of one icon."""
    chosen = list(Asset.objects.filter(pk__in=assets).order_by("pk"))
    if not chosen:
        return 0
    grouped = members(chosen, lock=True)
    files = [asset for family in grouped.values() for asset in family]
    _move(files, lambda asset: chosen[0].family, actor, f"Grouped with {chosen[0]}")
    return len(files)


@transaction.atomic
def separate(assets, actor):
    """Make each of these files an icon of its own."""
    files = list(Asset.objects.select_for_update().filter(pk__in=assets))
    return _move(files, lambda asset: asset.own_family, actor, "On its own")


def _move(files, family_for, actor, what):
    moved = [asset for asset in files if asset.family != family_for(asset)]
    for asset in moved:
        asset.family = family_for(asset)
    Asset.objects.bulk_update(moved, ["family"], batch_size=1000)
    audit.record_many(actor, audit.Action.UPDATE, moved, {"Designs of one icon": [None, what]})
    return len(moved)
