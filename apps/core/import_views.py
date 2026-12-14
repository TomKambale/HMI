"""Bulk upload from Excel: upload, preview, confirm. Also the template and export downloads."""

import secrets

from django import forms
from django.contrib import messages
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views import View
from django.views.generic import FormView

from services import bulk_import
from services.spreadsheets import CONTENT_TYPE, SpreadsheetError

from .forms import BootstrapFormMixin
from .views import RecordMixin

SESSION_KEY = "bulk_import"


class ImportForm(BootstrapFormMixin, forms.Form):
    file = forms.FileField(
        label="Excel file (.xlsx)",
        widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}),
        help_text=f"The first sheet is read, up to {bulk_import.MAX_ROWS:,} rows.",
    )
    update_existing = forms.BooleanField(
        label="Update records that already exist",
        required=False,
        help_text="Otherwise they are left as they are. Empty cells never erase anything.",
    )


class ImportMixin(RecordMixin):
    spec = None

    def get_permission_required(self):
        actions = ["change"] if self.spec.update_only else ["add", "change"]
        return [self.permission_name(action) for action in actions]


class RecordImportView(ImportMixin, FormView):
    """Upload a file and see what it would do. Nothing is saved at this step."""

    form_class = ImportForm
    template_name = "core/record_import.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs, spec=self.spec, template_url=reverse(self.url_name("template"))
        )

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if self.spec.update_only:
            del form.fields["update_existing"]  # it can't do anything else
        return form

    def form_valid(self, form):
        upload = form.cleaned_data["file"]
        update_existing = form.cleaned_data.get("update_existing", True)
        try:
            rows, ignored = bulk_import.read_file(self.spec, upload)
        except SpreadsheetError as error:
            form.add_error("file", str(error))
            return self.form_invalid(form)
        result = bulk_import.preview(
            self.spec, rows, self.request.user, update_existing=update_existing
        )
        token = secrets.token_urlsafe(16)
        self.request.session[SESSION_KEY] = {
            "token": token,
            "record_type": self.model._meta.label,
            "file_name": upload.name[:200],
            "rows": rows,
            "update_existing": update_existing,
        }
        context = self.get_context_data(
            form=form,
            result=result,
            ignored=ignored,
            token=token,
            file_name=upload.name,
            confirm_url=reverse(self.url_name("import_confirm")),
        )
        return render(self.request, "core/record_import_preview.html", context)


class RecordImportConfirmView(ImportMixin, View):
    """Save the rows from the last preview."""

    http_method_names = ["post"]

    def post(self, request):
        pending = request.session.get(SESSION_KEY) or {}
        matches = (
            pending.get("token") == request.POST.get("token", "")
            and pending.get("record_type") == self.model._meta.label
        )
        if not pending or not matches:
            messages.error(request, "That preview has expired. Upload the file again.")
            return HttpResponseRedirect(reverse(self.url_name("import")))
        del request.session[SESSION_KEY]
        result = bulk_import.run(
            self.spec,
            pending["rows"],
            request.user,
            update_existing=pending["update_existing"],
            source=pending["file_name"],
        )
        created = result.count(bulk_import.Outcome.CREATED)
        updated = result.count(bulk_import.Outcome.UPDATED)
        messages.success(request, f"Import finished: {created} added, {updated} updated.")
        if result.problems:
            numbers = ", ".join(str(row.number) for row in result.problems[:20])
            more = " and others" if len(result.problems) > 20 else ""
            messages.warning(request, f"Rows with problems were left out: {numbers}{more}.")
        return HttpResponseRedirect(self.get_success_url())


def _download(content, name):
    return HttpResponse(
        content,
        content_type=CONTENT_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )


class RecordTemplateView(ImportMixin, View):
    def get(self, request):
        name = slugify(self.model._meta.verbose_name_plural)
        return _download(bulk_import.template_workbook(self.spec), f"{name}-template")


class RecordExportMixin:
    """Mixed into a list view, so a download holds exactly what the table is showing."""

    def get(self, request, *args, **kwargs):
        name = slugify(self.model._meta.verbose_name_plural)
        content = bulk_import.export_workbook(self.import_spec, self.get_queryset())
        return _download(content, f"{name}-{timezone.localdate():%Y-%m-%d}")


def bulk_views(list_view):
    """Build the import, confirm, template and export views for a list view with a spec."""
    attributes = {
        "model": list_view.model,
        "namespace": list_view.namespace,
        "url_stem": list_view.url_stem,
        "spec": list_view.import_spec,
    }
    stem = list_view.__name__.removesuffix("ListView")
    return {
        "import": type(f"{stem}ImportView", (RecordImportView,), attributes),
        "import_confirm": type(f"{stem}ImportConfirmView", (RecordImportConfirmView,), attributes),
        "template": type(f"{stem}TemplateView", (RecordTemplateView,), attributes),
        "export": type(f"{stem}ExportView", (RecordExportMixin, list_view), {}),
    }
