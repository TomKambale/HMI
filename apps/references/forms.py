from django import forms

from apps.core.forms import ActiveChoicesMixin, BootstrapFormMixin

from .models import OEMReference


class ReferenceForm(ActiveChoicesMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = OEMReference
        fields = ["title", "kind", "publisher", "section", "url", "concepts", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}
