from django import forms

from .text import normalise


class BootstrapFormMixin:
    """Give every widget its Bootstrap class."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class NamedModelForm(BootstrapFormMixin, forms.ModelForm):
    """Reject names that differ from an existing one only by case or punctuation."""

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        key = normalise(name)
        if not key:
            raise forms.ValidationError("Use at least one letter or number.")
        clash = self._meta.model.objects.filter(normalised_name=key).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError(f"“{clash.get()}” already exists.")
        return name
