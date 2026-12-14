from django.db.models import Q

from apps.core.filters import ActiveFilter, choice_field
from services.roles import ADMIN, ROLE_PERMISSIONS


class UserFilter(ActiveFilter):
    role = choice_field(
        "Role", [*((role, role.capitalize()) for role in ROLE_PERMISSIONS), ("none", "None")]
    )
    field_order = ["role", "status"]

    def apply_one(self, queryset, name, value):
        if name != "role":
            return super().apply_one(queryset, name, value)
        if value == "none":
            return queryset.filter(is_superuser=False).exclude(groups__name__in=ROLE_PERMISSIONS)
        matches = Q(groups__name=value, is_superuser=False)
        if value == ADMIN:  # superusers always count as admins
            matches |= Q(is_superuser=True)
        return queryset.filter(matches).distinct()
