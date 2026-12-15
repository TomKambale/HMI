"""Mounted under /projects/. Where an address starts with a number, it is the project's."""

from django.urls import path

from . import views

app_name = "requirements"

urlpatterns = [
    path("<int:pk>/requirements/", views.RequirementListView.as_view(), name="requirement_list"),
    path(
        "<int:pk>/requirements/new/",
        views.RequirementCreateView.as_view(),
        name="requirement_create",
    ),
    path(
        "<int:pk>/requirements/bulk/", views.RequirementBulkView.as_view(), name="requirement_bulk"
    ),
    path(
        "<int:pk>/requirements/export/",
        views.RequirementExportView.as_view(),
        name="requirement_export",
    ),
    path(
        "requirements/<int:pk>/", views.RequirementUpdateView.as_view(), name="requirement_update"
    ),
    path(
        "requirements/<int:pk>/delete/",
        views.RequirementDeleteView.as_view(),
        name="requirement_delete",
    ),
    path("requirements/template.xlsx", views.TemplateView.as_view(), name="template_xlsx"),
    path(
        "requirements/template.csv",
        views.TemplateView.as_view(file_format="csv"),
        name="template_csv",
    ),
    path("<int:pk>/uploads/", views.ImportListView.as_view(), name="import_list"),
    path("<int:pk>/uploads/new/", views.UploadView.as_view(), name="upload"),
    path("uploads/<int:pk>/", views.ImportDetailView.as_view(), name="import_detail"),
    path("uploads/<int:pk>/save/", views.ImportSaveView.as_view(), name="import_save"),
    path("uploads/<int:pk>/discard/", views.ImportDiscardView.as_view(), name="import_discard"),
    path("uploads/<int:pk>/delete/", views.ImportDeleteView.as_view(), name="import_delete"),
]
