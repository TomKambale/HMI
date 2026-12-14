from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("taxonomy/", include("apps.taxonomy.urls")),
    path("licensing/", include("apps.licensing.urls")),
]
