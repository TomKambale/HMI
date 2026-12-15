"""Creating projects and summarising what they need."""

from django.db import transaction
from django.db.models import Count, Q

from . import records


@transaction.atomic
def save_project(form, actor, note=None):
    if form.instance._state.adding:
        form.instance.created_by = actor
    return records.save_form(form, actor, note=note)


def requirement_summary(project):
    """Totals for the project page: overall, needing attention, and per category."""
    requirements = project.requirements.with_attention()
    totals = requirements.aggregate(
        total=Count("pk"), attention=Count("pk", filter=Q(needs_attention=True))
    )
    by_category = (
        project.requirements.order_by("category__sort_order", "category__name")
        .values("category", "category__name")
        .annotate(total=Count("pk"))
    )
    return {**totals, "by_category": list(by_category)}
