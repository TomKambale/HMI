from django.urls import path

from apps.core.record_urls import bulk_paths, record_paths

from . import views

app_name = "assets"

urlpatterns = [
    path("assets/", views.AssetListView.as_view(), name="asset_list"),
    path("assets/review/", views.ReviewQueueView.as_view(), name="review"),
    path("assets/bulk/", views.AssetBulkView.as_view(), name="bulk"),
    *bulk_paths(views.AssetListView, "assets"),
    path("assets/<int:pk>/", views.AssetDetailView.as_view(), name="asset_detail"),
    path("assets/<int:pk>/edit/", views.AssetUpdateView.as_view(), name="asset_update"),
    path("assets/<int:pk>/delete/", views.AssetDeleteView.as_view(), name="asset_delete"),
    *(
        path(
            f"assets/<int:pk>/{kind}/",
            views.AssetFileView.as_view(),
            {"kind": kind},
            name=f"asset_{kind}",
        )
        for kind in ("thumbnail", "preview", "original")
    ),
    path("upload/", views.UploadView.as_view(), name="upload"),
    path("imports/", views.ImportJobListView.as_view(), name="importjob_list"),
    path("imports/<int:pk>/", views.ImportItemListView.as_view(), name="importitem_list"),
    path("imports/<int:pk>/files/", views.ImportFilesView.as_view(), name="import_files"),
    path("imports/<int:pk>/work/", views.ImportWorkView.as_view(), name="import_work"),
    path("imports/<int:pk>/delete/", views.ImportJobDeleteView.as_view(), name="importjob_delete"),
    *record_paths(views, "concepts", "concept", "Concept"),
    path("concepts/<int:pk>/view/", views.ConceptDetailView.as_view(), name="concept_detail"),
    *record_paths(views, "designs", "variant", "Variant"),
]
