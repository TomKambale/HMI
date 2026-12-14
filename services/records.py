"""Saving and deleting ordinary records, always with an audit entry."""

from django.db import transaction

from . import audit


@transaction.atomic
def save_form(form, actor, note=None):
    """Save a valid form. `note` adds context to the audit entry, such as a file name."""
    creating = form.instance._state.adding
    changes = audit.form_changes(form)  # read before save() overwrites the old values
    obj = form.save()
    if creating or changes:
        action = audit.Action.CREATE if creating else audit.Action.UPDATE
        audit.record(actor, action, obj, {**changes, **(note or {})})
    return obj


@transaction.atomic
def delete_record(obj, actor):
    audit.record(actor, audit.Action.DELETE, obj)
    obj.delete()
