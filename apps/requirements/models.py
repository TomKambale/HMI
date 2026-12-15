"""What each project needs.

ProjectRequirement  one icon a project needs
RequirementImport   one uploaded list, kept exactly as it was read
"""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse

from apps.core.models import TimeStampedModel
from apps.core.text import normalise


class RequirementQuerySet(models.QuerySet):
    def with_attention(self):
        """Adds `shares_name` and `needs_attention`, worked out from the current data."""
        twins = ProjectRequirement.objects.filter(
            project=OuterRef("project"), normalised_name=OuterRef("normalised_name")
        ).exclude(pk=OuterRef("pk"))
        return self.annotate(shares_name=Exists(twins)).annotate(
            needs_attention=models.Case(
                models.When(is_checked=True, then=False),
                models.When(Q(shares_name=True) | ~Q(issues=[]), then=True),
                default=False,
                output_field=models.BooleanField(),
            )
        )


class ProjectRequirement(TimeStampedModel):
    class Issue(models.TextChoices):
        VAGUE = "vague", "The name doesn't say what the icon shows."
        SEVERAL = "several", "This may be more than one icon."
        CATEGORY = "category", "The category isn't recognised."
        VEHICLE_TYPE = "vehicle_type", "The vehicle type isn't recognised."

    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="requirements"
    )
    identifier = models.CharField(
        "requirement ID",
        max_length=60,
        blank=True,
        help_text="Such as REQ-001. Leave empty if there isn't one.",
    )
    normalised_identifier = models.CharField(max_length=80, blank=True, editable=False)
    name = models.CharField("required icon", max_length=200)
    normalised_name = models.CharField(max_length=240, editable=False)
    category = models.ForeignKey(
        "taxonomy.Category",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="requirements",
    )
    vehicle_type = models.ForeignKey(
        "taxonomy.VehicleType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="requirements",
        help_text="Leave empty to use the project's.",
    )
    # What the uploaded list said, even after someone chooses the proper record.
    category_as_written = models.CharField(max_length=200, blank=True, editable=False)
    vehicle_type_as_written = models.CharField(max_length=200, blank=True, editable=False)
    description = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    position = models.PositiveIntegerField(default=0, editable=False)  # order in the list
    issues = ArrayField(
        models.CharField(max_length=20, choices=Issue), default=list, blank=True, editable=False
    )
    is_checked = models.BooleanField(
        "checked",
        default=False,
        help_text="Tick once the points above are fine as they are.",
    )

    objects = RequirementQuerySet.as_manager()

    class Meta:
        ordering = ["position", "pk"]
        verbose_name = "requirement"
        indexes = [models.Index(fields=["project", "normalised_name"])]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "normalised_identifier"],
                condition=~Q(normalised_identifier=""),
                name="requirement_identifier_unique_per_project",
            )
        ]

    def __str__(self):
        return f"{self.identifier} {self.name}".strip()

    def normalise(self):
        """Call before saving in bulk, which skips save()."""
        # Cut to fit, because normalising can make a text longer ("&" becomes "and").
        self.normalised_identifier = normalise(self.identifier)[:80]
        self.normalised_name = normalise(self.name)[:240]

    def save(self, **kwargs):
        self.normalise()
        super().save(**kwargs)

    @property
    def audit_project_id(self):
        return self.project_id

    @property
    def issue_messages(self):
        written = {
            self.Issue.CATEGORY: self.category_as_written,
            self.Issue.VEHICLE_TYPE: self.vehicle_type_as_written,
        }
        messages = []
        for code in self.issues:
            issue = self.Issue(code)
            text = written.get(issue)
            messages.append(f"{issue.label} It said “{text}”." if text else str(issue.label))
        if getattr(self, "shares_name", False):
            messages.append("Another requirement has the same name.")
        return messages


class RequirementImport(TimeStampedModel):
    """An uploaded list. It stays open until someone has checked the columns and saved it."""

    class Status(models.TextChoices):
        OPEN = "open", "Not saved yet"
        FINISHED = "finished", "Saved"

    class Format(models.TextChoices):
        XLSX = "xlsx", "Excel"
        CSV = "csv", "CSV"
        JSON = "json", "JSON"
        TXT = "txt", "Text"
        PASTED = "pasted", "Pasted"

    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="requirement_imports"
    )
    file_name = models.CharField(max_length=255)
    file_format = models.CharField("format", max_length=10, choices=Format)
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    table = models.JSONField()  # [[row number, [text, ...]], ...] as read from the file

    # How to read it. `revision` counts changes, so nobody saves a preview they haven't seen.
    heading_row = models.PositiveIntegerField(null=True)  # position in `table`
    columns = models.JSONField(default=dict)  # requirement field: column position
    update_existing = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)

    added = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    unchanged = models.PositiveIntegerField(default=0)  # including ones left alone
    rejected = models.PositiveIntegerField(default=0)
    problems = models.JSONField(default=list)  # [[row number, name, [message, ...]], ...]

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "requirement upload"

    def __str__(self):
        return self.file_name

    def get_absolute_url(self):
        return reverse("requirements:import_detail", args=[self.pk])

    @property
    def audit_project_id(self):
        return self.project_id
