"""Navigation shown to the signed-in user: only pages they are allowed to open."""

from dataclasses import dataclass

from django.urls import reverse


@dataclass(frozen=True)
class NavItem:
    label: str
    icon: str
    url_name: str
    permission: str | None = None


NAVIGATION = [
    (
        "",
        [
            NavItem("Dashboard", "speedometer2", "core:dashboard"),
            NavItem("Projects", "kanban", "projects:project_list", "projects.view_project"),
        ],
    ),
    (
        "Library",
        [
            NavItem("Assets", "images", "assets:asset_list", "assets.view_asset"),
            NavItem("Upload", "cloud-upload", "assets:upload", "assets.add_asset"),
            NavItem("Imports", "inboxes", "assets:importjob_list", "assets.view_importjob"),
            NavItem("Concepts", "lightbulb", "assets:concept_list", "assets.view_iconconcept"),
            NavItem("Designs", "palette", "assets:variant_list", "assets.view_assetvariant"),
            NavItem(
                "References",
                "journal-text",
                "references:reference_list",
                "references.view_oemreference",
            ),
        ],
    ),
    (
        "Taxonomy",
        [
            NavItem("Categories", "folder", "taxonomy:category_list", "taxonomy.view_category"),
            NavItem(
                "Vehicle types",
                "truck-front",
                "taxonomy:vehicletype_list",
                "taxonomy.view_vehicletype",
            ),
            NavItem("Tags", "tags", "taxonomy:tag_list", "taxonomy.view_tag"),
            NavItem(
                "Synonyms",
                "arrow-left-right",
                "taxonomy:termsynonym_list",
                "taxonomy.view_termsynonym",
            ),
        ],
    ),
    (
        "Licensing",
        [
            NavItem("Licences", "patch-check", "licensing:licence_list", "licensing.view_licence"),
            NavItem("Sources", "box-seam", "licensing:source_list", "licensing.view_assetsource"),
        ],
    ),
    (
        "Administration",
        [
            NavItem("Users", "people", "accounts:user_list", "accounts.view_user"),
            NavItem("Audit log", "clock-history", "core:audit_list", "core.view_auditlog"),
        ],
    ),
]


def navigation(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    sections = []
    for heading, items in NAVIGATION:
        visible = [
            {
                "label": i.label,
                "icon": i.icon,
                "url": (url := reverse(i.url_name)),
                "active": request.path == url or (url != "/" and request.path.startswith(url)),
            }
            for i in items
            if i.permission is None or user.has_perm(i.permission)
        ]
        if visible:
            sections.append({"heading": heading, "items": visible})
    return {"navigation": sections}
