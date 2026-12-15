from django import forms

from apps.core.forms import ActiveChoicesMixin, BootstrapFormMixin

from .models import Project


class ProjectForm(ActiveChoicesMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Project
        fields = [
            "name",
            "version",
            "description",
            "vehicle_type",
            "manufacturer",
            "vehicle_model",
            "display_width",
            "display_height",
            "target_platform",
            "is_active",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
