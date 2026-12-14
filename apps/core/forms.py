from django import forms
from django.db.models import Q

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


class ActiveChoicesMixin:
    """Offer only active records in dropdowns, plus whatever is already selected."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            queryset = getattr(field, "queryset", None)
            if queryset is None or not hasattr(queryset.model, "is_active"):
                continue
            current = self.initial.get(name) or []
            if not isinstance(current, list | tuple):
                current = [current]
            chosen = [getattr(item, "pk", item) for item in current]
            field.queryset = queryset.filter(Q(is_active=True) | Q(pk__in=chosen))


class AliasFormMixin:
    """Adds the "Other names" box. Subclasses set `alias_model` and `alias_owner`.

    A name may point to only one record, whether it is that record's own name or an alias.
    """

    alias_model = None
    alias_owner = ""  # the foreign key on alias_model

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["aliases"] = "\n".join(a.name for a in self.instance.aliases.all())

    def _other_aliases(self):
        return self.alias_model.objects.exclude(**{self.alias_owner: self.instance.pk})

    def clean_name(self):
        name = super().clean_name()
        if alias := self._other_aliases().filter(normalised_name=normalise(name)).first():
            owner = getattr(alias, self.alias_owner)
            raise forms.ValidationError(f"This is already another name for “{owner}”.")
        return name

    def clean_aliases(self):
        """Return the cleaned names, one per line, without repeats."""
        names = {}
        for line in self.cleaned_data["aliases"].splitlines():
            if key := normalise(line):
                names.setdefault(key, line.strip())
        if too_long := next((n for n in names.values() if len(n) > 120), None):
            raise forms.ValidationError(f"“{too_long[:40]}…” is longer than 120 characters.")
        if not names:
            return ""
        if alias := self._other_aliases().filter(normalised_name__in=names).first():
            owner = getattr(alias, self.alias_owner)
            raise forms.ValidationError(f"“{alias}” is already used by “{owner}”.")
        others = self._meta.model.objects.exclude(pk=self.instance.pk)
        if other := others.filter(normalised_name__in=names).first():
            kind = other._meta.verbose_name
            raise forms.ValidationError(f"“{other}” is already a {kind}.")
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
            alias = existing.get(key) or self.alias_model(**{self.alias_owner: self.instance})
            if alias.name != name:
                alias.name = name
                alias.save()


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
