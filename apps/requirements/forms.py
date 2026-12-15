import string

from django import forms

from apps.core.forms import ActiveChoicesMixin, BootstrapFormMixin
from apps.core.text import normalise
from apps.taxonomy.models import Category, VehicleType
from services.requirements import tables

from .models import ProjectRequirement, RequirementImport


class RequirementForm(ActiveChoicesMixin, BootstrapFormMixin, forms.ModelForm):
    """`instance.project` must be set. Save through services.requirements.records."""

    class Meta:
        model = ProjectRequirement
        fields = [
            "identifier",
            "name",
            "category",
            "vehicle_type",
            "description",
            "notes",
            "is_checked",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, has_issues=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not has_issues:
            del self.fields["is_checked"]  # there is nothing to accept

    def clean_identifier(self):
        identifier = self.cleaned_data["identifier"].strip()
        key = normalise(identifier)
        if identifier and not key:
            raise forms.ValidationError("Use at least one letter or number.")
        others = self.instance.project.requirements.exclude(pk=self.instance.pk)
        if key and (other := others.filter(normalised_identifier=key).first()):
            raise forms.ValidationError(f"“{other.name}” already has this ID.")
        return identifier

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not normalise(name):
            raise forms.ValidationError("Use at least one letter or number.")
        return name


class BulkRequirementForm(ActiveChoicesMixin, BootstrapFormMixin, forms.Form):
    category = forms.ModelChoiceField(
        Category.objects.all(), required=False, empty_label="Leave as it is"
    )
    vehicle_type = forms.ModelChoiceField(
        VehicleType.objects.all(), required=False, empty_label="Leave as it is"
    )


class UploadForm(BootstrapFormMixin, forms.Form):
    file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": ".xlsx,.csv,.json,.txt"}),
        help_text=f"Excel (.xlsx, first sheet), CSV, JSON or text. Up to {tables.MAX_ROWS:,} rows.",
    )
    pasted = forms.CharField(
        label="Or paste a list",
        required=False,
        max_length=1_000_000,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="One icon name per line, or cells copied from a spreadsheet.",
    )

    def clean(self):
        data = super().clean()
        if not self.errors and bool(data.get("file")) == bool(data.get("pasted", "").strip()):
            raise forms.ValidationError("Choose a file or paste a list, one of the two.")
        return data


NOT_LISTED = "Not in this list"


class ColumnsForm(BootstrapFormMixin, forms.Form):
    """How to read an uploaded list."""

    def __init__(self, *args, upload, **kwargs):
        self.upload = upload
        initial = {
            "heading_row": "" if upload.heading_row is None else upload.heading_row,
            "update_existing": upload.update_existing,
            **{f"column_{name}": position for name, position in upload.columns.items()},
        }
        super().__init__(*args, initial=initial, **kwargs)
        rows = upload.table[: tables.HEADING_SEARCH]
        if upload.file_format == RequirementImport.Format.JSON:
            heading_rows = [(0, "The field names in the file")]
        else:
            heading_rows = [
                ("", "The list has no headings"),
                *((i, f"Row {row[0]}: {_short(row[1])}") for i, row in enumerate(rows)),
            ]
        self.fields["heading_row"] = forms.ChoiceField(
            label="Headings are in", required=False, choices=heading_rows
        )
        columns = [("", NOT_LISTED), *enumerate(self._column_labels())]
        for field in tables.FIELDS:
            self.fields[f"column_{field.name}"] = forms.ChoiceField(
                label=field.heading,
                required=False,
                choices=columns if not field.required else [("", "Choose a column"), *columns[1:]],
            )
        self.fields["update_existing"] = forms.BooleanField(
            label="Update requirements that are already in the project",
            required=False,
            help_text="Otherwise they are left as they are. Empty cells never erase anything.",
        )
        for name, field in self.fields.items():
            css = "form-check-input" if name == "update_existing" else "form-select form-select-sm"
            field.widget.attrs["class"] = css

    def _column_labels(self):
        table, heading_row = self.upload.table, self.upload.heading_row
        for position in range(tables.width(table)):
            values = [values[position] if position < len(values) else "" for _, values in table]
            letter = _letters(position)
            if heading_row is not None and values[heading_row]:
                yield f"{letter}: {values[heading_row][:60]}"
            else:
                start = 0 if heading_row is None else heading_row + 1
                example = next((value for value in values[start:] if value), "empty")
                yield f"{letter}, such as “{example[:40]}”"

    def clean(self):
        data = super().clean()
        used = {}
        for field in tables.FIELDS:
            position = data.get(f"column_{field.name}")
            if position and position in used:
                self.add_error(
                    f"column_{field.name}", f"This column is already used for {used[position]}."
                )
            elif position:
                used[position] = field.heading
        return data

    @property
    def settings(self):
        data = self.cleaned_data
        heading_row = data["heading_row"]
        return {
            "heading_row": int(heading_row) if heading_row else None,
            "columns": {
                field.name: int(position)
                for field in tables.FIELDS
                if (position := data.get(f"column_{field.name}"))
            },
            "update_existing": data["update_existing"],
        }


def _short(values):
    return " | ".join(value for value in values if value)[:80]


def _letters(position):
    """Column letters as a spreadsheet shows them. 50 columns need two at most."""
    first, second = divmod(position, 26)
    return (string.ascii_uppercase[first - 1] if first else "") + string.ascii_uppercase[second]
