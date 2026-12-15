import io

import factory
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.core.models import AuditLog
from apps.licensing import imports
from apps.licensing.forms import AssetSourceForm, LicenceForm
from apps.licensing.models import AssetSource, Licence
from services import bulk_import, licensing
from tests.factories import LicenceFactory
from tests.test_bulk_import import excel

pytestmark = pytest.mark.django_db


def form_data(licence, **changes):
    return {**{name: getattr(licence, name) for name in LicenceForm.Meta.fields}, **changes}


def test_new_licence_starts_unknown_and_unverified(client_for, editor):
    unknown = dict.fromkeys(Licence.PERMISSION_FIELDS, "unknown")
    client_for(editor).post(reverse("licensing:licence_create"), {"name": "Mystery", **unknown})
    licence = Licence.objects.get()
    assert not licence.is_verified
    blank = Licence(name="x")
    assert {getattr(blank, name) for name in Licence.PERMISSION_FIELDS} == {"unknown"}


def test_no_licences_or_sources_are_invented():
    assert not Licence.objects.exists()
    assert not AssetSource.objects.exists()


def test_verify_records_who_and_when(client_for, admin):
    licence = LicenceFactory()
    client_for(admin).post(reverse("licensing:licence_verify", args=[licence.pk]))
    licence.refresh_from_db()
    assert licence.is_verified
    assert licence.verified_by == admin
    assert licence.verified_at is not None
    assert AuditLog.objects.get().action == "verify"


@pytest.mark.parametrize("gap", [{"redistribution": "unknown"}, {"url": ""}])
def test_incomplete_licence_cannot_be_verified(admin, gap):
    licence = LicenceFactory(**gap)
    with pytest.raises(licensing.VerificationError):
        licensing.verify_licence(licence.pk, admin)


def test_supporting_documentation_can_replace_a_url(admin):
    licence = LicenceFactory(url="", documentation="Invoice 1042")
    assert licensing.verify_licence(licence.pk, admin).is_verified


def test_editor_cannot_verify(client_for, editor):
    licence = LicenceFactory()
    url = reverse("licensing:licence_verify", args=[licence.pk])
    assert client_for(editor).post(url).status_code == 403
    licence.refresh_from_db()
    assert not licence.is_verified


def test_verification_needs_a_post(client_for, admin):
    url = reverse("licensing:licence_verify", args=[LicenceFactory().pk])
    assert client_for(admin).get(url).status_code == 405


def test_editing_terms_removes_verification(client_for, admin, editor):
    licence = LicenceFactory()
    licensing.verify_licence(licence.pk, admin)
    url = reverse("licensing:licence_update", args=[licence.pk])
    client_for(editor).post(url, form_data(licence, redistribution="yes"))
    licence.refresh_from_db()
    assert licence.redistribution == "yes"
    assert not licence.is_verified
    assert licence.verified_by is None


def test_editing_notes_keeps_verification(client_for, admin, editor):
    licence = LicenceFactory()
    licensing.verify_licence(licence.pk, admin)
    url = reverse("licensing:licence_update", args=[licence.pk])
    client_for(editor).post(url, form_data(licence, notes="Checked with supplier"))
    licence.refresh_from_db()
    assert licence.notes == "Checked with supplier"
    assert licence.is_verified


def test_unverify(client_for, admin):
    licence = LicenceFactory()
    licensing.verify_licence(licence.pk, admin)
    client_for(admin).post(reverse("licensing:licence_unverify", args=[licence.pk]))
    licence.refresh_from_db()
    assert not licence.is_verified


def test_database_rejects_verification_without_a_person():
    with pytest.raises(IntegrityError):
        LicenceFactory(verification_status="verified", verified_at=timezone.now())


def test_duplicates_are_rejected_ignoring_case():
    licence = LicenceFactory(name="CC-BY", version="4.0")
    assert not LicenceForm(form_data(licence, name="cc-by")).is_valid()
    assert LicenceForm(form_data(licence, version="3.0")).is_valid()
    AssetSource.objects.create(name="Tabler Icons")
    assert not AssetSourceForm({"name": "tabler icons", "source_type": "open_source"}).is_valid()


