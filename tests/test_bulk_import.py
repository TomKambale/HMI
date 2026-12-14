import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from apps.core.models import AuditLog
from apps.taxonomy import imports
from apps.taxonomy.models import Category, Tag, TermSynonym, VehicleType
from services import bulk_import, spreadsheets
from services.bulk_import import Outcome

pytestmark = pytest.mark.django_db


def excel(*rows, name="upload.xlsx"):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile(name, buffer.getvalue())


@pytest.fixture
def load(admin):
    """load(spec, *rows) imports the rows for real and returns the result."""

    def run(spec, *rows, update_existing=False):
        parsed, _ = bulk_import.read_file(spec, excel(*rows))
        return bulk_import.run(
            spec, parsed, admin, update_existing=update_existing, source="upload.xlsx"
        )

    return run


def outcomes(result):
    return [row.outcome for row in result.rows]


# ---- each taxonomy ----


def test_categories(load):
    result = load(
        imports.CATEGORIES,
        ["Name", "Description", "Other names", "Sort order", "Active"],
        ["Cooling", "Coolant and fans", "Coolant; Radiator, Fan", 15, "Yes"],
        ["Audio", None, None, None, "no"],
    )
    assert outcomes(result) == [Outcome.CREATED, Outcome.CREATED]
    cooling = Category.objects.get(name="Cooling")
    assert [a.name for a in cooling.aliases.all()] == ["Coolant", "Fan", "Radiator"]
    assert (cooling.sort_order, cooling.is_active) == (15, True)
    audio = Category.objects.get(name="Audio")
    assert (audio.sort_order, audio.is_active) == (100, False)


def test_vehicle_types_may_list_the_child_first(load):
    result = load(
        imports.VEHICLE_TYPES,
        ["Name", "Part of"],
        ["Enduro", "Off-road"],
        ["Off-road", "Motorcycle"],
        ["Hovercraft", "Boats"],
    )
    assert outcomes(result) == [Outcome.CREATED, Outcome.CREATED, Outcome.ERROR]
    assert VehicleType.objects.get(name="Enduro").parent.parent.name == "Motorcycle"
    assert "Boats" in result.problems[0].errors[0]


def test_vehicle_types_that_contain_each_other_are_refused(load):
    result = load(imports.VEHICLE_TYPES, ["Name", "Part of"], ["A1", "B1"], ["B1", "A1"])
    assert Outcome.CREATED not in outcomes(result)
    assert not VehicleType.objects.filter(name__in=["A1", "B1"]).exists()


def test_tags_accept_a_single_column(load):
    load(imports.TAGS, ["Tag"], ["Outline"], ["Filled"])
    assert set(Tag.objects.values_list("name", flat=True)) == {"Outline", "Filled"}


def test_synonyms(load):
    result = load(
        imports.SYNONYMS,
        ["Term", "Standard term", "Kind"],
        ["CEL", "check engine light", "abbreviation"],
        ["spanner", "wrench", None],
        ["x", "y", "nonsense"],
        ["no meaning", None, None],
        ["t", "temp", None],  # "temp" already stands for "temperature"
    )
    assert outcomes(result)[:2] == [Outcome.CREATED, Outcome.CREATED]
    assert [row.number for row in result.problems] == [4, 5, 6]
    assert TermSynonym.objects.get(term="CEL").kind == "abbreviation"
    assert TermSynonym.objects.get(term="spanner").kind == "term"


# ---- existing records ----


def test_existing_records_are_left_alone_by_default(load):
    result = load(imports.CATEGORIES, ["Name", "Sort order"], ["FUEL system", 999])
    assert outcomes(result) == [Outcome.SKIPPED]
    assert Category.objects.get(slug="fuel-system").sort_order != 999


def test_update_changes_only_filled_cells(load):
    before = Category.objects.get(slug="fuel-system")
    result = load(
        imports.CATEGORIES,
        ["Name", "Description", "Other names", "Sort order"],
        ["Fuel system", "Tank and lines", None, None],
        update_existing=True,
    )
    assert outcomes(result) == [Outcome.UPDATED]
    after = Category.objects.get(slug="fuel-system")
    assert after.description == "Tank and lines"
    assert after.sort_order == before.sort_order
    assert [a.name for a in after.aliases.all()] == ["Fuel"]


@pytest.mark.parametrize(
    "spec", [imports.CATEGORIES, imports.VEHICLE_TYPES, imports.TAGS, imports.SYNONYMS]
)
def test_exported_file_can_be_uploaded_again_unchanged(admin, spec):
    Tag.objects.create(name="=1+1")
    content = bulk_import.export_workbook(spec, spec.model.objects.all())
    rows, ignored = bulk_import.read_file(spec, SimpleUploadedFile("export.xlsx", content))
    result = bulk_import.run(spec, rows, admin, update_existing=True, source="export.xlsx")
    assert ignored == []
    assert set(outcomes(result)) == {Outcome.UNCHANGED}
    assert len(result.rows) == spec.model.objects.count()
    assert not AuditLog.objects.exists()


# ---- file problems ----


def test_repeated_rows_are_reported(load):
    result = load(imports.TAGS, ["Name"], ["Outline"], ["OUT-LINE"], ["outline"])
    assert outcomes(result) == [Outcome.CREATED, Outcome.CREATED, Outcome.ERROR]
    assert result.problems[0].errors == ["Same as row 2."]


