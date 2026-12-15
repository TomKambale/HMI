from django.urls import path

from .import_views import bulk_views


def record_paths(views, prefix, stem, class_prefix):
    """List, create, update and delete URLs, plus bulk upload and export if there is a spec."""
    list_view = getattr(views, f"{class_prefix}ListView")
    paths = [
        path(
            f"{prefix}/", getattr(views, f"{class_prefix}ListView").as_view(), name=f"{stem}_list"
        ),
        path(
            f"{prefix}/new/",
            getattr(views, f"{class_prefix}CreateView").as_view(),
            name=f"{stem}_create",
        ),
        path(
            f"{prefix}/<int:pk>/",
            getattr(views, f"{class_prefix}UpdateView").as_view(),
            name=f"{stem}_update",
        ),
        path(
            f"{prefix}/<int:pk>/delete/",
            getattr(views, f"{class_prefix}DeleteView").as_view(),
            name=f"{stem}_delete",
        ),
    ]
    return paths + (bulk_paths(list_view, prefix) if list_view.import_spec else [])


def bulk_paths(list_view, prefix):
    """Excel upload, template and export URLs for a list view with an import spec."""
    bulk, stem = bulk_views(list_view), list_view.url_stem
    return [
        path(f"{prefix}/import/", bulk["import"].as_view(), name=f"{stem}_import"),
        path(
            f"{prefix}/import/confirm/",
            bulk["import_confirm"].as_view(),
            name=f"{stem}_import_confirm",
        ),
        path(f"{prefix}/import/template/", bulk["template"].as_view(), name=f"{stem}_template"),
        path(f"{prefix}/export/", bulk["export"].as_view(), name=f"{stem}_export"),
    ]
