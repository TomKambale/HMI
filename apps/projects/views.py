from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.functional import cached_property
from django.views.generic import DetailView

from apps.core.models import AuditLog
from apps.core.views import (
    RecordCreateView,
    RecordDeleteView,
    RecordListView,
    RecordMixin,
    RecordUpdateView,
)
from services import projects

from . import filters, imports
from .forms import ProjectForm
from .models import Project


class ProjectMixin:
    model = Project
    namespace = "projects"
    url_stem = "project"


class ProjectListView(ProjectMixin, RecordListView):
    table_template = "projects/_project_table.html"
    intro = "One per dashboard. Each has its own requirements; the icon library is shared."
    search_fields = (
        "name",
        "version",
        "description",
        "manufacturer",
        "vehicle_model",
        "vehicle_type__name",
    )
    filter_class = filters.ProjectFilter
    import_spec = imports.PROJECTS

    def get_queryset(self):
        queryset = super().get_queryset().select_related("vehicle_type")
        return queryset.annotate(requirement_count=Count("requirements"))


class ProjectDetailView(ProjectMixin, RecordMixin, DetailView):
    template_name = "projects/project_detail.html"
    queryset = Project.objects.select_related("vehicle_type", "created_by")

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs,
            project=self.object,
            tab="overview",
            summary=projects.requirement_summary(self.object),
            uploads=self.object.requirement_imports.all()[:5],
            history=AuditLog.objects.filter(project_id=self.object.pk).select_related(
                "content_type"
            )[:8],
        )


class ProjectFormMixin(ProjectMixin):
    form_class = ProjectForm

    def save(self, form):
        return projects.save_project(form, self.request.user)

    def get_success_url(self):
        return self.object.get_absolute_url()


class ProjectCreateView(ProjectFormMixin, RecordCreateView):
    pass


class ProjectUpdateView(ProjectFormMixin, RecordUpdateView):
    pass


class ProjectDeleteView(ProjectMixin, RecordDeleteView):
    pass


class ProjectHistoryView(RecordListView):
    """Every change to one project. Anyone who can see the project can see its history."""

    model = AuditLog
    namespace = "projects"
    url_stem = "history"
    template_name = "projects/project_page.html"
    table_template = "core/_audit_table.html"
    search_fields = ("actor_name", "object_repr")
    filter_class = filters.HistoryFilter
    has_create = False

    def get_permission_required(self):
        return ["projects.view_project"]

    @cached_property
    def project(self):
        return get_object_or_404(Project, pk=self.kwargs["pk"])

    def get_list_url(self):
        return reverse("projects:history_list", args=[self.project.pk])

    def get_queryset(self):
        queryset = super().get_queryset().filter(project_id=self.project.pk)
        return queryset.select_related("content_type")

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs, project=self.project, tab="history", page_title="History"
        )
