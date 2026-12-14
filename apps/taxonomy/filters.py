from django import forms

from apps.core.filters import ActiveFilter, choice_field

from .models import TermSynonym, VehicleType


class CategoryFilter(ActiveFilter):
    other_names = choice_field("Other names", [("yes", "Has some"), ("no", "Has none")])

    def apply_one(self, queryset, name, value):
        if name == "other_names":
            return queryset.filter(aliases__isnull=value == "no").distinct()
        return super().apply_one(queryset, name, value)


class VehicleTypeFilter(ActiveFilter):
    parent = forms.ModelChoiceField(
        VehicleType.objects.filter(children__isnull=False).distinct(),
        label="Part of",
        required=False,
        empty_label="All",
    )


class TagFilter(ActiveFilter):
    pass


class TermSynonymFilter(ActiveFilter):
    kind = choice_field("Kind", TermSynonym.Kind.choices)
    field_order = ["kind", "status"]
