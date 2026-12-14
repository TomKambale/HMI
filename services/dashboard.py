"""Live figures for the dashboard. Later phases add assets, projects and packages."""

from apps.core.models import AuditLog
from apps.licensing.models import AssetSource, Licence
from apps.taxonomy.models import Category, Tag, TermSynonym, VehicleType


def summary(user):
    stats = [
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
    if user.has_perm("licensing.view_licence"):
        context["unverified_licences"] = Licence.objects.exclude(
            verification_status=Licence.Verification.VERIFIED
        ).order_by("name", "version")[:5]
    if user.has_perm("core.view_auditlog"):
        context["recent_activity"] = AuditLog.objects.select_related("content_type")[:8]
    return context
