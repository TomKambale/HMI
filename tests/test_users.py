import json

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.accounts.forms import UserUpdateForm
from apps.accounts.models import User
from apps.core.models import AuditLog
from services import audit, licensing, users
from tests.factories import PASSWORD, LicenceFactory, UserFactory


def test_admin_creates_a_user_with_a_role(client_for, admin):
    response = client_for(admin).post(
        reverse("accounts:user_create"),
        {"username": "nina", "password1": PASSWORD, "password2": PASSWORD, "role": "editor"},
    )
    assert response.status_code == 302
    assert User.objects.get(username="nina").role == "editor"
    entry = AuditLog.objects.get(object_repr="nina")
    assert entry.changes["Role"] == [None, "editor"]
    assert PASSWORD not in json.dumps(entry.changes)


def test_changing_role_replaces_the_old_one(client_for, admin, viewer):
    client_for(admin).post(
        reverse("accounts:user_update", args=[viewer.pk]), {"role": "editor", "is_active": "on"}
    )
    viewer = User.objects.get(pk=viewer.pk)
    assert [g.name for g in viewer.groups.all()] == ["editor"]
    assert AuditLog.objects.get().changes == {
        "Role": ["Viewer: read and export", "Editor: upload and review"]
    }


def test_admin_cannot_demote_or_deactivate_themselves(client_for, admin):
    client_for(admin).post(reverse("accounts:user_update", args=[admin.pk]), {"role": "viewer"})
    admin = User.objects.get(pk=admin.pk)
    assert admin.is_active
    assert admin.role == "admin"


def test_service_refuses_self_demotion_even_without_the_form_guard(admin, viewer):
    form = UserUpdateForm({"role": "viewer", "is_active": "on"}, instance=admin, actor=viewer)
    assert form.is_valid()
    with pytest.raises(PermissionDenied):
        users.update_user(form, admin)


@pytest.mark.parametrize("page", ["user_update", "user_password"])
def test_admin_cannot_touch_a_superuser(client_for, admin, page):
    root = UserFactory(is_superuser=True)
    url = reverse(f"accounts:{page}", args=[root.pk])
    assert client_for(admin).get(url).status_code == 403
    new = {"new_password1": "another-long-pass", "new_password2": "another-long-pass"}
    assert client_for(admin).post(url, new).status_code == 403
    root.refresh_from_db()
    assert root.check_password(PASSWORD)


def test_admin_sets_a_password_without_logging_it(client_for, admin, viewer):
    new = "a-brand-new-secret"
    client_for(admin).post(
        reverse("accounts:user_password", args=[viewer.pk]),
        {"new_password1": new, "new_password2": new},
    )
    viewer.refresh_from_db()
    assert viewer.check_password(new)
    entry = AuditLog.objects.get()
    assert (entry.action, entry.changes) == ("password", {})


def test_user_changes_own_password(client_for, viewer):
    new = "a-brand-new-secret"
    client_for(viewer).post(
        reverse("accounts:password_change"),
        {"old_password": PASSWORD, "new_password1": new, "new_password2": new},
    )
    viewer.refresh_from_db()
    assert viewer.check_password(new)


def test_admin_deletes_a_user_and_history_keeps_the_name(client_for, admin, viewer):
    audit.record(viewer, audit.Action.CREATE, admin)
    response = client_for(admin).post(reverse("accounts:user_delete", args=[viewer.pk]))
    assert response.status_code == 302
    assert not User.objects.filter(pk=viewer.pk).exists()
    entry = AuditLog.objects.get(action="create")
    assert (entry.actor, entry.actor_name) == (None, "vera")


def test_admin_cannot_delete_themselves_or_a_superuser(client_for, admin):
    root = UserFactory(is_superuser=True)
    for target in (admin, root):
        url = reverse("accounts:user_delete", args=[target.pk])
        assert client_for(admin).post(url).status_code == 403
        assert User.objects.filter(pk=target.pk).exists()


def test_user_who_verified_a_licence_is_not_deleted(client_for, admin):
    other = UserFactory(role="admin")
    licensing.verify_licence(LicenceFactory().pk, other)
    url = reverse("accounts:user_delete", args=[other.pk])
    assert "in use" in client_for(admin).post(url, follow=True).text
    assert User.objects.filter(pk=other.pk).exists()
