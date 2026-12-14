from django import forms

from apps.core.forms import BootstrapFormMixin

from .models import AssetSource, Licence


class AssetSourceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = AssetSource
        fields = ["name", "source_type", "author", "url", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}


class LicenceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Licence
        fields = [
            "name",
            "version",
            "url",
            "commercial_use",
            "modification",
            "redistribution",
            "attribution_required",
            "attribution_text",
            "documentation",
            "notes",
        ]
        widgets = {
            name: forms.Textarea(attrs={"rows": 3})
            for name in ("attribution_text", "documentation", "notes")
        }
