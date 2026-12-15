import csv
import io

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.text import slugify
from django.views import View
from django.views.generic import DetailView, FormView

from apps.core.bulk import BulkActionView, Page
from apps.core.views import (
    RecordCreateView,
    RecordDeleteView,
    RecordListView,
    RecordMixin,
    RecordUpdateView,
)
from apps.projects.models import Project
from services import spreadsheets
from services.requirements import imports, records, tables

from . import filters, forms
from .models import ProjectRequirement, RequirementImport

PREVIEW_ROWS = 200


class InProjectMixin:
    """For pages about one project, or about a record that belongs to one."""

    namespace = "requirements"
    tab = "requirements"

    @cached_property
    def project(self):
        record = getattr(self, "object", None)
        if record is not None:
            return record.project
        return get_object_or_404(Project, pk=self.kwargs["pk"])

    def get_list_url(self):
        return reverse(self.url_name("list"), args=[self.project.pk])

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, project=self.project, tab=self.tab)


# ---- requirements ----


class RequirementMixin(InProjectMixin):
    model = ProjectRequirement
    url_stem = "requirement"


class RequirementListView(RequirementMixin, RecordListView):
    template_name = "requirements/requirement_list.html"
    results_template = "requirements/_requirement_results.html"
    search_fields = (
        "identifier",
        "name",
        "description",
        "notes",
        "category__name",
        "category_as_written",
        "vehicle_type__name",
        "vehicle_type_as_written",
    )
    filter_class = filters.RequirementFilter
    has_create = False  # the button needs the project, so the template adds it
    paginate_by = 50

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.filter(project=self.project).select_related("category", "vehicle_type")

    @property
    def queryset(self):
        return ProjectRequirement.objects.with_attention()

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs,
            page_title="Requirements",
            selection_query=self.request.GET.urlencode(),
            export_url=reverse("requirements:requirement_export", args=[self.project.pk]),
        )


class RequirementExportView(RequirementListView):
    """What the table is showing, in the layout an upload reads."""

    def get(self, request, *args, **kwargs):
        rows = [
            [
                item.identifier,
                item.name,
                item.category.name if item.category else item.category_as_written,
                item.vehicle_type.name if item.vehicle_type else item.vehicle_type_as_written,
                item.description,
                item.notes,
            ]
            for item in self.get_queryset()
        ]
        content = spreadsheets.build_workbook("Requirements", _headings(), rows)
        name = slugify(str(self.project))[:60] or "project"
        return _download(
            content,
            f"{name}-requirements-{timezone.localdate():%Y-%m-%d}.xlsx",
            spreadsheets.CONTENT_TYPE,
        )


class RequirementFormMixin(RequirementMixin):
    form_class = forms.RequirementForm
    template_name = "requirements/requirement_form.html"

    def save(self, form):
        return records.save_requirement(form, self.request.user)


class RequirementCreateView(RequirementFormMixin, RecordCreateView):
    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "instance": ProjectRequirement(project=self.project)}

    def get_success_url(self):
        if "another" in self.request.POST:
            return self.request.path
        return self.get_list_url()


class RequirementUpdateView(RequirementFormMixin, RecordUpdateView):
    @property
    def queryset(self):
        return ProjectRequirement.objects.with_attention().select_related("project")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "has_issues": bool(self.object.issue_messages)}


class RequirementDeleteView(RequirementMixin, RecordDeleteView):
    pass


class RequirementBulkView(BulkActionView):
    list_view = RequirementListView
    noun = ("requirement", "requirements")
    permissions = {
        "edit": "requirements.change_projectrequirement",
        "checked": "requirements.change_projectrequirement",
        "delete": "requirements.delete_projectrequirement",
    }
    pages = {
        "edit": Page(
            "Edit the selected requirements",
            "Save",
            "Empty fields leave them as they are.",
            forms.BulkRequirementForm,
        ),
        "delete": Page(
            "Delete the selected requirements", "Delete", "This can't be undone.", danger=True
        ),
    }
    pages_for_everything = {
        "checked": Page(
            "Mark everything found as checked",
            "Mark as checked",
            "You are accepting everything pointed out about them.",
        )
    }

    def do_edit(self, ids, form):
        changed = records.edit_many(ids, self.request.user, **form.cleaned_data)
        messages.success(self.request, f"{self.count(changed)} updated.")

    def do_checked(self, ids, form):
        changed = records.mark_checked(ids, self.request.user)
        messages.success(self.request, f"{self.count(changed)} marked as checked.")

    def do_delete(self, ids, form):
        deleted = records.delete_many(ids, self.request.user)
        messages.success(self.request, f"{self.count(deleted)} deleted.")


# ---- templates ----


def _headings():
    return [field.heading for field in tables.FIELDS]


