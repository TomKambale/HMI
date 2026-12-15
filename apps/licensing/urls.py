from django.urls import path

from apps.core.record_urls import bulk_paths

from . import views

app_name = "licensing"

urlpatterns = [
    path("licences/", views.LicenceListView.as_view(), name="licence_list"),
    path("licences/new/", views.LicenceCreateView.as_view(), name="licence_create"),
    path("licences/<int:pk>/", views.LicenceDetailView.as_view(), name="licence_detail"),
    path("licences/<int:pk>/edit/", views.LicenceUpdateView.as_view(), name="licence_update"),
    path("licences/<int:pk>/delete/", views.LicenceDeleteView.as_view(), name="licence_delete"),
    path(
        "licences/<int:pk>/verify/", views.LicenceVerificationView.as_view(), name="licence_verify"
    ),
    path(
        "licences/<int:pk>/unverify/",
        views.LicenceVerificationView.as_view(verify=False),
        name="licence_unverify",
    ),
    path("sources/", views.SourceListView.as_view(), name="source_list"),
    path("sources/new/", views.SourceCreateView.as_view(), name="source_create"),
    path("sources/<int:pk>/", views.SourceUpdateView.as_view(), name="source_update"),
    path("sources/<int:pk>/delete/", views.SourceDeleteView.as_view(), name="source_delete"),
    *bulk_paths(views.LicenceListView, "licences"),
    *bulk_paths(views.SourceListView, "sources"),
]
