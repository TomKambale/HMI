import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.urls import reverse

from apps.core.models import AppendOnlyError, AuditLog
from apps.taxonomy.models import Category, Tag
from services import audit
from tests.factories import LicenceFactory


def test_dashboard_counts_come_from_the_database(client_for, viewer):
    client = client_for(viewer)

    def figures():
        return {s["label"]: s["value"] for s in client.get("/").context["stats"]}

    before = figures()
    assert before["Categories"] == Category.objects.count()
    Tag.objects.create(name="Amber")
    LicenceFactory()
    after = figures()
    assert after["Tags"] == before["Tags"] + 1
    assert after["Licences"] == before["Licences"] + 1


def test_dashboard_shows_activity_to_admins_only(client_for, admin, viewer):
    audit.record(admin, audit.Action.CREATE, Tag.objects.create(name="Amber"))
    assert "Recent activity" in client_for(admin).get("/").text
    assert "Recent activity" not in client_for(viewer).get("/").text


def test_audit_records_cannot_be_changed_or_deleted(admin):
    entry = audit.record(admin, audit.Action.CREATE, Tag.objects.create(name="Amber"))
    entry.actor_name = "someone else"
    for attempt in (
        entry.save,
        entry.delete,
        AuditLog.objects.all().delete,
        lambda: AuditLog.objects.update(actor_name="x"),
    ):
        with pytest.raises(AppendOnlyError):
            attempt()
    assert AuditLog.objects.get().actor_name == "ada"


def test_audit_page_lists_changes(client_for, admin):
    client = client_for(admin)
    client.post(reverse("taxonomy:tag_create"), {"name": "Amber"})
    assert "Amber" in client.get(reverse("core:audit_list")).text


def test_content_security_policy_blocks_inline_and_external_code(client_for, viewer):
    response = client_for(viewer).get("/")
    policy = response["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "unsafe" not in policy
    # The policy would silently break these, so make sure none creep in.
    for forbidden in (" style=", "<style", " onclick=", "https://cdn"):
        assert forbidden not in response.text


def test_unknown_page_uses_the_friendly_404(client_for, viewer):
    response = client_for(viewer).get("/nope/")
    assert response.status_code == 404
    assert "Page not found" in response.text


def test_production_settings_pass_the_deployment_check():
    environment = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.production",
        "DEBUG": "True",  # must be ignored
        "SECRET_KEY": "x7Qm2vR9pL4tW8sK1nB6yH3dF5gJ0cZaEuXoTiPrMwVb-_YqNkSlDhGf",
        "ALLOWED_HOSTS": "icons.example.com",
    }
    code = (
        "import django; django.setup(); from django.conf import settings; "
        "from django.core.management import call_command; assert settings.DEBUG is False; "
        "call_command('check', deploy=True, fail_level='ERROR')"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        cwd=settings.BASE_DIR,
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
