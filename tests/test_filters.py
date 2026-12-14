from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditLog
from apps.licensing.models import AssetSource
from apps.taxonomy.models import Tag, TermSynonym, VehicleType
from services import audit
from tests.factories import LicenceFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def rows(client_for, admin):
    """rows(url_name, **query) returns the names the table shows."""
    client = client_for(admin)

    def fetch(url_name, **query):
        response = client.get(reverse(url_name), query)
        assert response.status_code == 200
        return {str(obj) for obj in response.context["object_list"]}

    return fetch


def test_status_filter(rows):
    Tag.objects.create(name="On")
    Tag.objects.create(name="Off", is_active=False)
    assert rows("taxonomy:tag_list") == {"On", "Off"}
    assert rows("taxonomy:tag_list", status="active") == {"On"}
    assert rows("taxonomy:tag_list", status="inactive") == {"Off"}


def test_search_and_filter_combine(rows):
    Tag.objects.create(name="Red on")
    Tag.objects.create(name="Red off", is_active=False)
    Tag.objects.create(name="Blue off", is_active=False)
    assert rows("taxonomy:tag_list", q="red", status="inactive") == {"Red off"}


def test_category_other_names_filter(rows):
    assert rows("taxonomy:category_list", other_names="no") == {"Vehicle information"}
    assert len(rows("taxonomy:category_list", other_names="yes")) == 19


def test_vehicle_type_parent_filter(rows):
    parent = VehicleType.objects.get(name="Powersports")
    expected = {"ATV", "Side-by-side", "Snowmobile", "Personal watercraft"}
    assert rows("taxonomy:vehicletype_list", parent=parent.pk) == expected


def test_synonym_kind_filter(rows):
    expected = {str(s) for s in TermSynonym.objects.filter(kind="abbreviation")}
    assert rows("taxonomy:termsynonym_list", kind="abbreviation") == expected


def test_licence_and_source_filters(rows):
    LicenceFactory(name="Open", redistribution="yes")
    LicenceFactory(name="Closed", redistribution="no")
    assert rows("licensing:licence_list", redistribution="yes") == {"Open"}
    assert rows("licensing:licence_list", verification_status="verified") == set()
    AssetSource.objects.create(name="Mine", source_type="original")
    AssetSource.objects.create(name="Found")
    assert rows("licensing:source_list", source_type="original") == {"Mine"}


def test_user_filters(rows, editor):
    UserFactory(username="root", is_superuser=True)
    UserFactory(username="nobody")
    UserFactory(username="gone", role="viewer", is_active=False)
    assert rows("accounts:user_list", role="admin") == {"ada", "root"}
    assert rows("accounts:user_list", role="editor") == {"eddie"}
    assert rows("accounts:user_list", role="none") == {"nobody"}
    assert rows("accounts:user_list", status="inactive") == {"gone"}


def test_audit_filters(client_for, admin, editor):
    tag = Tag.objects.create(name="Amber")
    audit.record(admin, audit.Action.CREATE, tag)
    audit.record(editor, audit.Action.UPDATE, LicenceFactory())
    client = client_for(admin)

    def count(**query):
        return len(client.get(reverse("core:audit_list"), query).context["object_list"])

    tag_type = AuditLog.objects.get(action="create").content_type_id
    today = timezone.localdate()
    assert count() == 2
    assert count(action="create") == 1
    assert count(actor_name="eddie") == 1
    assert count(record_type=tag_type) == 1
    assert count(since=today, until=today) == 2
    assert count(since=today + timedelta(days=1)) == 0


def test_bad_filter_value_is_reported_not_crashed(client_for, admin):
    response = client_for(admin).get(reverse("core:audit_list"), {"since": "nonsense"})
    assert response.status_code == 200
    assert "Enter a valid date" in response.text


def test_pages_keep_the_filters(client_for, admin):
    for number in range(30):
        Tag.objects.create(name=f"Tag {number}")
    text = client_for(admin).get(reverse("taxonomy:tag_list"), {"status": "active"}).text
    assert "?status=active&amp;page=2" in text
