"""The three roles and exactly what each may do.

This file is the source of truth: permissions are re-applied after every migration,
so change them here rather than in the database.
"""

from django.apps import apps
from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission

ADMIN, EDITOR, VIEWER = "admin", "editor", "viewer"
ROLE_CHOICES = [
    (VIEWER, "Viewer: read and export"),
    (EDITOR, "Editor: upload and review"),
    (ADMIN, "Admin: full control"),
]

_TAXONOMY = ["category", "vehicletype", "tag", "termsynonym"]
_LICENSING = ["licence", "assetsource"]


def _perms(app, models, *actions):
    return {f"{app}.{action}_{model}" for model in models for action in actions}


# Admins get every permission in every project app, so new modules are covered automatically.
EVERYTHING = "everything"

_LIBRARY = ["iconconcept", "assetvariant", "asset", "importjob"]

_REQUIREMENTS = ["projectrequirement", "requirementimport"]

_VIEWER = (
    _perms("taxonomy", _TAXONOMY, "view")
    | _perms("licensing", [*_LICENSING, "assetlicence"], "view")
    | _perms("assets", [*_LIBRARY, "importitem", "approvalrecord"], "view")
    | _perms("references", ["oemreference"], "view")
    | _perms("projects", ["project"], "view")
    | _perms("requirements", _REQUIREMENTS, "view")
)
_EDITOR = (
    _VIEWER
    | _perms("licensing", _LICENSING, "add", "change")
    | _perms("assets", _LIBRARY, "add", "change")
    | _perms("references", ["oemreference"], "add", "change")
    | _perms("projects", ["project"], "add", "change")
    | _perms("requirements", _REQUIREMENTS, "add", "change")
    | {"assets.review_asset"}
)
ROLE_PERMISSIONS = {VIEWER: _VIEWER, EDITOR: _EDITOR, ADMIN: EVERYTHING}


def sync_roles(using="default"):
    """Create the role groups and set their permissions."""
    project_apps = [config for config in apps.get_app_configs() if config.name.startswith("apps.")]
    for config in project_apps:
        create_permissions(config, verbosity=0, using=using)
    available = {
        f"{p.content_type.app_label}.{p.codename}": p
        for p in Permission.objects.using(using)
        .filter(content_type__app_label__in=[c.label for c in project_apps])
        .select_related("content_type")
    }
    for role, names in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.using(using).get_or_create(name=role)
        if names == EVERYTHING:
            names = available
        group.permissions.set([available[name] for name in names])


def set_role(user, role):
    """Give a user exactly one role, leaving any unrelated groups alone."""
    if role not in ROLE_PERMISSIONS:
        raise ValueError(f"Unknown role: {role}")
    user.groups.remove(*Group.objects.filter(name__in=ROLE_PERMISSIONS).exclude(name=role))
    user.groups.add(Group.objects.get(name=role))
