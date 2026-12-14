"""Licence verification.

Verification is a statement by a person that the recorded terms match the licence.
It never happens automatically, and editing the terms always removes it.
"""

from django.db import transaction
from django.utils import timezone

from apps.licensing.models import Licence

from . import audit, records


class VerificationError(Exception):
    """The licence record isn't complete enough to verify."""


@transaction.atomic
def save_licence(form, actor):
    licence = form.instance
    was_verified = licence.is_verified
    terms_changed = bool(set(form.changed_data) & set(Licence.TERMS_FIELDS))
    licence = records.save_form(form, actor)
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
