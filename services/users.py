"""Account management rules."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from . import audit, records, roles


def check_can_manage(actor, user):
    if user.is_superuser and not actor.is_superuser:
        raise PermissionDenied("Only a superuser can change a superuser's account.")


@transaction.atomic
def create_user(form, actor):
    changes = {"Username": [None, form.cleaned_data["username"]]}
    changes["Role"] = [None, form.cleaned_data["role"]]
    user = form.save()
    roles.set_role(user, form.cleaned_data["role"])
    audit.record(actor, audit.Action.CREATE, user, changes)
    return user


@transaction.atomic
def update_user(form, actor):
    user = form.instance
    check_can_manage(actor, user)
    if user.pk == actor.pk and {"role", "is_active"} & set(form.changed_data):
        # Guarantees at least one working admin account always remains.
        raise PermissionDenied("You can't change your own role or deactivate yourself.")
    changes = audit.form_changes(form)
    user = form.save()
    if "role" in form.changed_data:
        roles.set_role(user, form.cleaned_data["role"])
    if changes:
        audit.record(actor, audit.Action.UPDATE, user, changes)
    return user


@transaction.atomic
def set_password(form, actor):
    """Takes a bound SetPasswordForm. The password itself is never logged."""
    check_can_manage(actor, form.user)
    user = form.save()
    audit.record(actor, audit.Action.PASSWORD, user)
    return user


@transaction.atomic
def delete_user(user, actor):
    """Remove an account. History keeps the username, but no longer links to the account."""
    check_can_manage(actor, user)
    if user.pk == actor.pk:
        raise PermissionDenied("You can't delete your own account.")
    records.delete_record(user, actor)
