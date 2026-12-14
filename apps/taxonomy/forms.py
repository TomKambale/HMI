from django import forms

from apps.core.forms import AliasFormMixin, BootstrapFormMixin, NamedModelForm
from apps.core.text import normalise

from .models import Category, CategoryAlias, Tag, TermSynonym, VehicleType


class CategoryForm(AliasFormMixin, NamedModelForm):
    alias_model = CategoryAlias
    alias_owner = "category"

    aliases = forms.CharField(
        label="Other names",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="One per line. Requirement lists using these names are filed here.",
    )

    class Meta:
        model = Category
        fields = ["name", "description", "aliases", "sort_order", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class VehicleTypeForm(NamedModelForm):
    class Meta:
        model = VehicleType
        fields = ["name", "parent", "is_active"]

    def clean_parent(self):
        parent = self.cleaned_data["parent"]
        ancestor = parent
        while ancestor is not None:
            if ancestor.pk == self.instance.pk:
                raise forms.ValidationError("A type can't sit underneath itself.")
            ancestor = ancestor.parent
        return parent


class TagForm(NamedModelForm):
    class Meta:
        model = Tag
        fields = ["name", "is_active"]


class TermSynonymForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = TermSynonym
        fields = ["term", "canonical", "kind", "notes", "is_active"]

    def clean(self):
        data = super().clean()
        term, canonical = normalise(data.get("term", "")), normalise(data.get("canonical", ""))
        for name, value in (("term", term), ("canonical", canonical)):
            if data.get(name) and not value:
                self.add_error(name, "Use at least one letter or number.")
        if not term or not canonical:
            return data
        others = TermSynonym.objects.exclude(pk=self.instance.pk)
        if term == canonical:
            self.add_error("canonical", "Both terms are the same once case is ignored.")
        elif existing := others.filter(normalised_term=term).first():
            self.add_error("term", f"Already defined as “{existing}”.")
        # Chains such as a → b → c would make results depend on lookup order.
        elif existing := others.filter(normalised_term=canonical).first():
            self.add_error("canonical", f"Use “{existing.canonical}”, its own standard term.")
        elif existing := others.filter(normalised_canonical=term).first():
            self.add_error("term", f"This is already the standard term in “{existing}”.")
        return data
