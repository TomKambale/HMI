from apps.assets.filters import record_field
from apps.core.filters import RecordFilter, choice_field
from apps.taxonomy.models import Category, VehicleType

from .models import ProjectRequirement, RequirementImport

Issue = ProjectRequirement.Issue


class RequirementFilter(RecordFilter):
    category = record_field("Category", Category.objects.all())
    vehicle_type = record_field("Vehicle type", VehicleType.objects.all())
    attention = choice_field("Attention", [("yes", "Needs attention"), ("no", "None needed")])
    issue = choice_field(
        "Issue",
        [
            (Issue.VAGUE.value, "Unclear name"),
            (Issue.SEVERAL.value, "Maybe several icons"),
            (Issue.CATEGORY.value, "Unknown category"),
            (Issue.VEHICLE_TYPE.value, "Unknown vehicle type"),
            ("same_name", "Same name as another"),
        ],
    )
    missing = choice_field(
        "Missing",
        [
            ("identifier", "Requirement ID"),
            ("category", "Category"),
            ("description", "Description"),
        ],
    )
    sorts = {
        "list": ("List order", ["position", "pk"]),
        "identifier": ("Requirement ID", ["normalised_identifier", "position", "pk"]),
        "name": ("Name, A to Z", ["name", "pk"]),
        "changed": ("Last changed", ["-updated_at", "-pk"]),
    }

    def apply_one(self, queryset, name, value):
        if name == "attention":
            return queryset.filter(needs_attention=value == "yes")
        if name == "issue":
            if value == "same_name":
                return queryset.filter(shares_name=True)
            return queryset.filter(issues__contains=[value])
        if name == "missing":
            empty = {"category__isnull": True} if value == "category" else {value: ""}
            return queryset.filter(**empty)
        return super().apply_one(queryset, name, value)


class RequirementImportFilter(RecordFilter):
    status = choice_field("Status", RequirementImport.Status.choices)
    file_format = choice_field("Format", RequirementImport.Format.choices)
    left_out = choice_field("Rows left out", [("yes", "Some"), ("no", "None")])

    def apply_one(self, queryset, name, value):
        if name == "left_out":
            return (
                queryset.filter(rejected__gt=0) if value == "yes" else queryset.filter(rejected=0)
            )
        return super().apply_one(queryset, name, value)
