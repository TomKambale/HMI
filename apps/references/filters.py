from apps.assets.filters import record_field
from apps.assets.models import IconConcept
from apps.core.filters import RecordFilter, choice_field

from .models import OEMReference


class ReferenceFilter(RecordFilter):
    kind = choice_field("Kind", OEMReference.Kind.choices)
    concept = record_field(
        "Concept", IconConcept.objects.filter(references__isnull=False).distinct()
    )
    lookups = {"concept": "concepts"}
