from django.db import models
from django.db.models import F, Q

from apps.core.models import NamedModel, TimeStampedModel
from apps.core.text import normalise


class Category(NamedModel):
    description = models.TextField(blank=True)
    sort_order = models.PositiveSmallIntegerField(default=100, help_text="Lower numbers go first.")

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"


class CategoryAlias(models.Model):
    """Another name for a category, such as "Brakes" for "Braking system"."""

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="aliases")
    name = models.CharField(max_length=120)
    normalised_name = models.CharField(max_length=140, unique=True, editable=False)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "category aliases"

    def __str__(self):
        return self.name

    def save(self, **kwargs):
        self.normalised_name = normalise(self.name)
        super().save(**kwargs)


class VehicleType(NamedModel):
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        help_text="The broader type this belongs to, such as Powersports for ATV.",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(parent__isnull=True) | ~Q(parent=F("id")),
                name="vehicletype_not_own_parent",
            )
        ]


class Tag(NamedModel):
    class Meta:
        ordering = ["name"]


class TermSynonym(TimeStampedModel):
    """A word or phrase the matcher treats as another, such as "temp" for "temperature"."""

    class Kind(models.TextChoices):
        ABBREVIATION = "abbreviation", "Abbreviation"
        SPELLING = "spelling", "Spelling"
        TERM = "term", "Alternative term"

    term = models.CharField(max_length=120, help_text="What people write, such as “temp”.")
    canonical = models.CharField(
        "standard term", max_length=120, help_text="What it means, such as “temperature”."
    )
    normalised_term = models.CharField(max_length=140, unique=True, editable=False)
    normalised_canonical = models.CharField(max_length=140, db_index=True, editable=False)
    kind = models.CharField(max_length=20, choices=Kind, default=Kind.TERM)
    notes = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["term"]
        verbose_name = "synonym"
        constraints = [
            models.CheckConstraint(
                condition=~Q(normalised_term=F("normalised_canonical")),
                name="termsynonym_differs_from_canonical",
            )
        ]

    def __str__(self):
        return f"{self.term} → {self.canonical}"

    def save(self, **kwargs):
        self.normalised_term = normalise(self.term)
        self.normalised_canonical = normalise(self.canonical)
        super().save(**kwargs)
