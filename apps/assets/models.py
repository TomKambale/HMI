"""The icon library.

IconConcept   what a symbol means, such as "ABS warning"
AssetVariant  one design of that symbol, such as "Outline"
Asset         one uploaded file. It has no variant until somebody says what it shows.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from apps.core.models import AppendOnlyQuerySet, NamedModel, TimeStampedModel
from apps.core.text import normalise


class IconConcept(NamedModel):
    description = models.TextField(blank=True)
    function = models.CharField(
        max_length=255, blank=True, help_text="What it tells the driver or rider."
    )
    category = models.ForeignKey(
        "taxonomy.Category", on_delete=models.PROTECT, related_name="concepts"
    )
    vehicle_types = models.ManyToManyField(
        "taxonomy.VehicleType",
        blank=True,
        related_name="concepts",
        help_text="Leave empty if it applies to any vehicle.",
    )
    tags = models.ManyToManyField("taxonomy.Tag", blank=True, related_name="concepts")

    class Meta:
        ordering = ["name"]
        verbose_name = "concept"

    def get_absolute_url(self):
        return reverse("assets:concept_detail", args=[self.pk])


class ConceptAlias(models.Model):
    """Another name for a concept, such as "Engine light" for "Check engine"."""

    concept = models.ForeignKey(IconConcept, on_delete=models.CASCADE, related_name="aliases")
    name = models.CharField(max_length=120)
    normalised_name = models.CharField(max_length=140, unique=True, editable=False)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "concept aliases"

    def __str__(self):
        return self.name

    def save(self, **kwargs):
        self.normalised_name = normalise(self.name)
        super().save(**kwargs)


class AssetVariant(TimeStampedModel):
    concept = models.ForeignKey(IconConcept, on_delete=models.PROTECT, related_name="variants")
    name = models.CharField("design", max_length=120, help_text="Such as Line, Solid or Colour.")
    normalised_name = models.CharField(max_length=140, editable=False)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["concept__name", "name"]
        verbose_name = "design"
        constraints = [
            models.UniqueConstraint(
                fields=["concept", "normalised_name"], name="assetvariant_unique_per_concept"
            )
        ]

    def __str__(self):
        return f"{self.concept} · {self.name}"

    def save(self, **kwargs):
        self.normalised_name = normalise(self.name)
        super().save(**kwargs)


class Asset(TimeStampedModel):
    class Format(models.TextChoices):
        SVG = "svg", "SVG"
        PNG = "png", "PNG"
        JPEG = "jpeg", "JPEG"
        WEBP = "webp", "WebP"
        GIF = "gif", "GIF"

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    variant = models.ForeignKey(
        AssetVariant, on_delete=models.PROTECT, null=True, blank=True, related_name="assets"
    )
    vehicle_types = models.ManyToManyField(
        "taxonomy.VehicleType",
        blank=True,
        related_name="assets",
        help_text="Only if this drawing is specific to certain vehicles.",
    )
    tags = models.ManyToManyField("taxonomy.Tag", blank=True, related_name="assets")
    source = models.ForeignKey(
        "licensing.AssetSource",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assets",
    )
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=10, choices=Status, default=Status.PENDING, editable=False, db_index=True
    )

    # Files with the same text here are designs of one icon. See services.families.
    family = models.CharField(max_length=500, editable=False)

    # Facts about the file. Set once, on import.
    sha256 = models.CharField("SHA-256", max_length=64, unique=True, editable=False)
    original_name = models.CharField(max_length=500, editable=False)
    format = models.CharField(max_length=10, choices=Format, editable=False)
    size = models.PositiveIntegerField("size in bytes", editable=False)
    width = models.FloatField(null=True, editable=False)
    height = models.FloatField(null=True, editable=False)
    view_box = models.CharField("viewBox", max_length=100, blank=True, editable=False)
    has_transparency = models.BooleanField(null=True, editable=False)
    details = models.JSONField(default=dict, editable=False)  # colours, stroke widths, frames
    warnings = models.JSONField(default=list, editable=False)
    was_altered = models.BooleanField(
        default=False,
        editable=False,
        help_text="Cleaning removed scripts, outside links or similar.",
    )
    original = models.FileField(max_length=255, editable=False)
    cleaned = models.FileField(max_length=255, blank=True, editable=False)
    thumbnail = models.FileField(max_length=255, blank=True, editable=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="+",
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        permissions = [("review_asset", "Can approve and reject assets")]
        indexes = [
            models.Index(fields=["-created_at", "-id"]),
            models.Index(fields=["name"]),
            models.Index(fields=["family", "id"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(status="approved") | Q(variant__isnull=False),
                name="asset_approved_needs_concept",
            )
        ]

    def __str__(self):
        return self.name

    def save(self, **kwargs):
        self.family = self.family or self.own_family
        super().save(**kwargs)

    def get_absolute_url(self):
        return reverse("assets:asset_detail", args=[self.pk])

    @property
    def own_family(self):
        """The family of a file that isn't grouped with any other."""
        return f"file:{self.sha256}"

    @property
    def concept(self):
        return self.variant.concept if self.variant_id else None

    @property
    def dimensions(self):
        return f"{self.width:g} × {self.height:g}" if self.width and self.height else ""

    @property
    def licence_link(self):
        """The AssetLicence, or None."""
        return getattr(self, "assetlicence", None)


