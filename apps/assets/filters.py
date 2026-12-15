from django import forms
from django.db.models import Q

from apps.core.filters import ActiveFilter, RecordFilter, choice_field
from apps.licensing.models import AssetSource, Licence
from apps.taxonomy.models import Category, Tag, VehicleType
from services import families, licensing

from .models import Asset, ImportItem, ImportJob


def record_field(label, queryset):
    return forms.ModelChoiceField(queryset, label=label, required=False, empty_label="All")


NAME_SORTS = {
    "name": ("Name, A to Z", ["name", "pk"]),
    "newest": ("Newest", ["-created_at", "-pk"]),
}


class ConceptFilter(ActiveFilter):
    category = record_field("Category", Category.objects.all())
    vehicle_type = record_field("Vehicle type", VehicleType.objects.all())
    tag = record_field("Tag", Tag.objects.all())
    icons = choice_field(
        "Icons", [("approved", "Has approved"), ("some", "Has some"), ("none", "None")]
    )
    lookups = {"vehicle_type": "vehicle_types", "tag": "tags"}
    sorts = NAME_SORTS

    def apply_one(self, queryset, name, value):
        if name != "icons":
            return super().apply_one(queryset, name, value)
        assets = Asset.objects.filter(variant__isnull=False)
        if value == "approved":
            assets = assets.filter(status="approved")
        condition = Q(pk__in=assets.values("variant__concept"))
        return queryset.exclude(condition) if value == "none" else queryset.filter(condition)


class VariantFilter(RecordFilter):
    category = record_field("Category", Category.objects.all())
    icons = choice_field("Icons", [("some", "Has some"), ("none", "None")])
    lookups = {"category": "concept__category"}

    def apply_one(self, queryset, name, value):
        if name == "icons":
            return queryset.filter(assets__isnull=value == "none").distinct()
        return super().apply_one(queryset, name, value)


class AssetFilter(RecordFilter):
    view = forms.ChoiceField(
        choices=[("grid", "Grid"), ("list", "List")], required=False, widget=forms.HiddenInput
    )
    status = choice_field("Review", Asset.Status.choices)
    concept = choice_field("Concept", [("yes", "Chosen"), ("no", "Not decided")])
    category = record_field("Category", Category.objects.all())
    vehicle_type = record_field("Vehicle type", VehicleType.objects.all())
    tag = record_field("Tag", Tag.objects.all())
    format = choice_field("Format", Asset.Format.choices)
    source = record_field("Source", AssetSource.objects.all())
    licence = record_field("Licence", Licence.objects.all())
    licence_status = choice_field(
        "Licence status",
        [("none", "Not recorded"), ("not_verified", "Not verified"), ("verified", "Verified")],
    )
    cleared = choice_field("Cleared for", licensing.Use.choices)
    flagged = choice_field("Warnings", [("yes", "Has warnings"), ("no", "None")])
    job = record_field("Import", ImportJob.objects.all())
    # Filters apply in this order, so this picks one file out of those the others left.
    show = forms.ChoiceField(
        label="Show",
        choices=[("", "Every file"), ("icons", "One file per icon")],
        required=False,
    )
    sorts = {
        "newest": ("Newest", ["-created_at", "-pk"]),
        "oldest": ("Oldest", ["created_at", "pk"]),
        "name": ("Name, A to Z", ["name", "pk"]),
        "changed": ("Last changed", ["-updated_at", "-pk"]),
        "size": ("Largest file", ["-size", "-pk"]),
    }
    lookups = {"category": "variant__concept__category", "licence": "assetlicence__licence"}

    def apply_one(self, queryset, name, value):
        if name == "show":
            return families.one_each(queryset)
        if name == "concept":
            return queryset.filter(variant__isnull=value == "no")
        if name == "vehicle_type":
            # An icon also counts if its concept applies to that vehicle.
            return queryset.filter(
                Q(pk__in=Asset.objects.filter(vehicle_types=value).values("pk"))
                | Q(
                    pk__in=Asset.objects.filter(variant__concept__vehicle_types=value).values("pk"),
                    vehicle_types__isnull=True,
                )
            )
        if name == "tag":
            return queryset.filter(
                pk__in=Asset.objects.filter(Q(tags=value) | Q(variant__concept__tags=value)).values(
                    "pk"
                )
            )
        if name == "licence_status":
            verified = licensing.cleared_for(licensing.Use.INTERNAL)
            if value == "none":
                return queryset.filter(assetlicence__isnull=True)
            return queryset.filter(verified) if value == "verified" else queryset.exclude(verified)
        if name == "cleared":
            return queryset.filter(licensing.cleared_for(value))
        if name == "flagged":
            return queryset.exclude(warnings=[]) if value == "yes" else queryset.filter(warnings=[])
        if name == "job":
            added = ImportItem.objects.filter(job=value, outcome=ImportItem.Outcome.ADDED)
            return queryset.filter(pk__in=added.values("asset"))
        return super().apply_one(queryset, name, value)


class ImportJobFilter(RecordFilter):
    status = choice_field("Status", ImportJob.Status.choices)
    source = record_field("Source", AssetSource.objects.all())
    licence = record_field("Licence", Licence.objects.all())


class ImportItemFilter(RecordFilter):
    outcome = choice_field("Result", ImportItem.Outcome.choices)
    warned = choice_field("Notes", [("yes", "Has a note"), ("no", "None")])

    def apply_one(self, queryset, name, value):
        if name == "warned":
            return queryset.exclude(message="") if value == "yes" else queryset.filter(message="")
        return super().apply_one(queryset, name, value)
