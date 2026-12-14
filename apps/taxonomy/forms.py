from django import forms

from apps.core.forms import BootstrapFormMixin, NamedModelForm
from apps.core.text import normalise

from .models import Category, CategoryAlias, Tag, TermSynonym, VehicleType


class CategoryForm(NamedModelForm):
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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["aliases"] = "\n".join(a.name for a in self.instance.aliases.all())

    def clean_name(self):
        name = super().clean_name()
        taken = CategoryAlias.objects.filter(normalised_name=normalise(name))
        if alias := taken.exclude(category=self.instance.pk).select_related("category").first():
            raise forms.ValidationError(f"This is already another name for “{alias.category}”.")
        return name

    def clean_aliases(self):
        """Return the cleaned names, one per line, without repeats."""
        names = {}
        for line in self.cleaned_data["aliases"].splitlines():
            if key := normalise(line):
                names.setdefault(key, line.strip())
        if too_long := next((n for n in names.values() if len(n) > 120), None):
            raise forms.ValidationError(f"“{too_long[:40]}…” is longer than 120 characters.")
        other_aliases = CategoryAlias.objects.exclude(category=self.instance.pk)
        if alias := other_aliases.filter(normalised_name__in=names).first():
            raise forms.ValidationError(f"“{alias}” is already used by “{alias.category}”.")
        others = Category.objects.exclude(pk=self.instance.pk)
        if category := others.filter(normalised_name__in=names).first():
            raise forms.ValidationError(f"“{category}” is already a category.")
        return "\n".join(names.values())

    def _save_m2m(self):
        super()._save_m2m()
        wanted = {normalise(n): n for n in self.cleaned_data["aliases"].splitlines()}
        wanted.pop(normalise(self.instance.name), None)
        existing = {a.normalised_name: a for a in self.instance.aliases.all()}
        for key, alias in existing.items():
            if key not in wanted:
                alias.delete()
        for key, name in wanted.items():
            alias = existing.get(key) or CategoryAlias(category=self.instance)
            if alias.name != name:
                alias.name = name
                alias.save()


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
