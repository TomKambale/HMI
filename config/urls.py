from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("projects/", include("apps.projects.urls")),
    path("projects/", include("apps.requirements.urls")),
    path("library/", include("apps.assets.urls")),
    path("references/", include("apps.references.urls")),
    path("taxonomy/", include("apps.taxonomy.urls")),
    path("licensing/", include("apps.licensing.urls")),
]
