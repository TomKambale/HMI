"""Changes people make to requirements on screen."""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.projects.models import Project
from apps.requirements.models import ProjectRequirement
from services import audit, records

from . import checks


@transaction.atomic
def save_requirement(form, actor):
    requirement = form.instance
    if requirement._state.adding:
        # The lock stops two people adding at once from getting the same place in the list.
        Project.objects.select_for_update().get(pk=requirement.project_id)
        last = requirement.project.requirements.aggregate(last=Max("position"))["last"] or 0
        requirement.position = last + 1
    accepted = "is_checked" in form.changed_data and requirement.is_checked
    checks.recheck(requirement)
    if accepted:
        requirement.is_checked = True
    return records.save_form(form, actor)


@transaction.atomic
def edit_many(ids, actor, *, category, vehicle_type):
    """Set the filled-in values on every requirement. Returns how many there were."""
    changes = {
        label: [None, str(value)]
        for label, value in (("Category", category), ("Vehicle type", vehicle_type))
        if value
    }
    if not changes:
        return 0
    found = list(ProjectRequirement.objects.select_for_update().filter(pk__in=ids))
    for requirement in found:
        requirement.category = category or requirement.category
        requirement.vehicle_type = vehicle_type or requirement.vehicle_type
        requirement.updated_at = timezone.now()
        checks.recheck(requirement)
    ProjectRequirement.objects.bulk_update(
        found, ["category", "vehicle_type", "issues", "is_checked", "updated_at"], batch_size=500
    )
    audit.record_many(actor, audit.Action.UPDATE, found, changes)
    return len(found)


@transaction.atomic
def mark_checked(ids, actor):
    """Accept whatever was pointed out about these requirements."""
    found = list(
        ProjectRequirement.objects.select_for_update().filter(pk__in=ids, is_checked=False)
    )
    ProjectRequirement.objects.filter(pk__in=[r.pk for r in found]).update(
        is_checked=True, updated_at=timezone.now()
    )
    audit.record_many(actor, audit.Action.UPDATE, found, {"Checked": [False, True]})
    return len(found)


@transaction.atomic
def delete_many(ids, actor):
    found = list(ProjectRequirement.objects.filter(pk__in=ids))
    audit.record_many(actor, audit.Action.DELETE, found)
    ProjectRequirement.objects.filter(pk__in=[r.pk for r in found]).delete()
    return len(found)
