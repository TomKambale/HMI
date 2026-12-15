from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView

from apps.core.views import (
    RecordCreateView,
    RecordDeleteView,
    RecordListView,
    RecordMixin,
    RecordUpdateView,
)
from services import licensing

from . import imports
from .filters import LicenceFilter, SourceFilter
from .forms import AssetSourceForm, LicenceForm
from .models import AssetSource, Licence


class LicenceMixin:
    model = Licence
    namespace = "licensing"
    url_stem = "licence"


class LicenceListView(LicenceMixin, RecordListView):
    table_template = "licensing/_licence_table.html"
    intro = "Record terms exactly as the licence states them. Leave anything unclear as Unknown."
    search_fields = ("name", "version", "notes")
    filter_class = LicenceFilter
    import_spec = imports.LICENCES


class LicenceDetailView(LicenceMixin, RecordMixin, DetailView):
    template_name = "licensing/licence_detail.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs,
            missing=licensing.missing_for_verification(self.object),
            permissions=[
                (Licence._meta.get_field(name).verbose_name, getattr(self.object, name))
                for name in Licence.PERMISSION_FIELDS
            ],
        )


class LicenceFormMixin(LicenceMixin):
    form_class = LicenceForm

    def save(self, form):
        return licensing.save_licence(form, self.request.user)

    def get_success_url(self):
        return reverse("licensing:licence_detail", args=[self.object.pk])


class LicenceCreateView(LicenceFormMixin, RecordCreateView):
    pass


class LicenceUpdateView(LicenceFormMixin, RecordUpdateView):
    pass


class LicenceDeleteView(LicenceMixin, RecordDeleteView):
    pass


class LicenceVerificationView(PermissionRequiredMixin, View):
    """POST only: add or remove verification."""

    permission_required = "licensing.verify_licence"
    raise_exception = True
    http_method_names = ["post"]
    verify = True

    def post(self, request, pk):
        change = licensing.verify_licence if self.verify else licensing.unverify_licence
        try:
            licence = change(pk, request.user)
        except Licence.DoesNotExist as error:
            raise Http404 from error
        except licensing.VerificationError as error:
            messages.error(request, str(error))
        else:
            state = "verified" if licence.is_verified else "no longer verified"
            messages.success(request, f"{licence} is {state}.")
        return HttpResponseRedirect(reverse("licensing:licence_detail", args=[pk]))


class SourceMixin:
    model = AssetSource
    namespace = "licensing"
    url_stem = "source"


class SourceListView(SourceMixin, RecordListView):
    table_template = "licensing/_source_table.html"
    intro = "Where icons come from. A public web page isn't permission to reuse its artwork."
    search_fields = ("name", "author", "url", "notes")
    filter_class = SourceFilter
    import_spec = imports.SOURCES


class SourceCreateView(SourceMixin, RecordCreateView):
    form_class = AssetSourceForm


class SourceUpdateView(SourceMixin, RecordUpdateView):
    form_class = AssetSourceForm


class SourceDeleteView(SourceMixin, RecordDeleteView):
    pass