class ApprovalRecord(models.Model):
    """Every review decision on an asset, kept in order."""

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="approvals")
    status = models.CharField(max_length=10, choices=Asset.Status)
    comment = models.CharField(max_length=500, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    decided_by_name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        default_permissions = ("view",)

    def __str__(self):
        return f"{self.asset}: {self.get_status_display()}"


class ImportJob(TimeStampedModel):
    """One upload, with the details applied to everything in it."""

    class Status(models.TextChoices):
        OPEN = "open", "In progress"
        FINISHED = "finished", "Finished"

    label = models.CharField(
        max_length=200, blank=True, help_text="Something to recognise this upload by."
    )
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False
    )
    source = models.ForeignKey(
        "licensing.AssetSource", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    licence = models.ForeignKey(
        "licensing.Licence",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Each icon still needs its licence verified afterwards.",
    )
    vehicle_types = models.ManyToManyField("taxonomy.VehicleType", blank=True, related_name="+")
    tags = models.ManyToManyField("taxonomy.Tag", blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "import"

    def __str__(self):
        return self.label or f"Import {self.pk}"

    def get_absolute_url(self):
        return reverse("assets:importitem_list", args=[self.pk])


class ImportTask(models.Model):
    """Work too long for one request: unpacking a ZIP, or applying a details file.

    `position` is how far it has got, so it continues where it stopped.
    """

    class Kind(models.TextChoices):
        ARCHIVE = "archive", "ZIP file"
        MANIFEST = "manifest", "Details file"

    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="tasks")
    kind = models.CharField(max_length=10, choices=Kind)
    name = models.CharField(max_length=500)
    file = models.FileField(max_length=255, blank=True)
    rows = models.JSONField(default=list)
    position = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    applied = models.PositiveIntegerField(default=0)  # details rows that were used

    class Meta:
        ordering = ["kind", "pk"]  # archives first, so details find the icons they describe
        default_permissions = ()

    def __str__(self):
        return self.name


class ImportItem(models.Model):
    """What happened to one file, or one row of a details file."""

    class Outcome(models.TextChoices):
        ADDED = "added", "Added"
        DUPLICATE = "duplicate", "Already in the library"
        DESCRIBED = "described", "Details applied"
        IGNORED = "ignored", "Ignored"
        REJECTED = "rejected", "Rejected"

    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="items")
    path = models.CharField(max_length=500)
    outcome = models.CharField(max_length=10, choices=Outcome)
    message = models.TextField(blank=True)
    asset = models.ForeignKey(
        Asset, on_delete=models.SET_NULL, null=True, blank=True, related_name="import_items"
    )

    class Meta:
        ordering = ["pk"]
        default_permissions = ("view",)
        verbose_name = "imported file"
        indexes = [models.Index(fields=["job", "outcome"]), models.Index(fields=["job", "path"])]

    def __str__(self):
        return self.path
