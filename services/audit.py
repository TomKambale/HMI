"""The only place audit records are written."""

from django.contrib.contenttypes.models import ContentType
from django.db import models

from apps.core.models import AuditLog

Action = AuditLog.Action


def record(actor, action, obj, changes=None):
    return AuditLog.objects.create(
        actor=actor,
        actor_name=actor.get_username(),
        action=action,
        content_type=ContentType.objects.get_for_model(obj),
        object_id=obj.pk,
        object_repr=str(obj)[:200],
        changes=changes or {},
    )


def form_changes(form):
    """{field label: [before, after]} for the fields a bound form changed."""
    changes = {}
    for name in form.changed_data:
        field = form[name]
        before = None if form.instance._state.adding else _display(form, name, field.initial)
        changes[str(field.label)] = [before, _display(form, name, form.cleaned_data.get(name))]
    return changes


def _display(form, name, value):
    """Show related records and choices by label rather than by key."""
    field = form.fields[name]
    if value is None or value == "":
        return None
    if hasattr(field, "queryset") and not isinstance(value, models.Model):
        return str(field.queryset.filter(pk=value).first() or value)
    if hasattr(field, "choices") and not isinstance(value, models.Model):
        return str(dict(field.choices).get(value, value))
    return value if isinstance(value, bool | int) else str(value)
