from django.db import models
from django.db.models.functions import Lower

from apps.core.models import TimeStampedModel


class OEMReference(TimeStampedModel):
    """A citation for what a symbol means. It never holds the document or its artwork."""

    class Kind(models.TextChoices):
        STANDARD = "standard", "Standard"
        MANUAL = "manual", "Manufacturer manual"
        GUIDE = "guide", "Operator guide"
        WEBSITE = "website", "Website"
        OTHER = "other", "Other"

    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=Kind, default=Kind.OTHER)
    publisher = models.CharField(max_length=200, blank=True)
    section = models.CharField(
        "section or page", max_length=200, blank=True, help_text="Where in the document to look."
    )
    url = models.URLField("URL", max_length=500, blank=True)
    notes = models.TextField(
        blank=True, help_text="Describe the convention in your own words. Don't paste the text."
    )
    concepts = models.ManyToManyField("assets.IconConcept", blank=True, related_name="references")

    class Meta:
        ordering = ["title", "section"]
        verbose_name = "reference"
        constraints = [
            models.UniqueConstraint(
                Lower("title"),
                Lower("section"),
                name="oemreference_unique",
                violation_error_message="This title and section already exists.",
            )
        ]

    def __str__(self):
        return f"{self.title}, {self.section}" if self.section else self.title
