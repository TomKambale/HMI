"""Live figures for the dashboard. Later phases add matching results and packages."""

from django.db.models import Count

from apps.assets.models import Asset, IconConcept, ImportJob
from apps.core.models import AuditLog
from apps.licensing.models import AssetSource, Licence
from apps.projects.models import Project
from apps.requirements.models import ProjectRequirement, RequirementImport
from apps.taxonomy.models import Category, Tag, TermSynonym, VehicleType

from . import families, licensing


def summary(user):
    stats = [
        ("Projects", "kanban", "projects:project_list", Project.objects.filter(is_active=True)),
        ("Requirements", "list-check", "projects:project_list", ProjectRequirement.objects.all()),
        ("Assets", "images", "assets:asset_list", Asset.objects.all()),
        (
            "Concepts",
            "lightbulb",
            "assets:concept_list",
            IconConcept.objects.filter(is_active=True),
        ),
        ("Categories", "folder", "taxonomy:category_list", Category.objects.filter(is_active=True)),
        (
            "Vehicle types",
            "truck-front",
            "taxonomy:vehicletype_list",
            VehicleType.objects.filter(is_active=True),
        ),
        ("Tags", "tags", "taxonomy:tag_list", Tag.objects.filter(is_active=True)),
        (
            "Synonyms",
            "arrow-left-right",
            "taxonomy:termsynonym_list",
            TermSynonym.objects.filter(is_active=True),
        ),
        ("Licences", "patch-check", "licensing:licence_list", Licence.objects.all()),
        ("Sources", "box-seam", "licensing:source_list", AssetSource.objects.all()),
    ]
    visible = [
        {"label": label, "icon": icon, "url_name": url_name, "value": queryset.count()}
        for label, icon, url_name, queryset in stats
        if user.has_perm(f"{queryset.model._meta.app_label}.view_{queryset.model._meta.model_name}")
    ]
    context = {"stats": visible}
    if user.has_perm("projects.view_project"):
        context["recent_projects"] = (
            Project.objects.filter(is_active=True)
            .annotate(requirement_count=Count("requirements"))
            .order_by("-created_at", "-pk")[:5]
        )
    if user.has_perm("requirements.add_projectrequirement"):
        context["unsaved_lists"] = (
            RequirementImport.objects.filter(status=RequirementImport.Status.OPEN, created_by=user)
            .select_related("project")
            .defer("table", "problems")[:5]
        )
    if user.has_perm("assets.view_asset"):
        by_status = dict(Asset.objects.order_by().values_list("status").annotate(Count("pk")))
        context["asset_stats"] = [
            ("Icons awaiting review", families.count_waiting()[0], "status=pending&show=icons"),
            ("Approved files", by_status.get("approved", 0), "status=approved"),
            (
                "Licence not verified",
                Asset.objects.exclude(licensing.cleared_for(licensing.Use.INTERNAL)).count(),
                "licence_status=not_verified",
            ),
        ]
        context["recent_assets"] = Asset.objects.all()[:8]
    if user.has_perm("assets.view_importjob"):
        context["unfinished_imports"] = ImportJob.objects.filter(status="open")[:5]
    if user.has_perm("licensing.view_licence"):
        context["unverified_licences"] = Licence.objects.exclude(
            verification_status=Licence.Verification.VERIFIED
        ).order_by("name", "version")[:5]
    if user.has_perm("core.view_auditlog"):
        context["recent_activity"] = AuditLog.objects.select_related("content_type")[:8]
    return context
