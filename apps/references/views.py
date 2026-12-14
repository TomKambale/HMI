from apps.core.views import RecordCreateView, RecordDeleteView, RecordListView, RecordUpdateView

from .filters import ReferenceFilter
from .forms import ReferenceForm
from .models import OEMReference


class ReferenceMixin:
    model = OEMReference
    namespace = "references"
    url_stem = "reference"
    form_class = ReferenceForm


class ReferenceListView(ReferenceMixin, RecordListView):
    table_template = "references/_reference_table.html"
    intro = "Where symbol meanings come from. Citations only: no standard's text or OEM artwork."
    search_fields = ("title", "publisher", "section", "notes", "concepts__name")
    filter_class = ReferenceFilter

    def get_queryset(self):
        return super().get_queryset().prefetch_related("concepts")


class ReferenceCreateView(ReferenceMixin, RecordCreateView):
    pass


class ReferenceUpdateView(ReferenceMixin, RecordUpdateView):
    pass


class ReferenceDeleteView(ReferenceMixin, RecordDeleteView):
    pass
