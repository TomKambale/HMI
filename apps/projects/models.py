from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.urls import reverse

from apps.core.models import TimeStampedModel

_PIXELS = [MinValueValidator(1), MaxValueValidator(20_000)]


class Project(TimeStampedModel):
    """One dashboard. Its requirements are its own; the icon library is shared."""

    class Platform(models.TextChoices):
        LVGL_9 = "lvgl9", "LVGL 9"
        LVGL_8 = "lvgl8", "LVGL 8"
        OTHER = "other", "Other"

    name = models.CharField(max_length=200)
    version = models.CharField(
        max_length=40, blank=True, help_text="Each version is a project of its own."
    )
    description = models.TextField(blank=True)
    vehicle_type = models.ForeignKey(
        "taxonomy.VehicleType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="projects",
        help_text="Applies to every requirement that doesn't name its own.",
    )
    manufacturer = models.CharField(max_length=120, blank=True)
    vehicle_model = models.CharField("model", max_length=120, blank=True)
    display_width = models.PositiveIntegerField(
        "display width in pixels", null=True, blank=True, validators=_PIXELS
    )
    display_height = models.PositiveIntegerField(
        "display height in pixels", null=True, blank=True, validators=_PIXELS
    )
    target_platform = models.CharField(max_length=10, choices=Platform, blank=True)
    is_active = models.BooleanField(
        "active", default=True, help_text="Untick to archive it. Nothing is removed."
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="+",
    )

    class Meta:
        ordering = ["name", "version"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                Lower("version"),
                name="project_name_version_unique",
                violation_error_message="A project with this name and version already exists.",
            ),
            models.CheckConstraint(
                condition=Q(display_width__isnull=True, display_height__isnull=True)
                | Q(display_width__isnull=False, display_height__isnull=False),
                name="project_display_size_complete",
                violation_error_message="Enter both the display's width and height, or neither.",
            ),
        ]

    def __str__(self):
        return f"{self.name} {self.version}".strip()

    def get_absolute_url(self):
        return reverse("projects:project_detail", args=[self.pk])

    @property
    def display_resolution(self):
        return f"{self.display_width} × {self.display_height}" if self.display_width else ""

    @property
    def audit_project_id(self):
        return self.pk
