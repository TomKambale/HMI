"""Licence verification, and what an asset may be used for.

Verification is a statement by a person that the recorded terms match the licence.
It never happens automatically, and editing the terms always removes it.
"""

from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from apps.licensing.models import AssetLicence, AssetSource, Licence

from . import audit, records


class VerificationError(Exception):
    """The licence record isn't complete enough to verify."""


@transaction.atomic
def save_licence(form, actor, note=None):
    licence = form.instance
    was_verified = licence.is_verified
    terms_changed = bool(set(form.changed_data) & set(Licence.TERMS_FIELDS))
    licence = records.save_form(form, actor, note=note)
    if was_verified and terms_changed:
        _clear_verification(licence)
        audit.record(actor, audit.Action.UNVERIFY, licence, {"Reason": [None, "Terms were edited"]})
    return licence


def missing_for_verification(licence):
    """Plain-language list of what still has to be filled in."""
    missing = [
        Licence._meta.get_field(name).verbose_name
        for name in Licence.PERMISSION_FIELDS
        if getattr(licence, name) == Licence.Permission.UNKNOWN
    ]
    if not (licence.url or licence.documentation):
        missing.append("a licence URL or supporting documentation")
    return missing


@transaction.atomic
def verify_licence(pk, actor):
    licence = Licence.objects.select_for_update().get(pk=pk)
    if missing := missing_for_verification(licence):
        raise VerificationError("Still needed: " + ", ".join(missing) + ".")
    if not licence.is_verified:
        licence.verification_status = Licence.Verification.VERIFIED
        licence.verified_at = timezone.now()
        licence.verified_by = actor
        licence.save()
        audit.record(actor, audit.Action.VERIFY, licence)
    return licence


@transaction.atomic
def unverify_licence(pk, actor):
    licence = Licence.objects.select_for_update().get(pk=pk)
    if licence.is_verified:
        _clear_verification(licence)
        audit.record(actor, audit.Action.UNVERIFY, licence)
    return licence


def _clear_verification(licence):
    licence.verification_status = Licence.Verification.UNVERIFIED
    licence.verified_at = None
    licence.verified_by = None
    licence.save()


class Use(models.TextChoices):
    INTERNAL = "internal", "Internal use"
    PRODUCTION = "production", "Production dashboards"
    REDISTRIBUTION = "redistribution", "Redistribution"


# The licence permission each use depends on. Unknown never counts as yes.
_PERMISSION_FOR = {Use.PRODUCTION: "commercial_use", Use.REDISTRIBUTION: "redistribution"}


def blocked_because(asset, use):
    """Why an asset can't be put to this use, or "" if its recorded licence allows it."""
    link = asset.licence_link
    if link is None:
        return "No licence is recorded."
    if not link.licence.is_verified:
        return "The licence terms aren't verified."
    if link.verification_status != AssetLicence.Verification.VERIFIED:
        return "Nobody has verified that the licence covers this icon."
    if use == Use.INTERNAL:
        return ""
    if asset.source and asset.source.source_type == AssetSource.Type.OEM_REFERENCE:
        return "The source is an OEM reference, which is for internal use only."
    permission = _PERMISSION_FOR[use]
    if getattr(link.licence, permission) != Licence.Permission.YES:
        return f"The licence doesn't allow {Licence._meta.get_field(permission).verbose_name}."
    return ""


def cleared_for(use):
    """The same rules as `blocked_because`, as a filter on assets. A test keeps them in step."""
    condition = Q(
        assetlicence__verification_status=AssetLicence.Verification.VERIFIED,
        assetlicence__licence__verification_status=Licence.Verification.VERIFIED,
    )
    if use != Use.INTERNAL:
        permission = _PERMISSION_FOR[use]
        condition &= Q(**{f"assetlicence__licence__{permission}": Licence.Permission.YES})
        condition &= ~Q(source__source_type=AssetSource.Type.OEM_REFERENCE)
    return condition


def set_asset_licence(asset, licence, evidence):
    """Record or remove an asset's licence. Any change has to be verified again."""
    link = AssetLicence.objects.filter(asset=asset).first()
    if licence is None:
        if link:
            link.delete()
    elif link is None:
        AssetLicence.objects.create(asset=asset, licence=licence, evidence=evidence)
    elif (link.licence_id, link.evidence) != (licence.pk, evidence):
        link.licence, link.evidence = licence, evidence
        link.verification_status = AssetLicence.Verification.UNVERIFIED
        link.verified_at = link.verified_by = None
        link.save()
    asset._state.fields_cache.pop("assetlicence", None)


@transaction.atomic
def verify_assets(assets, actor):
    """Confirm the recorded licence really covers these assets. Returns how many changed.

    Assets without a licence, or whose licence terms aren't verified, are left alone.
    """
    links = list(
        AssetLicence.objects.select_for_update(of=("self",))
        .filter(
            asset__in=assets,
            verification_status=AssetLicence.Verification.UNVERIFIED,
            licence__verification_status=Licence.Verification.VERIFIED,
        )
        .select_related("asset")
    )
    AssetLicence.objects.filter(pk__in=[link.pk for link in links]).update(
        verification_status=AssetLicence.Verification.VERIFIED,
        verified_at=timezone.now(),
        verified_by=actor,
        updated_at=timezone.now(),
    )
    audit.record_many(
        actor, audit.Action.VERIFY, [link.asset for link in links], {"Licence": [None, "Verified"]}
    )
    return len(links)
