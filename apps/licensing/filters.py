from apps.core.filters import RecordFilter, choice_field

from .models import AssetSource, Licence


class LicenceFilter(RecordFilter):
    verification_status = choice_field("Terms", Licence.Verification.choices)
    commercial_use = choice_field("Commercial use", Licence.Permission.choices)
    modification = choice_field("Modification", Licence.Permission.choices)
    redistribution = choice_field("Redistribution", Licence.Permission.choices)
    attribution_required = choice_field("Attribution", Licence.Permission.choices)


class SourceFilter(RecordFilter):
    source_type = choice_field("Type", AssetSource.Type.choices)