def test_blank_rows_and_unknown_columns():
    rows, ignored = bulk_import.read_file(
        imports.TAGS, excel([None], ["Name", "Colour"], [None, None], ["Outline", "red"])
    )
    assert ignored == ["Colour"]
    assert rows == [{"number": 4, "cells": {"name": "Outline"}}]


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (SimpleUploadedFile("a.xlsx", b"not a workbook"), "isn't an Excel"),
        (SimpleUploadedFile("a.xls", b"\xd0\xcf\x11\xe0 old format"), "Save As"),
        (excel(), "empty"),
        (excel(["Name"]), "no rows"),
        (excel(["Colour"], ["red"]), "Missing column: Name"),
        (excel(["Name", "Tag"], ["a", "b"]), "two columns"),
    ],
)
def test_unusable_files_get_a_clear_message(upload, message):
    with pytest.raises(spreadsheets.SpreadsheetError, match=message):
        bulk_import.read_file(imports.TAGS, upload)


def test_too_many_rows_are_refused_not_cut_off(monkeypatch):
    monkeypatch.setattr(bulk_import, "MAX_ROWS", 2)
    with pytest.raises(spreadsheets.SpreadsheetError, match="more than 2 rows"):
        bulk_import.read_file(imports.TAGS, excel(["Name"], ["a"], ["b"], ["c"]))


def test_zip_bomb_is_refused(monkeypatch):
    monkeypatch.setattr(spreadsheets, "MAX_UNPACKED_BYTES", 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", "0" * 5000)
    with pytest.raises(spreadsheets.SpreadsheetError, match="unpacked"):
        bulk_import.read_file(imports.TAGS, SimpleUploadedFile("a.xlsx", buffer.getvalue()))


def test_entity_expansion_is_refused():
    """The "billion laughs" attack inside an otherwise valid workbook."""
    source = zipfile.ZipFile(excel(["Name"], ["a"]))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "xl/worksheets/sheet1.xml":
                data = b'<!DOCTYPE x [<!ENTITY a "boom">]>' + data
            target.writestr(name, data)
    with pytest.raises(spreadsheets.SpreadsheetError, match="damaged"):
        bulk_import.read_file(imports.TAGS, SimpleUploadedFile("a.xlsx", buffer.getvalue()))


def test_exported_text_never_becomes_a_formula():
    Tag.objects.create(name='=HYPERLINK("http://evil.example")')
    content = bulk_import.export_workbook(imports.TAGS, Tag.objects.all())
    assert load_workbook(io.BytesIO(content)).active["A2"].data_type == "s"


# ---- pages ----


def post_file(client, *rows, **extra):
    return client.post(reverse("taxonomy:tag_import"), {"file": excel(*rows), **extra})


def test_preview_saves_nothing_and_confirm_saves(client_for, admin):
    client = client_for(admin)
    preview = post_file(client, ["Name"], ["Outline"], ["!!!"])
    assert "Check the upload" in preview.text
    assert not Tag.objects.exists()
    assert not AuditLog.objects.exists()
    token = {"token": preview.context["token"]}
    done = client.post(reverse("taxonomy:tag_import_confirm"), token, follow=True)
    assert "1 added, 0 updated" in done.text
    assert "left out: 3" in done.text
    assert Tag.objects.get().name == "Outline"
    assert AuditLog.objects.get().changes["Imported from"] == [None, "upload.xlsx"]
    again = client.post(reverse("taxonomy:tag_import_confirm"), token, follow=True)
    assert "expired" in again.text


def test_preview_cannot_be_confirmed_for_another_table(client_for, admin):
    client = client_for(admin)
    token = post_file(client, ["Name"], ["Outline"]).context["token"]
    client.post(reverse("taxonomy:category_import_confirm"), {"token": token})
    assert not Category.objects.filter(name="Outline").exists()


def test_bad_file_is_explained_on_the_form(client_for, admin):
    response = client_for(admin).post(
        reverse("taxonomy:tag_import"), {"file": SimpleUploadedFile("a.xlsx", b"nope")}
    )
    assert "an Excel .xlsx file" in response.text


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_only_admins_can_bulk_upload(client_for, request, role):
    client = client_for(request.getfixturevalue(role))
    assert post_file(client, ["Name"], ["Outline"]).status_code == 403
    assert client.post(reverse("taxonomy:tag_import_confirm")).status_code == 403
    assert "Bulk upload" not in client.get(reverse("taxonomy:tag_list")).text


def test_template_has_every_heading(client_for, admin):
    response = client_for(admin).get(reverse("taxonomy:category_template"))
    assert 'filename="categories-template.xlsx"' in response["Content-Disposition"]
    sheets = load_workbook(io.BytesIO(response.content)).worksheets
    headings = [cell.value for cell in sheets[0][1]]
    assert headings == ["Name", "Description", "Other names", "Sort order", "Active"]
    assert len(sheets) == 2


def test_export_matches_the_filtered_table(client_for, viewer):
    Tag.objects.create(name="On")
    Tag.objects.create(name="Off", is_active=False)
    response = client_for(viewer).get(reverse("taxonomy:tag_export"), {"status": "inactive"})
    sheet = load_workbook(io.BytesIO(response.content)).active
    assert [row for row in sheet.values] == [("Name", "Active"), ("Off", "No")]


def test_changes_are_escaped_and_keep_their_line_breaks(client_for, admin):
    rows = (["Name", "Other names"], ["Fuel system", "Fuel; <b>Petrol</b>"])
    response = client_for(admin).post(
        reverse("taxonomy:category_import"), {"file": excel(*rows), "update_existing": "on"}
    )
    assert "Fuel<br>&lt;b&gt;Petrol&lt;/b&gt;" in response.text
