from django.urls import path

from apps.core.import_views import bulk_views

from . import views

app_name = "taxonomy"


def record_paths(prefix, stem, class_prefix):
    """Every URL for one record type, including bulk upload and export."""
    bulk = bulk_views(getattr(views, f"{class_prefix}ListView"))
    return [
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
        path(f"{prefix}/import/", bulk["import"].as_view(), name=f"{stem}_import"),
        path(
            f"{prefix}/import/confirm/",
            bulk["import_confirm"].as_view(),
            name=f"{stem}_import_confirm",
        ),
        path(f"{prefix}/import/template/", bulk["template"].as_view(), name=f"{stem}_template"),
        path(f"{prefix}/export/", bulk["export"].as_view(), name=f"{stem}_export"),
    ]


urlpatterns = [
    *record_paths("categories", "category", "Category"),
    *record_paths("vehicle-types", "vehicletype", "VehicleType"),
    *record_paths("tags", "tag", "Tag"),
    *record_paths("synonyms", "termsynonym", "TermSynonym"),
]
