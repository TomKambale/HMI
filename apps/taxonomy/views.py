from apps.core.views import RecordCreateView, RecordDeleteView, RecordListView, RecordUpdateView

from . import filters, forms, imports
from .models import Category, Tag, TermSynonym, VehicleType


class CategoryMixin:
    model = Category
    namespace = "taxonomy"
    url_stem = "category"


class CategoryListView(CategoryMixin, RecordListView):
    table_template = "taxonomy/_category_table.html"
    intro = "Group icons by vehicle system. Other names let requirement lists use their own words."
    search_fields = ("name", "description", "aliases__name")
    filter_class = filters.CategoryFilter
    import_spec = imports.CATEGORIES

    def get_queryset(self):
        return super().get_queryset().prefetch_related("aliases")


class CategoryCreateView(CategoryMixin, RecordCreateView):
    form_class = forms.CategoryForm


class CategoryUpdateView(CategoryMixin, RecordUpdateView):
    form_class = forms.CategoryForm


class CategoryDeleteView(CategoryMixin, RecordDeleteView):
    pass


class VehicleTypeMixin:
    model = VehicleType
    namespace = "taxonomy"
    url_stem = "vehicletype"


class VehicleTypeListView(VehicleTypeMixin, RecordListView):
    table_template = "taxonomy/_vehicletype_table.html"
    intro = "The kinds of vehicle that icons and projects can apply to."
    search_fields = ("name", "parent__name")
    filter_class = filters.VehicleTypeFilter
    import_spec = imports.VEHICLE_TYPES

    def get_queryset(self):
        return super().get_queryset().select_related("parent")


class VehicleTypeCreateView(VehicleTypeMixin, RecordCreateView):
    form_class = forms.VehicleTypeForm


class VehicleTypeUpdateView(VehicleTypeMixin, RecordUpdateView):
    form_class = forms.VehicleTypeForm


class VehicleTypeDeleteView(VehicleTypeMixin, RecordDeleteView):
    pass


class TagMixin:
    model = Tag
    namespace = "taxonomy"
    url_stem = "tag"


class TagListView(TagMixin, RecordListView):
    table_template = "taxonomy/_tag_table.html"
    intro = "Free-form labels for finding icons."
    search_fields = ("name",)
    filter_class = filters.TagFilter
    import_spec = imports.TAGS


class TagCreateView(TagMixin, RecordCreateView):
    form_class = forms.TagForm


class TagUpdateView(TagMixin, RecordUpdateView):
    form_class = forms.TagForm


class TagDeleteView(TagMixin, RecordDeleteView):
    pass


class TermSynonymMixin:
    model = TermSynonym
    namespace = "taxonomy"
    url_stem = "termsynonym"


class TermSynonymListView(TermSynonymMixin, RecordListView):
    table_template = "taxonomy/_termsynonym_table.html"
    intro = "Abbreviations and alternative wording the matching engine will treat as equivalent."
    search_fields = ("term", "canonical", "notes")
    filter_class = filters.TermSynonymFilter
    import_spec = imports.SYNONYMS


class TermSynonymCreateView(TermSynonymMixin, RecordCreateView):
    form_class = forms.TermSynonymForm


class TermSynonymUpdateView(TermSynonymMixin, RecordUpdateView):
    form_class = forms.TermSynonymForm


class TermSynonymDeleteView(TermSynonymMixin, RecordDeleteView):
    pass
