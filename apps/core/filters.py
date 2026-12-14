"""Filters shown above every table.

A filter is a form whose fields name the lookups they apply, so a table declares what can be
filtered and gets the controls, validation and query from one place.
"""

from django import forms
from django.contrib.contenttypes.models import ContentType

from .forms import BootstrapFormMixin
from .models import AuditLog


def choice_field(label, choices):
    return forms.ChoiceField(label=label, choices=[("", "All"), *choices], required=False)


def date_field(label):
    widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    return forms.DateField(label=label, required=False, widget=widget)


class RecordFilter(BootstrapFormMixin, forms.Form):
    lookups = {}  # field name: ORM lookup; defaults to the field name itself

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            is_select = isinstance(field.widget, forms.Select)
            field.widget.attrs["class"] += " form-select-sm" if is_select else " form-control-sm"

    @property
    def active(self):
        """The filters in use. Unusable values are dropped and shown as errors instead."""
        self.is_valid()
        return {name: value for name, value in self.cleaned_data.items() if value not in (None, "")}

    @property
    def is_filtering(self):
        return bool(self.active)

    def apply(self, queryset):
        for name, value in self.active.items():
            queryset = self.apply_one(queryset, name, value)
        return queryset

    def apply_one(self, queryset, name, value):
        return queryset.filter(**{self.lookups.get(name, name): value})


class ActiveFilter(RecordFilter):
    """For anything that can be switched off instead of deleted."""

    status = choice_field("Status", [("active", "Active"), ("inactive", "Inactive")])

    def apply_one(self, queryset, name, value):
        if name == "status":
            return queryset.filter(is_active=value == "active")
        return super().apply_one(queryset, name, value)


class AuditFilter(RecordFilter):
    action = choice_field("Action", AuditLog.Action.choices)
    record_type = forms.ModelChoiceField(
        ContentType.objects.none(), label="Record type", required=False, empty_label="All"
    )
    actor_name = choice_field("Who", [])
    since = date_field("From")
    until = date_field("To")
    lookups = {
        "record_type": "content_type",
        "since": "created_at__date__gte",
        "until": "created_at__date__lte",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        used = AuditLog.objects.order_by().values("content_type").distinct()
        self.fields["record_type"].queryset = ContentType.objects.filter(pk__in=used)
        self.fields["record_type"].label_from_instance = lambda kind: kind.name.capitalize()
        names = AuditLog.objects.order_by("actor_name").values_list("actor_name", flat=True)
        self.fields["actor_name"].choices = [("", "All"), *((n, n) for n in names.distinct())]
