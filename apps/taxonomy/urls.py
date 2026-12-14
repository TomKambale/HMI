from apps.core.record_urls import record_paths

from . import views

app_name = "taxonomy"


urlpatterns = [
    *record_paths(views, "categories", "category", "Category"),
    *record_paths(views, "vehicle-types", "vehicletype", "VehicleType"),
    *record_paths(views, "tags", "tag", "Tag"),
    *record_paths(views, "synonyms", "termsynonym", "TermSynonym"),
]
