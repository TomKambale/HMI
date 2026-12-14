from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models import TimeStampedModel


class AssetSource(TimeStampedModel):
    """Where icons came from: an icon set, an artist, a supplier."""

    class Type(models.TextChoices):
        UNKNOWN = "unknown", "Unknown / unverified"
        ORIGINAL = "original", "Original artwork"
        USER_UPLOAD = "user_upload", "User uploaded"
        OPEN_SOURCE = "open_source", "Open source"
        COMMERCIAL = "commercial", "Commercially licensed"
        OEM_REFERENCE = "oem_reference", "OEM reference"

    name = models.CharField(max_length=200)
    source_type = models.CharField("type", max_length=20, choices=Type, default=Type.UNKNOWN)
    author = models.CharField("author or organisation", max_length=200, blank=True)
    url = models.URLField("original URL", max_length=500, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "source"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="assetsource_name_unique",
                violation_error_message="A source with this name already exists.",
            )
        ]

    def __str__(self):
        return self.name


class Licence(TimeStampedModel):
    """Terms as recorded by a person. Nothing is filled in or assumed automatically."""

    class Permission(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        YES = "yes", "Yes"
        NO = "no", "No"

    class Verification(models.TextChoices):
        UNVERIFIED = "unverified", "Unverified"
        VERIFIED = "verified", "Verified"

    PERMISSION_FIELDS = (
        "commercial_use",
        "modification",
        "redistribution",
        "attribution_required",
    )
    # Editing any of these removes an existing verification.
    TERMS_FIELDS = (
        *PERMISSION_FIELDS,
        "name",
        "version",
        "url",
        "attribution_text",
        "documentation",
    )

    name = models.CharField(max_length=200)
    version = models.CharField(max_length=40, blank=True)
    url = models.URLField("licence URL", max_length=500, blank=True)
    commercial_use = models.CharField(
        "commercial use", max_length=10, choices=Permission, default=Permission.UNKNOWN
    )
    modification = models.CharField(
        "modification", max_length=10, choices=Permission, default=Permission.UNKNOWN
    )
    redistribution = models.CharField(
        "redistribution", max_length=10, choices=Permission, default=Permission.UNKNOWN
    )
    attribution_required = models.CharField(
        "attribution required", max_length=10, choices=Permission, default=Permission.UNKNOWN
    )
    attribution_text = models.TextField(blank=True, help_text="Wording the licence asks for.")
    documentation = models.TextField(
        "supporting documentation",
        blank=True,
        help_text="Where the evidence is: order number, contract reference, email, file location.",
    )
    notes = models.TextField(blank=True)
    verification_status = models.CharField(
        max_length=20, choices=Verification, default=Verification.UNVERIFIED, editable=False
    )
    verified_at = models.DateTimeField(null=True, blank=True, editable=False)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
    )

    class Meta:
        ordering = ["name", "version"]
        permissions = [("verify_licence", "Can verify licence terms")]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                Lower("version"),
                name="licence_name_version_unique",
                violation_error_message="This licence and version already exists.",
            ),
            models.CheckConstraint(
                condition=Q(
                    verification_status="verified",
                    verified_at__isnull=False,
                    verified_by__isnull=False,
                )
                | Q(
                    verification_status="unverified",
                    verified_at__isnull=True,
                    verified_by__isnull=True,
                ),
                name="licence_verification_complete",
            ),
        ]

    def __str__(self):
        return f"{self.name} {self.version}".strip()

    @property
    def is_verified(self):
        return self.verification_status == self.Verification.VERIFIED


class AssetLicence(TimeStampedModel):
    """The licence an asset is under, and whether someone has checked that it really applies."""

    Verification = Licence.Verification

    asset = models.OneToOneField("assets.Asset", on_delete=models.CASCADE)
    licence = models.ForeignKey(Licence, on_delete=models.PROTECT, related_name="asset_licences")
    evidence = models.TextField(
        blank=True, help_text="How you know this licence covers this icon, if not from its source."
    )
    verification_status = models.CharField(
        max_length=20, choices=Verification, default=Verification.UNVERIFIED
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        verbose_name = "asset licence"
        permissions = [("verify_assetlicence", "Can verify an asset's licence")]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    verification_status="verified",
                    verified_at__isnull=False,
                    verified_by__isnull=False,
                )
                | Q(
                    verification_status="unverified",
                    verified_at__isnull=True,
                    verified_by__isnull=True,
                ),
                name="assetlicence_verification_complete",
            )
        ]

    def __str__(self):
        return f"{self.asset}: {self.licence}"

    @property
    def is_verified(self):
        """True only if both this link and the licence's own terms are verified."""
        return self.verification_status == "verified" and self.licence.is_verified
