import pytest
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditLog
from apps.licensing.forms import AssetSourceForm, LicenceForm
from apps.licensing.models import AssetSource, Licence
from services import licensing
from tests.factories import LicenceFactory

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