def test_source_url_must_be_a_web_address():
    form = AssetSourceForm({"name": "Bad", "source_type": "unknown", "url": "javascript:alert(1)"})
    assert "url" in form.errors


# ---- Excel ----


def load(spec, *rows, actor, update_existing=True):
    parsed, _ = bulk_import.read_file(spec, excel(*rows))
    result = bulk_import.run(
        spec, parsed, actor, update_existing=update_existing, source="upload.xlsx"
    )
    return [(str(row.outcome), row.errors) for row in result.rows]


def test_licences_from_excel(editor):
    result = load(
        imports.LICENCES,
        ["License", "Version", "URL", "Commercial use", "Attribution", "Redistribution"],
        ["CC BY", "4.0", "https://example.com/by", "Yes", "yes", None],
        ["CC BY", "3.0", None, None, None, None],
        ["cc by", "4.0", None, "No", None, None],
        ["Odd", None, "not a link", "Maybe", None, None],
        actor=editor,
    )
    assert [outcome for outcome, _ in result] == ["created", "created", "error", "error"]
    assert result[2][1] == ["Same as row 2."]
    assert any("Yes, No" in error for error in result[3][1])
    licence = Licence.objects.get(version="4.0")
    assert (licence.commercial_use, licence.attribution_required) == ("yes", "yes")
    # Nothing is filled in that the file didn't say, and nothing arrives verified.
    assert (licence.redistribution, licence.modification) == ("unknown", "unknown")
    assert not Licence.objects.filter(verification_status="verified").exists()


def test_a_verification_column_is_ignored(editor):
    rows = excel(["Name", "Verified", "Verification status"], ["CC0", "Yes", "Verified"])
    _, ignored = bulk_import.read_file(imports.LICENCES, rows)
    assert ignored == ["Verified", "Verification status"]


def test_changing_terms_from_excel_removes_verification(admin):
    licence = LicenceFactory(name="Pack", version="1")
    licensing.verify_licence(licence.pk, admin)
    headings = ["Name", "Version", "Commercial use", "Notes"]
    load(imports.LICENCES, headings, ["Pack", "1", "Yes", "Only a note"], actor=admin)
    assert Licence.objects.get().is_verified
    load(imports.LICENCES, headings, ["Pack", "1", "No", None], actor=admin)
    licence = Licence.objects.get()
    assert (licence.commercial_use, licence.is_verified) == ("no", False)


def test_sources_from_excel(editor):
    result = load(
        imports.SOURCES,
        ["Source", "Type", "Author", "Website"],
        ["Pack", "Open source", "Someone", "https://example.com"],
        ["Other", "Stolen", None, None],
        actor=editor,
    )
    assert [outcome for outcome, _ in result] == ["created", "error"]
    source = AssetSource.objects.get()
    assert (source.source_type, source.author) == ("open_source", "Someone")


@pytest.mark.parametrize("stem", ["licence", "source"])
def test_exports_can_be_uploaded_unchanged(client_for, editor, stem):
    LicenceFactory.create_batch(2, name="Same name", version=factory.Iterator(["1.0", "2.0"]))
    AssetSource.objects.create(name="Pack", source_type="oem_reference")
    response = client_for(editor).get(reverse(f"licensing:{stem}_export"))
    spec = {"licence": imports.LICENCES, "source": imports.SOURCES}[stem]
    rows, ignored = bulk_import.read_file(spec, SimpleUploadedFile("x.xlsx", response.content))
    result = bulk_import.run(spec, rows, editor, update_existing=True, source="x.xlsx")
    assert ignored == []
    assert {row.outcome for row in result.rows} == {"unchanged"}


def test_template_cells_are_text_so_versions_keep_their_zeros():
    content = bulk_import.template_workbook(imports.LICENCES)
    sheet = load_workbook(io.BytesIO(content)).active
    assert sheet.column_dimensions["B"].number_format == "@"
