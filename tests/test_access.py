"""Who can reach what."""

import pytest
from django.apps import apps
from django.contrib.auth.models import Group
from django.urls import URLPattern, get_resolver, reverse

from apps.accounts.models import User
from apps.core.views import RecordListView
from apps.licensing.models import AssetSource
from apps.taxonomy.models import Category, Tag, TermSynonym, VehicleType
from services.roles import ROLE_PERMISSIONS
from tests.factories import PASSWORD, LicenceFactory, UserFactory

PUBLIC = {"accounts:login"}


def all_url_names():
    for namespace, (_, resolver) in get_resolver().namespace_dict.items():
        for pattern in resolver.url_patterns:
            assert isinstance(pattern, URLPattern)
            yield f"{namespace}:{pattern.name}", "<int:pk>" in str(pattern.pattern)


@pytest.mark.parametrize(("name", "needs_pk"), list(all_url_names()))
def test_every_page_needs_a_login(client, db, name, needs_pk):
    if name in PUBLIC:
        pytest.skip("public page")
    response = client.get(reverse(name, args=[1] if needs_pk else []))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


@pytest.fixture
def pk_for(db, admin):
    """A real record for each URL that needs one, so 404s can't hide a missing check."""
    target = UserFactory()
    licence = LicenceFactory()
    source = AssetSource.objects.create(name="Test source")
    return {
        "category": Category.objects.first().pk,
        "vehicletype": VehicleType.objects.first().pk,
        "tag": Tag.objects.create(name="Test tag").pk,
        "termsynonym": TermSynonym.objects.first().pk,
        "licence": licence.pk,
        "source": source.pk,
        "user": target.pk,
    }


TAXONOMY_WRITE = [
    f"taxonomy:{stem}_{action}"
    for stem in ("category", "vehicletype", "tag", "termsynonym")
    for action in ("create", "update", "delete", "import", "template")
]
TAXONOMY_READ = [
    f"taxonomy:{stem}_{action}"
    for stem in ("category", "vehicletype", "tag", "termsynonym")
    for action in ("list", "export")
]
LICENSING_READ = ["licensing:licence_list", "licensing:licence_detail", "licensing:source_list"]
LICENSING_EDIT = [f"licensing:{s}_{a}" for s in ("licence", "source") for a in ("create", "update")]
LICENSING_DELETE = ["licensing:licence_delete", "licensing:source_delete"]
ADMIN_ONLY = [
    "accounts:user_list",
    "accounts:user_create",
    "accounts:user_update",
    "accounts:user_password",
    "accounts:user_delete",
    "core:audit_list",
]


def status(client, name, pk_for):
    stem, _, action = name.split(":")[1].partition("_")
    needs_pk = action in {"update", "delete", "detail", "password"}
    return client.get(reverse(name, args=[pk_for[stem]] if needs_pk else [])).status_code


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        ("viewer", TAXONOMY_READ + LICENSING_READ),
        ("editor", TAXONOMY_READ + LICENSING_READ + LICENSING_EDIT),
        (
            "admin",
            TAXONOMY_READ
            + TAXONOMY_WRITE
            + LICENSING_READ
            + LICENSING_EDIT
            + LICENSING_DELETE
            + ADMIN_ONLY,
        ),
    ],
)
def test_role_matrix(client_for, pk_for, role, allowed):
    client = client_for(UserFactory(role=role))
    pages = (
        TAXONOMY_READ
        + TAXONOMY_WRITE
        + LICENSING_READ
        + LICENSING_EDIT
        + LICENSING_DELETE
        + ADMIN_ONLY
    )
    actual = {name: status(client, name, pk_for) for name in pages}
    assert actual == {name: 200 if name in allowed else 403 for name in pages}


def test_read_only_post_is_refused(client_for, viewer):
    response = client_for(viewer).post(reverse("taxonomy:tag_create"), {"name": "Sneaky"})
    assert response.status_code == 403
    assert not Tag.objects.exists()


def test_account_without_a_role_sees_no_data(client_for, db):
    client = client_for(UserFactory())
    assert client.get(reverse("taxonomy:category_list")).status_code == 403
    assert "no role yet" in client.get("/").text


def group_permissions(role):
    permissions = Group.objects.get(name=role).permissions.select_related("content_type")
    return {f"{p.content_type.app_label}.{p.codename}" for p in permissions}


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_role_groups_hold_exactly_the_declared_permissions(db, role):
    assert group_permissions(role) == ROLE_PERMISSIONS[role]


def test_admins_get_every_permission_in_every_project_app(db):
    """Reads the models themselves, so a module added later is covered without editing this."""
    expected = {
        f"{model._meta.app_label}.{codename}"
        for config in apps.get_app_configs()
        if config.name.startswith("apps.")
        for model in config.get_models()
        for codename, _ in [
            *((f"{a}_{model._meta.model_name}", "") for a in model._meta.default_permissions),
            *model._meta.permissions,
        ]
    }
    assert group_permissions("admin") == expected


def test_every_table_has_search_and_filters():
    """A standing requirement: fails if a later phase adds a table without them."""

    def subclasses(cls):
        for sub in cls.__subclasses__():
            yield sub
            yield from subclasses(sub)

    assert get_resolver().url_patterns  # loads every views module
    tables = list(subclasses(RecordListView))
    assert len(tables) >= 8
    for table in tables:
        assert table.search_fields, table
        assert table.filter_class and table.filter_class.base_fields, table


def test_navigation_hides_pages_the_user_cannot_open(client_for, viewer, admin):
    users_url = reverse("accounts:user_list")
    assert users_url not in client_for(viewer).get("/").text
    assert users_url in client_for(admin).get("/").text


def test_login_and_logout(client, viewer):
    login = reverse("accounts:login")
    assert client.post(login, {"username": "vera", "password": "wrong"}).status_code == 200
    response = client.post(login, {"username": "vera", "password": PASSWORD})
    assert response["Location"] == reverse("core:dashboard")
    client.post(reverse("accounts:logout"))
    assert client.get("/").status_code == 302


def test_login_ignores_redirects_to_other_sites(client, viewer):
    response = client.post(
        reverse("accounts:login"),
        {"username": "vera", "password": PASSWORD, "next": "https://evil.example/"},
    )
    assert response["Location"] == reverse("core:dashboard")


def test_inactive_user_cannot_log_in(client, db):
    UserFactory(username="gone", is_active=False)
    client.post(reverse("accounts:login"), {"username": "gone", "password": PASSWORD})
    assert client.get("/").status_code == 302


def test_expired_session_redirects_the_whole_page_for_htmx(client, db):
    response = client.get(reverse("taxonomy:tag_list"), headers={"HX-Request": "true"})
    assert response.status_code == 204
    assert response["HX-Redirect"] == reverse("accounts:login")


def test_csrf_is_enforced(admin):
    from django.test import Client

    client = Client(enforce_csrf_checks=True)
    client.force_login(admin)
    assert client.post(reverse("taxonomy:tag_create"), {"name": "x"}).status_code == 403


def test_superuser_counts_as_admin(db):
    assert User(is_superuser=True).role == "admin"
