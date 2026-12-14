"""Dashboard, audit log, and the base views every simple record type reuses."""

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db.models import ProtectedError, Q
from django.forms import Form
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.utils.functional import cached_property
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView

from services import dashboard, records

from .filters import AuditFilter
from .models import AuditLog


class DashboardView(TemplateView):
    template_name = "core/dashboard.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, **dashboard.summary(self.request.user))


class RecordMixin(PermissionRequiredMixin):
    """Permissions, URLs and labels derived from the model.

    URL names follow "<namespace>:<url_stem>_list|_create|_update|_delete".
    """

    action = "view"
    namespace = ""
    url_stem = ""
    raise_exception = True

    def get_permission_required(self):
        return [self.permission_name(self.action)]

    def permission_name(self, action):
        return f"{self.model._meta.app_label}.{action}_{self.model._meta.model_name}"

    def url_name(self, action):
        return f"{self.namespace}:{self.url_stem}_{action}"

    def get_list_url(self):
        return reverse(self.url_name("list"))

    def get_success_url(self):
        return self.get_list_url()

    def get_context_data(self, **kwargs):
        user = self.request.user
        return super().get_context_data(
            **kwargs,
            label=self.model._meta.verbose_name,
            label_plural=self.model._meta.verbose_name_plural,
            list_url=self.get_list_url(),
            can_add=user.has_perm(self.permission_name("add")),
            can_change=user.has_perm(self.permission_name("change")),
            can_delete=user.has_perm(self.permission_name("delete")),
        )


class RecordListView(RecordMixin, ListView):
    """Searchable, filterable, paginated table. HTMX requests get only the results fragment.

    Every table sets `search_fields` and `filter_class`. Setting `import_spec` as well adds
    the Excel export and bulk upload buttons.
    """

    template_name = "core/record_list.html"
    results_template = "core/_record_results.html"
    table_template = ""
    intro = ""
    search_fields = ()
    filter_class = None
    import_spec = None
    paginate_by = 25
    has_create = True

    def get_ordering(self):
        # Said explicitly because Django ignores a model's default once rows are counted.
        return self.model._meta.ordering

    def get_queryset(self):
        queryset = super().get_queryset()
        # Every word must appear somewhere, not necessarily in the same field. Subqueries keep
        # one row per record even when a word matches several tags or other names.
        for word in self.query.split()[:10]:
            condition = Q()
            for field in self.search_fields:
                condition |= Q(**{f"{field}__icontains": word})
            queryset = queryset.filter(pk__in=self.model.objects.filter(condition).values("pk"))
        return self.filter_form.apply(queryset)

    @cached_property
    def filter_form(self):
        return self.filter_class(self.request.GET)

    @property
    def query(self):
        return self.request.GET.get("q", "").strip()

    def get_template_names(self):
        htmx = self.request.htmx
        if htmx and not htmx.history_restore_request:
            return [self.results_template]
        return [self.template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(query=self.query, table_template=self.table_template, intro=self.intro)
        context.update(filter_form=self.filter_form, filtering=self.filter_form.is_filtering)
        if self.import_spec:
            context["export_url"] = reverse(self.url_name("export"))
            if context["can_change"] and (context["can_add"] or self.import_spec.update_only):
                context["import_url"] = reverse(self.url_name("import"))
        if self.has_create and context["can_add"]:
            context["create_url"] = reverse(self.url_name("create"))
        return context

    def render_to_response(self, context, **kwargs):
        response = super().render_to_response(context, **kwargs)
        patch_vary_headers(response, ["HX-Request"])
        return response


class RecordFormMixin(RecordMixin):
    template_name = "core/record_form.html"
    verb = ""

    def save(self, form):
        return records.save_form(form, self.request.user)

    def form_valid(self, form):
        self.object = self.save(form)
        messages.success(self.request, f"{self.object} was {self.verb}.")
        return HttpResponseRedirect(self.get_success_url())


class RecordCreateView(RecordFormMixin, CreateView):
    action = "add"
    verb = "created"


class RecordUpdateView(RecordFormMixin, UpdateView):
    action = "change"
    verb = "updated"


class RecordDeleteView(RecordMixin, DeleteView):
    """Confirmation in a modal for HTMX, or on its own page without JavaScript."""

    action = "delete"

    def get_form_class(self):
        # Confirming needs no fields, even if the record's views share a form_class.
        return Form

    def get_template_names(self):
        if self.request.htmx:
            return ["components/confirm_delete_modal.html"]
        return ["core/record_confirm_delete.html"]

    def delete_object(self):
        records.delete_record(self.object, self.request.user)

    def form_valid(self, form):
        name = str(self.object)
        try:
            self.delete_object()
        except ProtectedError:
            messages.error(
                self.request, f"{name} is in use, so it can't be deleted. Make it inactive instead."
            )
        else:
            messages.success(self.request, f"{name} was deleted.")
        return HttpResponseRedirect(self.get_success_url())


class AuditListView(RecordListView):
    model = AuditLog
    namespace = "core"
    url_stem = "audit"
    table_template = "core/_audit_table.html"
    intro = "Every change made through the application. Records can't be edited or removed."
    search_fields = ("actor_name", "object_repr")
    filter_class = AuditFilter
    has_create = False

    def get_queryset(self):
        return super().get_queryset().select_related("content_type")
