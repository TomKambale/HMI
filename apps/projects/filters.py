from apps.assets.filters import record_field
from apps.core.filters import ActiveFilter, AuditFilter, choice_field
from apps.taxonomy.models import VehicleType

from .models import Project


class ProjectFilter(ActiveFilter):
    vehicle_type = record_field("Vehicle type", VehicleType.objects.all())
    target_platform = choice_field("Platform", Project.Platform.choices)
    listed = choice_field("Requirements", [("some", "Has some"), ("none", "None")])
    sorts = {
        "name": ("Name, A to Z", ["name", "version", "pk"]),
        "newest": ("Newest", ["-created_at", "-pk"]),
        "changed": ("Last changed", ["-updated_at", "-pk"]),
    }

    def apply_one(self, queryset, name, value):
        if name == "listed":
            used = Project.objects.filter(requirements__isnull=False)
            return (
                queryset.filter(pk__in=used) if value == "some" else queryset.exclude(pk__in=used)
            )
        return super().apply_one(queryset, name, value)


class HistoryFilter(AuditFilter):
    """The audit filters without "Who", which would list people from other projects."""

    actor_name = None
