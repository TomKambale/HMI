from apps.core.record_urls import record_paths

from . import views

app_name = "references"

urlpatterns = record_paths(views, "citations", "reference", "Reference")
