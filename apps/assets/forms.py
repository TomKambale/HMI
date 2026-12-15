from django import forms

from apps.core.forms import ActiveChoicesMixin, AliasFormMixin, BootstrapFormMixin, NamedModelForm
from apps.core.text import normalise
from apps.licensing.models import AssetSource, Licence
from apps.taxonomy.models import Category, Tag, VehicleType
from services import families

from .models import Asset, AssetVariant, ConceptAlias, IconConcept, ImportJob

HOLD_CTRL = "Hold Ctrl (or Cmd) to choose several."


def _rows(**heights):
    return {name: forms.Textarea(attrs={"rows": rows}) for name, rows in heights.items()}


class ConceptForm(ActiveChoicesMixin, AliasFormMixin, NamedModelForm):
    alias_model = ConceptAlias
    alias_owner = "concept"

    aliases = forms.CharField(
        label="Other names",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="One per line. Only names that always mean exactly this.",
    )

    class Meta:
        model = IconConcept
        fields = [
            "name",
            "category",
            "function",
            "description",
            "aliases",
            "vehicle_types",
            "tags",
            "is_active",
        ]
        widgets = _rows(description=3)


class VariantForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = AssetVariant
        fields = ["concept", "name", "description"]
        widgets = _rows(description=3)

    def clean(self):
        data = super().clean()
        key = normalise(data.get("name", ""))
        if data.get("name") and not key:
            self.add_error("name", "Use at least one letter or number.")
        elif key and data.get("concept"):
            others = data["concept"].variants.exclude(pk=self.instance.pk)
            if others.filter(normalised_name=key).exists():
                self.add_error("name", "This concept already has a design with that name.")
        return data


class AssetForm(ActiveChoicesMixin, BootstrapFormMixin, forms.ModelForm):
    """What people can say about an asset. Facts about the file itself aren't editable.

    Save through services.assets.save_asset, which handles the concept and licence.
    """

    concept = forms.ModelChoiceField(
        IconConcept.objects.all(), required=False, empty_label="Not decided yet"
    )
    design = forms.CharField(
        max_length=120, required=False, help_text="Such as Line, Solid or Colour."
    )
    licence = forms.ModelChoiceField(
        Licence.objects.all(), required=False, empty_label="Not recorded"
    )
    evidence = forms.CharField(
        label="Licence evidence",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="How you know the licence covers this icon, if the source doesn't show it.",
    )
    field_order = [
        "name",
        "concept",
        "design",
        "vehicle_types",
        "tags",
        "source",
        "licence",
        "evidence",
    ]

    class Meta:
        model = Asset
        fields = ["name", "vehicle_types", "tags", "source", "description", "notes"]
        widgets = _rows(description=2, notes=2)

    def __init__(self, *args, instance, initial=None, **kwargs):
        link = instance.licence_link
        variant = instance.variant
        current = {
            "concept": variant.concept_id if variant else None,
            "design": families.design_of(instance),
            "licence": link.licence_id if link else None,
            "evidence": link.evidence if link else "",
        }
        super().__init__(*args, instance=instance, initial={**current, **(initial or {})}, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not normalise(name):
            raise forms.ValidationError("Use at least one letter or number.")
        return name


class BulkEditForm(ActiveChoicesMixin, BootstrapFormMixin, forms.Form):
    """Empty fields leave the selected assets as they are."""

    concept = forms.ModelChoiceField(
        IconConcept.objects.all(), required=False, empty_label="Leave as it is"
    )
    design = forms.CharField(
        max_length=120,
        required=False,
        help_text="Used only with a concept. Leave empty to keep each file's own, such as Line.",
    )
    source = forms.ModelChoiceField(
        AssetSource.objects.all(), required=False, empty_label="Leave as it is"
    )
    licence = forms.ModelChoiceField(
        Licence.objects.all(),
        required=False,
        empty_label="Leave as it is",
        help_text="A changed licence has to be verified again.",
    )
    vehicle_types = forms.ModelMultipleChoiceField(
        VehicleType.objects.all(), label="Add vehicle types", required=False, help_text=HOLD_CTRL
    )
    tags = forms.ModelMultipleChoiceField(
        Tag.objects.all(), label="Add tags", required=False, help_text=HOLD_CTRL
    )


class NameConceptsForm(ActiveChoicesMixin, BootstrapFormMixin, forms.Form):
    category = forms.ModelChoiceField(
        Category.objects.all(), help_text="For any concepts that have to be created."
    )
    approve = forms.BooleanField(
        label="Approve them too",
        required=False,
        help_text="Only if you have looked at them. Rejected icons stay rejected.",
    )


class RejectForm(BootstrapFormMixin, forms.Form):
    comment = forms.CharField(label="Reason", max_length=500, required=False)


class ImportJobForm(ActiveChoicesMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ImportJob
        fields = ["source", "licence", "vehicle_types", "tags", "label"]
        help_texts = {"vehicle_types": HOLD_CTRL, "tags": HOLD_CTRL}