def _download(content, name, content_type):
    return HttpResponse(
        content,
        content_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


class TemplateView(PermissionRequiredMixin, View):
    """An empty list to fill in."""

    permission_required = "requirements.view_projectrequirement"
    raise_exception = True
    file_format = "xlsx"

    def get(self, request):
        if self.file_format == "csv":
            buffer = io.StringIO()
            csv.writer(buffer).writerow(_headings())
            # The marker makes Excel read and save the file as UTF-8.
            content = buffer.getvalue().encode("utf-8-sig")
            return _download(content, "requirements-template.csv", "text/csv; charset=utf-8")
        notes = [
            (
                field.heading,
                ("Required. " if field.required else "Optional. ")
                + field.help
                + (f" Example: {field.example}" if field.example else ""),
            )
            for field in tables.FIELDS
        ]
        content = spreadsheets.build_template("Requirements", _headings(), notes)
        return _download(content, "requirements-template.xlsx", spreadsheets.CONTENT_TYPE)


# ---- uploads ----


class ImportMixin(InProjectMixin):
    model = RequirementImport
    url_stem = "import"
    tab = "uploads"


class UploadView(ImportMixin, RecordMixin, FormView):
    """Read a list and keep it. The next page shows what it would do."""

    template_name = "requirements/upload.html"
    form_class = forms.UploadForm

    def get_permission_required(self):
        return ["requirements.add_requirementimport", "requirements.add_projectrequirement"]

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, fields=tables.FIELDS)

    def form_valid(self, form):
        file = form.cleaned_data["file"]
        try:
            if file and file.size > tables.MAX_FILE_BYTES:
                limit = tables.MAX_FILE_BYTES // 1024 // 1024
                raise spreadsheets.SpreadsheetError(f"The file is larger than {limit} MB.")
            if file:
                name, (file_format, table) = file.name, tables.read_file(file.name, file.read())
            else:
                name = "Pasted list"
                file_format, table = tables.read_pasted(form.cleaned_data["pasted"])
        except spreadsheets.SpreadsheetError as error:
            form.add_error("file" if file else "pasted", str(error))
            return self.form_invalid(form)
        upload = imports.create_import(self.project, name, file_format, table, self.request.user)
        return HttpResponseRedirect(upload.get_absolute_url())


class ImportListView(ImportMixin, RecordListView):
    template_name = "requirements/import_list.html"
    table_template = "requirements/_import_table.html"
    search_fields = ("file_name", "created_by__username")
    filter_class = filters.RequirementImportFilter
    has_create = False

    def get_queryset(self):
        queryset = super().get_queryset().filter(project=self.project)
        # The stored lists can be large, and the table doesn't show them.
        return queryset.select_related("created_by").defer("table", "problems")

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, page_title="Uploads")


class ImportDetailView(ImportMixin, RecordMixin, DetailView):
    """An open upload: its columns and preview. A saved one: what it did.

    Posting changes how the list is read and shows the preview again. It saves no requirements.
    """

    queryset = RequirementImport.objects.select_related("project", "created_by")

    def get_template_names(self):
        if self.object.status == RequirementImport.Status.FINISHED:
            return ["requirements/import_finished.html"]
        if self.request.htmx:
            return ["requirements/_import_body.html"]
        return ["requirements/import_open.html"]

    def get_context_data(self, form=None, **kwargs):
        context = super().get_context_data(**kwargs, upload=self.object)
        if self.object.status == RequirementImport.Status.OPEN:
            context["form"] = form or forms.ColumnsForm(upload=self.object)
            context["column_fields"] = [
                context["form"][f"column_{field.name}"] for field in tables.FIELDS
            ]
            if "name" in self.object.columns and not context["form"].errors:
                plan = imports.plan(self.object)
                context["plan"] = plan
                context["shown"] = plan.rows[:PREVIEW_ROWS]
                context["hidden"] = max(len(plan.rows) - PREVIEW_ROWS, 0)
        return context

    def post(self, request, pk):
        self.object = self.get_object()
        if not request.user.has_perm("requirements.change_requirementimport"):
            raise PermissionDenied
        if self.object.status == RequirementImport.Status.FINISHED:
            return HttpResponseRedirect(self.object.get_absolute_url())
        form = forms.ColumnsForm(request.POST, upload=self.object)
        if form.is_valid():
            imports.change_settings(self.object, **form.settings)
            if not request.htmx:
                return HttpResponseRedirect(self.object.get_absolute_url())
            form = None
        return self.render_to_response(self.get_context_data(form=form))


class ImportStepView(PermissionRequiredMixin, View):
    """POST only, on an upload that hasn't been saved yet."""

    permission_required = ("requirements.add_projectrequirement",)
    raise_exception = True
    http_method_names = ["post"]

    def get_upload(self):
        return get_object_or_404(RequirementImport, pk=self.kwargs["pk"])


class ImportSaveView(ImportStepView):
    permission_required = (
        "requirements.add_projectrequirement",
        "requirements.change_projectrequirement",
    )

    def post(self, request, pk):
        upload = self.get_upload()
        revision = request.POST.get("revision", "")
        try:
            number = int(revision) if revision.isascii() and revision.isdigit() else 0
            upload = imports.save(upload.pk, number, request.user)
        except imports.ImportChanged:
            messages.warning(request, "This upload changed in the meantime. Check it again.")
        else:
            messages.success(
                request, f"List saved: {upload.added} added, {upload.updated} updated."
            )
        return HttpResponseRedirect(upload.get_absolute_url())


class ImportDiscardView(ImportStepView):
    """Forget an upload that was never saved. Its requirements don't exist yet."""

    def post(self, request, pk):
        upload = self.get_upload()
        deleted, _ = RequirementImport.objects.filter(
            pk=upload.pk, status=RequirementImport.Status.OPEN
        ).delete()
        if deleted:
            messages.success(request, f"{upload} was discarded. Nothing was saved.")
        return HttpResponseRedirect(reverse("requirements:import_list", args=[upload.project_id]))


class ImportDeleteView(ImportMixin, RecordDeleteView):
    """Removes the record of an upload. The requirements it added stay."""
